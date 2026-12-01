import { afterEach, describe, expect, test } from "bun:test";
import {
  applyHookFilter,
  buildEntityIndex,
  buildRelationshipGraph,
  formatYearLabel,
  parseDateKey,
} from "../src/components/chronomind-workspace";
import { parseDatasetNdjsonBuffer, uploadDatasetFile } from "../src/lib/chronomind.browser";
import {
  ChronoMindApiError,
  extractChronoMindText,
  fetchDatasetTimeline,
  queryChronoMind,
  uploadChronoMindDataset,
} from "../src/lib/chronomind.server";
import { listSavedTimelines, saveTimeline } from "../src/lib/chronomind-timelines.server";
import type { TimelineResponse } from "../src/lib/chronomind.types";
import { Route as DatasetUploadRoute } from "../src/routes/api/chronomind/dataset";

const originalFetch = globalThis.fetch;
const originalXhr = globalThis.XMLHttpRequest;
const originalApiUrl = process.env.CHRONOMIND_API_URL;

afterEach(() => {
  globalThis.fetch = originalFetch;
  globalThis.XMLHttpRequest = originalXhr;
  if (originalApiUrl === undefined) {
    delete process.env.CHRONOMIND_API_URL;
  } else {
    process.env.CHRONOMIND_API_URL = originalApiUrl;
  }
});

function makeTimeline(topic: string, datasetId: string | null = null): TimelineResponse {
  return {
    topic,
    images: [],
    dataset_id: datasetId,
    events: [
      {
        id: "ev-1",
        title: "Storming of the Bastille",
        description: "Parisians stormed the Bastille.",
        date_normalized: "1789-07-14",
        raw_date_string: "July 14, 1789",
        people: ["Parisians"],
        locations: ["Paris"],
        causes: [],
        leads_to: [],
        sources: ["Wikipedia"],
        conflict_flag: false,
        key_facts: [],
      },
    ],
  };
}

describe("ChronoMind date helpers", () => {
  test("parseDateKey handles BCE, CE, year-only, null, and malformed dates", () => {
    expect(parseDateKey("-0753-04-21")).toEqual([-753, 4, 21]);
    expect(parseDateKey("-0044-03-15")).toEqual([-44, 3, 15]);
    expect(parseDateKey("1947-08-15")).toEqual([1947, 8, 15]);
    expect(parseDateKey("1776")).toEqual([1776, 1, 1]);
    expect(parseDateKey("-500")).toEqual([-500, 1, 1]);
    expect(parseDateKey("Unknown")).toEqual([Number.MAX_SAFE_INTEGER, 12, 31]);
    expect(parseDateKey(null)).toEqual([Number.MAX_SAFE_INTEGER, 12, 31]);
    expect(parseDateKey(undefined)).toEqual([Number.MAX_SAFE_INTEGER, 12, 31]);
    expect(parseDateKey("circa 1800")).toEqual([Number.MAX_SAFE_INTEGER, 12, 31]);
  });

  test("formatYearLabel formats BCE, CE, and unknown years", () => {
    expect(formatYearLabel("-0044-03-15")).toBe("44 BCE");
    expect(formatYearLabel("-0753-04-21")).toBe("753 BCE");
    expect(formatYearLabel("1947-08-15")).toBe("1947");
    expect(formatYearLabel("0476-09-04")).toBe("476");
    expect(formatYearLabel("Unknown")).toBe("Unknown");
    expect(formatYearLabel(null)).toBe("Unknown");
  });
});

