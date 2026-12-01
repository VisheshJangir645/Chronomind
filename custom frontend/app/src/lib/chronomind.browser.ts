import type { ColumnMapping, TimelineResponse } from "./chronomind.types";

export type DatasetStreamEvent =
  | {
      type: "progress";
      stage?: string;
      processed?: number;
      total?: number;
      percent?: number;
      message?: string;
    }
  | { type: "result"; data: TimelineResponse }
  | { type: "error"; status?: number; detail?: string };

export function parseDatasetNdjsonBuffer(
  text: string,
  offset: number,
  flushAll = false,
): { events: DatasetStreamEvent[]; nextOffset: number } {
  const slice = text.slice(offset);
  if (!slice) return { events: [], nextOffset: offset };

  const lines = slice.split("\n");
  const completeCount = flushAll ? lines.length : lines.length - 1;
  const events: DatasetStreamEvent[] = [];
  let consumed = 0;

  for (let i = 0; i < completeCount; i++) {
    const raw = lines[i];
    consumed += raw.length + (i < lines.length - 1 ? 1 : 0);
    const trimmed = raw.trim();
    if (!trimmed) continue;
    try {
      events.push(JSON.parse(trimmed) as DatasetStreamEvent);
    } catch {
      // Ignore partial or malformed NDJSON line
    }
  }

  return { events, nextOffset: offset + consumed };
}

export async function uploadDatasetFile(
  file: File,
  options?: {
    mapping?: ColumnMapping;
    sourceName?: string;
    page?: number;
    pageSize?: number;
    onProgress?: (percent: number, message?: string) => void;
  },
): Promise<TimelineResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (options?.mapping) {
    formData.append("mapping", JSON.stringify(options.mapping));
  }
  if (options?.sourceName) {
    formData.append("source_name", options.sourceName);
  }

  const params = new URLSearchParams({
    page: String(options?.page ?? 1),
    page_size: String(options?.pageSize ?? 25),
  });
  const url = `/api/chronomind/dataset?${params.toString()}`;

  if (options?.onProgress && typeof XMLHttpRequest !== "undefined") {
    const onProgress = options.onProgress;
    return await new Promise<TimelineResponse>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${url}&stream=1`);

      let parsedOffset = 0;
      let finalResult: TimelineResponse | null = null;
      let streamError: string | null = null;

      const drainBuffer = (flushAll: boolean) => {
        const { events, nextOffset } = parseDatasetNdjsonBuffer(
          xhr.responseText || "",
          parsedOffset,
          flushAll,
        );
        parsedOffset = nextOffset;
        for (const evt of events) {
          if (evt.type === "progress") {
            const backendPct = Math.max(0, Math.min(100, evt.percent ?? 0));
            const overallPct = Math.min(100, 25 + Math.round(backendPct * 0.75));
            onProgress(overallPct, evt.message);
          } else if (evt.type === "result") {
            finalResult = evt.data;
            onProgress(100, "Dataset ready.");
          } else if (evt.type === "error") {
            streamError = evt.detail || "Dataset processing failed.";
          }
        }
      };

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          const pct = Math.min(25, Math.round((event.loaded / event.total) * 25));
          const kbLoaded = Math.max(1, Math.round(event.loaded / 1024));
          const kbTotal = Math.max(1, Math.round(event.total / 1024));
          onProgress(pct, `Uploading ${file.name} (${kbLoaded} / ${kbTotal} KB)...`);
        }
      };

      xhr.upload.onload = () => {
        onProgress(25, `Upload complete. Parsing ${file.name}...`);
      };

      xhr.onprogress = () => {
        drainBuffer(false);
      };

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          drainBuffer(true);
          if (streamError) {
            reject(new Error(streamError));
            return;
          }
          if (finalResult) {
            resolve(finalResult);
            return;
          }
          try {
            onProgress(100);
            resolve(JSON.parse(xhr.responseText) as TimelineResponse);
          } catch {
            reject(new Error("Invalid response from dataset endpoint."));
          }
          return;
        }
        let detail = `Dataset upload failed (${xhr.status})`;
        try {
          const err = JSON.parse(xhr.responseText) as { detail?: string };
          if (typeof err.detail === "string" && err.detail.trim() !== "") {
            detail = err.detail;
          }
        } catch {
          // Ignore non-JSON error
        }
        reject(new Error(detail));
      };

      xhr.onerror = () => {
        reject(new Error("Network error while uploading dataset."));
      };

      xhr.send(formData);
    });
  }

  const response = await fetch(url, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    let detail = `Dataset upload failed (${response.status})`;
    try {
      const err = (await response.json()) as { detail?: string };
      if (typeof err.detail === "string" && err.detail.trim() !== "") {
        detail = err.detail;
      }
    } catch {
      // Ignore non-JSON error
    }
    throw new Error(detail);
  }

  return (await response.json()) as TimelineResponse;
}
