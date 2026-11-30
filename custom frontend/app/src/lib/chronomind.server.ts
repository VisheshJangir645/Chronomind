import { getServerConfig } from "./config.server";
import type { TimelineFilterParams, TimelineResponse } from "./chronomind.types";

const REQUEST_TIMEOUT_MS = 60_000;

export class ChronoMindApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ChronoMindApiError";
    this.status = status;
  }
}

async function fetchChronoMind(path: string, init: RequestInit): Promise<TimelineResponse> {
  const { chronomindApiUrl } = getServerConfig();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const response = await fetch(`${chronomindApiUrl}${path}`, {
      ...init,
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = `ChronoMind API request failed (${response.status})`;
      try {
        const errBody = (await response.json()) as { detail?: string };
        if (typeof errBody.detail === "string" && errBody.detail.trim() !== "") {
          detail = errBody.detail;
        }
      } catch {
        // Ignore non-JSON error body
      }
      throw new ChronoMindApiError(detail, response.status);
    }

    return (await response.json()) as TimelineResponse;
  } catch (error) {
    if (error instanceof ChronoMindApiError) throw error;
    if (error instanceof Error && error.name === "AbortError") {
      throw new ChronoMindApiError("ChronoMind backend timed out. Please retry.", 504);
    }
    throw new ChronoMindApiError(
      error instanceof Error ? error.message : "Could not reach ChronoMind backend.",
      502,
    );
  } finally {
    clearTimeout(timer);
  }
}

export function queryChronoMind(query: string): Promise<TimelineResponse> {
  return fetchChronoMind("/api/v1/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });
}

export function extractChronoMindText(text: string): Promise<TimelineResponse> {
  return fetchChronoMind("/api/v1/extract", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

export function uploadChronoMindDataset(formData: FormData, page = 1, pageSize = 25): Promise<TimelineResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return fetchChronoMind(`/api/v1/dataset?${params.toString()}`, {
    method: "POST",
    body: formData,
  });
}

export function fetchDatasetTimeline(params: TimelineFilterParams): Promise<TimelineResponse> {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.startYear != null) query.set("start_year", String(params.startYear));
  if (params.endYear != null) query.set("end_year", String(params.endYear));
  if (params.actor) query.set("actor", params.actor);
  if (params.location) query.set("location", params.location);
  query.set("page", String(params.page ?? 1));
  query.set("page_size", String(params.pageSize ?? 25));

  return fetchChronoMind(
    `/api/v1/timelines/${encodeURIComponent(params.datasetId)}?${query.toString()}`,
    { method: "GET" },
  );
}