describe("ChronoMind server client (chronomind.server.ts)", () => {
  test("queryChronoMind, extractChronoMindText, and uploadChronoMindDataset use configured URL", async () => {
    process.env.CHRONOMIND_API_URL = "https://api.example.com///";
    const calls: Array<{ url: string; method?: string }> = [];

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), method: init?.method });
      if (String(input).endsWith("/api/v1/query")) {
        const hdrs = new Headers(init?.headers);
        expect(hdrs.get("X-Forwarded-For")).toBe("203.0.113.42");
      }
      return new Response(JSON.stringify(makeTimeline("Rome", "ds-1")), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;

    const qRes = await queryChronoMind("Roman Empire", "203.0.113.42");
    expect(qRes.topic).toBe("Rome");

    await extractChronoMindText("In 1776, George Washington crossed the Delaware River.");

    const form = new FormData();
    form.append("file", new File(["date,title\n1947,Independence"], "history.csv", { type: "text/csv" }));
    await uploadChronoMindDataset(form, 2, 50);

    await fetchDatasetTimeline({
      datasetId: "ds/1",
      q: "Bastille",
      startYear: 1700,
      endYear: 1800,
      actor: "Parisians",
      location: "Paris",
      page: 2,
      pageSize: 10,
    });

    expect(calls.map((c) => c.url)).toEqual([
      "https://api.example.com/api/v1/query",
      "https://api.example.com/api/v1/extract",
      "https://api.example.com/api/v1/dataset?page=2&page_size=50",
      "https://api.example.com/api/v1/timelines/ds%2F1?q=Bastille&start_year=1700&end_year=1800&actor=Parisians&location=Paris&page=2&page_size=10",
    ]);
  });

  test("normalizes HTTP JSON errors, non-JSON errors, timeouts, and network failures", async () => {
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: "Dataset expired" }), { status: 404 })) as typeof fetch;
    await expect(fetchDatasetTimeline({ datasetId: "missing" })).rejects.toMatchObject({
      name: "ChronoMindApiError",
      status: 404,
      message: "Dataset expired",
    });

    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: "Rate limit" }), {
        status: 429,
        headers: { "Retry-After": "15" },
      })) as typeof fetch;
    await expect(queryChronoMind("RateLimited")).rejects.toMatchObject({
      status: 429,
      message: "Too many requests. Please wait 15s and try again.",
    });

    globalThis.fetch = (async () => new Response("Bad Gateway", { status: 502 })) as typeof fetch;
    await expect(queryChronoMind("Test")).rejects.toMatchObject({
      status: 502,
      message: "ChronoMind API request failed (502)",
    });

    globalThis.fetch = (async () => {
      const err = new Error("Aborted");
      err.name = "AbortError";
      throw err;
    }) as typeof fetch;
    await expect(queryChronoMind("Timeout")).rejects.toMatchObject({
      status: 504,
    });

    globalThis.fetch = (async () => {
      throw new Error("ECONNREFUSED");
    }) as typeof fetch;
    try {
      await queryChronoMind("Offline");
      expect.unreachable("Expected ChronoMindApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ChronoMindApiError);
      expect((err as ChronoMindApiError).status).toBe(502);
      expect((err as ChronoMindApiError).message).toBe("ECONNREFUSED");
    }
  });
});

describe("ChronoMind browser upload helper (chronomind.browser.ts)", () => {
  test("uploadDatasetFile sends FormData and handles errors", async () => {
    let capturedUrl = "";
    let capturedBody: BodyInit | null | undefined = null;

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      capturedUrl = String(input);
      capturedBody = init?.body;
      return new Response(JSON.stringify(makeTimeline("Uploaded", "ds-99")), { status: 200 });
    }) as typeof fetch;

    const file = new File(["date,title\n1947,Independence"], "india.csv", { type: "text/csv" });
    const res = await uploadDatasetFile(file, {
      mapping: { date: "date", title: "title" },
      sourceName: "India Archive",
      page: 1,
      pageSize: 25,
    });

    expect(res.dataset_id).toBe("ds-99");
    expect(capturedUrl).toBe("/api/chronomind/dataset?page=1&page_size=25");
    expect(capturedBody).toBeInstanceOf(FormData);
    const sentForm = capturedBody as unknown as FormData;
    expect(sentForm.get("source_name")).toBe("India Archive");
    expect(sentForm.get("mapping")).toBe('{"date":"date","title":"title"}');

    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: "Invalid CSV" }), { status: 400 })) as typeof fetch;
    await expect(uploadDatasetFile(file)).rejects.toThrow("Invalid CSV");
  });

  test("uploadDatasetFile streams real-time progress for a big dataset via NDJSON", async () => {
    const rows = Array.from(
      { length: 3000 },
      (_, i) => `${1000 + (i % 1000)},Event #${i},Chronicle entry ${i},Leader ${i % 20},Europe`,
    );
    const bigCsv = `year,title,description,people,locations\n${rows.join("\n")}`;
    const bigFile = new File([bigCsv], "big_3000.csv", { type: "text/csv" });

    const finalPayload = makeTimeline("big_3000.csv", "ds-big-3000");
    finalPayload.total_count = 3000;

    const progressLog: Array<{ pct: number; msg?: string }> = [];

    class MockStreamXHR {
      status = 200;
      responseText = "";
      upload: {
        onprogress?: (ev: { lengthComputable: boolean; loaded: number; total: number }) => void;
        onload?: () => void;
      } = {};
      onprogress?: () => void;
      onload?: () => void;
      onerror?: () => void;
      openedUrl = "";

      open(_method: string, url: string) {
        this.openedUrl = url;
      }

      send() {
        const halfBytes = Math.floor(bigFile.size / 2);
        this.upload.onprogress?.({ lengthComputable: true, loaded: halfBytes, total: bigFile.size });
        this.upload.onprogress?.({ lengthComputable: true, loaded: bigFile.size, total: bigFile.size });
        this.upload.onload?.();

        const chunk1 = `${JSON.stringify({ type: "progress", percent: 15, message: "Inferred 5 columns across 3,000 rows..." })}\n`;
        const chunk2 = `${JSON.stringify({ type: "progress", percent: 52, message: "Processing 1,500 / 3,000 rows..." })}\n`;
        const chunk3 = `${JSON.stringify({ type: "progress", percent: 90, message: "Processing 3,000 / 3,000 rows..." })}\n${JSON.stringify({ type: "result", data: finalPayload })}\n`;

        this.responseText += chunk1;
        this.onprogress?.();
        this.responseText += chunk2;
        this.onprogress?.();
        this.responseText += chunk3;
        this.onload?.();
      }
    }

    globalThis.XMLHttpRequest = MockStreamXHR as unknown as typeof XMLHttpRequest;

    const result = await uploadDatasetFile(bigFile, {
      onProgress: (pct, msg) => progressLog.push({ pct, msg }),
    });

    expect(result.dataset_id).toBe("ds-big-3000");
    expect(result.total_count).toBe(3000);
    expect(progressLog.length).toBeGreaterThanOrEqual(6);
    expect(progressLog[progressLog.length - 1]).toEqual({ pct: 100, msg: "Dataset ready." });
    expect(progressLog.some((p) => p.msg?.includes("1,500 / 3,000 rows"))).toBe(true);

    // Also verify partial NDJSON line buffering
    const partial = '{"type":"progress","percent":40}\n{"type":"pro';
    const first = parseDatasetNdjsonBuffer(partial, 0, false);
    expect(first.events).toHaveLength(1);
    const second = parseDatasetNdjsonBuffer(`${partial}gress","percent":80}\n`, first.nextOffset, false);
    expect(second.events).toHaveLength(1);
    expect(second.events[0]).toMatchObject({ type: "progress", percent: 80 });
  });
});

