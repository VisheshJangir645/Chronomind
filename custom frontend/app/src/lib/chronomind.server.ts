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

async function fetchChronoMind(
  path: string,
  init: RequestInit,
  clientIp?: string,
): Promise<TimelineResponse> {
  const { chronomindApiUrl } = getServerConfig();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  const headers = new Headers(init.headers);
  if (clientIp) {
    headers.set("X-Forwarded-For", clientIp);
  }

  try {
    const response = await fetch(`${chronomindApiUrl}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });

    if (!response.ok) {
      if (response.status === 429) {
        const retryAfter = response.headers.get("retry-after");
        const waitHint = retryAfter ? ` Please wait ${retryAfter}s and try again.` : " Please wait a moment and try again.";
        throw new ChronoMindApiError(`Too many requests.${waitHint}`, 429);
      }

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

export function queryChronoMind(query: string, clientIp?: string): Promise<TimelineResponse> {
  return fetchChronoMind(
    "/api/v1/query",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    },
    clientIp,
  );
}

export function extractChronoMindText(text: string, clientIp?: string): Promise<TimelineResponse> {
  return fetchChronoMind(
    "/api/v1/extract",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    },
    clientIp,
  );
}

export function uploadChronoMindDataset(
  formData: FormData,
  page = 1,
  pageSize = 25,
  clientIp?: string,
): Promise<TimelineResponse> {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  return fetchChronoMind(
    `/api/v1/dataset?${params.toString()}`,
    {
      method: "POST",
      body: formData,
    },
    clientIp,
  );
}

export async function uploadChronoMindDatasetStream(
  formData: FormData,
  page = 1,
  pageSize = 25,
  clientIp?: string,
): Promise<Response> {
  const { chronomindApiUrl } = getServerConfig();
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  const headers = new Headers();
  if (clientIp) {
    headers.set("X-Forwarded-For", clientIp);
  }

  const upstream = await fetch(`${chronomindApiUrl}/api/v1/dataset/stream?${params.toString()}`, {
    method: "POST",
    body: formData,
    headers,
  });

  if (!upstream.ok) {
    let detail = `ChronoMind API request failed (${upstream.status})`;
    try {
      const errBody = (await upstream.json()) as { detail?: string };
      if (typeof errBody.detail === "string" && errBody.detail.trim() !== "") {
        detail = errBody.detail;
      }
    } catch {
      // Ignore non-JSON error
    }
    throw new ChronoMindApiError(detail, upstream.status);
  }

  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": "application/x-ndjson; charset=utf-8",
      "Cache-Control": "no-cache",
    },
  });
}

export function fetchDatasetTimeline(
  params: TimelineFilterParams,
  clientIp?: string,
): Promise<TimelineResponse> {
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
    clientIp,
  );
}
