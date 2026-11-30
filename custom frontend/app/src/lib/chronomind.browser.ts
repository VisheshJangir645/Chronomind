import type { ColumnMapping, TimelineResponse } from "./chronomind.types";

export async function uploadDatasetFile(
  file: File,
  options?: {
    mapping?: ColumnMapping;
    sourceName?: string;
    page?: number;
    pageSize?: number;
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

  const response = await fetch(`/api/chronomind/dataset?${params.toString()}`, {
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