describe("Dataset upload API route (/api/chronomind/dataset)", () => {
  async function invokeDatasetRoute(request: Request): Promise<Response> {
    const serverConfig = (DatasetUploadRoute as unknown as {
      options: { server: { handlers: { POST: (ctx: { request: Request }) => Promise<Response> } } };
    }).options.server.handlers.POST;
    return serverConfig({ request });
  }

  test("rejects foreign origin, missing file, invalid extension, and oversize file", async () => {
    const foreignReq = new Request("https://app.example.com/api/chronomind/dataset", {
      method: "POST",
      headers: { Origin: "https://evil.example.com" },
    });
    expect((await invokeDatasetRoute(foreignReq)).status).toBe(403);

    const missingFileForm = new FormData();
    const missingFileReq = new Request("https://app.example.com/api/chronomind/dataset", {
      method: "POST",
      headers: { Origin: "https://app.example.com" },
      body: missingFileForm,
    });
    expect((await invokeDatasetRoute(missingFileReq)).status).toBe(400);

    const badExtForm = new FormData();
    badExtForm.append("file", new File(["hello"], "malware.exe", { type: "application/octet-stream" }));
    const badExtReq = new Request("https://app.example.com/api/chronomind/dataset", {
      method: "POST",
      headers: { Origin: "https://app.example.com" },
      body: badExtForm,
    });
    expect((await invokeDatasetRoute(badExtReq)).status).toBe(415);

    const declaredBigReq = new Request("https://app.example.com/api/chronomind/dataset", {
      method: "POST",
      headers: {
        Origin: "https://app.example.com",
        "content-length": String(11 * 1024 * 1024),
      },
      body: new FormData(),
    });
    expect((await invokeDatasetRoute(declaredBigReq)).status).toBe(413);
  });

  test("forwards valid CSV upload and returns backend TimelineResponse", async () => {
    globalThis.fetch = (async () =>
      new Response(JSON.stringify(makeTimeline("Archive", "ds-ok")), { status: 200 })) as typeof fetch;

    const validForm = new FormData();
    validForm.append("file", new File(["date,title\n1947,Independence"], "india.csv", { type: "text/csv" }));
    const req = new Request("https://app.example.com/api/chronomind/dataset?page=1&page_size=25", {
      method: "POST",
      headers: { Origin: "https://app.example.com" },
      body: validForm,
    });

    const resp = await invokeDatasetRoute(req);
    expect(resp.status).toBe(200);
    const body = (await resp.json()) as TimelineResponse;
    expect(body.dataset_id).toBe("ds-ok");
  });
});

