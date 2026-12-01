import type { ColumnMapping, TimelineResponse } from "./chronomind.types";

export async function uploadDatasetFile(
  file: File,
  options?: {
    mapping?: ColumnMapping;
    sourceName?: string;
    page?: number;
    pageSize?: number;
    onProgress?: (percent: number) => void;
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
      xhr.open("POST", url);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          // Upload accounts for 0% -> 55%; server parsing/indexing fills 55% -> 100%.
          const pct = Math.min(55, Math.round((event.loaded / event.total) * 55));
          onProgress(pct);
        }
      };

      xhr.upload.onload = () => {
        onProgress(60);
      };

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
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