describe("ChronoMind dev timeline persistence", () => {
  test("saves, filters by projectId, and caps dev timeline list", async () => {
    const sample = makeTimeline("French Revolution");
    const saved = await saveTimeline({
      mode: "archive",
      title: "French Revolution",
      projectId: "proj-1",
      payload: sample,
    });
    await saveTimeline({
      mode: "dataset",
      title: "Global Dataset",
      projectId: "proj-2",
      payload: makeTimeline("Global Dataset", "ds-2"),
    });

    const all = await listSavedTimelines();
    expect(all.some((item) => item.id === saved.id)).toBe(true);

    const proj1Only = await listSavedTimelines("proj-1");
    expect(proj1Only.every((item) => item.projectId === "proj-1")).toBe(true);
    expect(proj1Only.some((item) => item.id === saved.id)).toBe(true);
  });
});

describe("ChronoMind relationship graph builder", () => {
  const baseEvent = {
    raw_date_string: "",
    causes: [],
    leads_to: [],
    sources: ["Wikipedia"],
    conflict_flag: false,
    key_facts: [],
  };

  test("handles empty, single-node, causal, entity, and 8-node cap scenarios", () => {
    expect(buildRelationshipGraph([])).toEqual({ nodes: [], edges: [] });

    const single = buildRelationshipGraph([
      {
        ...baseEvent,
        id: "1",
        title: "Rome Founded",
        description: "Mythical founding",
        date_normalized: "-0753-04-21",
        people: ["Romulus"],
        locations: ["Rome"],
      },
    ]);
    expect(single.nodes).toHaveLength(1);
    expect(single.nodes[0].x).toBe(50);
    expect(single.nodes[0].yearLabel).toBe("753 BCE");
    expect(single.edges).toEqual([]);

    const multi = buildRelationshipGraph([
      {
        ...baseEvent,
        id: "e1",
        title: "Estates-General",
        description: "Convened in Versailles.",
        date_normalized: "1789-05-05",
        people: ["Louis XVI"],
        locations: ["Versailles"],
      },
      {
        ...baseEvent,
        id: "e2",
        title: "Storming of the Bastille",
        description: "Parisians stormed the Bastille.",
        date_normalized: "1789-07-14",
        people: ["Parisians"],
        locations: ["Paris"],
        related_to: "Estates-General",
      },
      {
        ...baseEvent,
        id: "e3",
        title: "Flight to Varennes",
        description: "Royal family attempted to flee.",
        date_normalized: "1791-06-20",
        people: ["Louis XVI"],
        locations: ["Varennes"],
      },
    ]);
    expect(multi.nodes).toHaveLength(3);
    expect(multi.edges.some((e) => e.fromId === "e1" && e.toId === "e2" && e.kind === "causal")).toBe(true);
    expect(multi.edges.some((e) => e.fromId === "e1" && e.toId === "e3" && e.kind === "entity")).toBe(true);

    const tenEvents = Array.from({ length: 10 }, (_, idx) => ({
      ...baseEvent,
      id: `n-${idx}`,
      title: `Event ${idx}`,
      description: "Event",
      date_normalized: `${1900 + idx}-01-01`,
      people: [],
      locations: [],
    }));
    expect(buildRelationshipGraph(tenEvents).nodes).toHaveLength(8);
  });

  test("buildEntityIndex and applyHookFilter power Entities and Causal/Verify views", () => {
    const events = [
      {
        ...baseEvent,
        id: "e1",
        title: "Independence",
        description: "India gained independence.",
        date_normalized: "1947-08-15",
        people: ["Mahatma Gandhi", "Jawaharlal Nehru"],
        locations: ["New Delhi"],
        sources: ["Archive", "Wikipedia"],
      },
      {
        ...baseEvent,
        id: "e2",
        title: "Republic Day",
        description: "Constitution adopted.",
        date_normalized: "1950-01-26",
        people: ["Jawaharlal Nehru"],
        locations: ["New Delhi"],
        related_to: "Independence",
        conflict_flag: true,
      },
    ];

    const idx = buildEntityIndex(events);
    expect(idx.people[0]).toMatchObject({ name: "Jawaharlal Nehru", count: 2 });
    expect(idx.locations[0]).toMatchObject({ name: "New Delhi", count: 2 });

    expect(applyHookFilter(events, "causal").map((e) => e.id)).toEqual(["e2"]);
    expect(applyHookFilter(events, "verify").map((e) => e.id)).toEqual(["e1", "e2"]);
    expect(applyHookFilter(events, "trace")).toHaveLength(2);
  });
});
