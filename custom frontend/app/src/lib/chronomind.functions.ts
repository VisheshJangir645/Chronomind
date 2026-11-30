import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";
import { listSavedTimelines, saveTimeline } from "./chronomind-timelines.server";
import {
  extractChronoMindText,
  fetchDatasetTimeline,
  queryChronoMind,
} from "./chronomind.server";
import type { TimelineResponse } from "./chronomind.types";

export const queryChronoMindFn = createServerFn({ method: "POST" })
  .validator(z.object({ query: z.string().trim().min(1).max(300) }))
  .handler(({ data }) => queryChronoMind(data.query));

export const extractChronoMindTextFn = createServerFn({ method: "POST" })
  .validator(z.object({ text: z.string().trim().min(10).max(50_000) }))
  .handler(({ data }) => extractChronoMindText(data.text));

export const filterDatasetTimelineFn = createServerFn({ method: "POST" })
  .validator(
    z.object({
      datasetId: z.string().min(1),
      q: z.string().optional(),
      startYear: z.number().int().optional(),
      endYear: z.number().int().optional(),
      actor: z.string().optional(),
      location: z.string().optional(),
      page: z.number().int().min(1).optional(),
      pageSize: z.number().int().min(1).max(100).optional(),
    }),
  )
  .handler(({ data }) => fetchDatasetTimeline(data));

export const listSavedTimelinesFn = createServerFn({ method: "POST" })
  .validator(z.object({ projectId: z.string().optional() }).optional())
  .handler(({ data }) => listSavedTimelines(data?.projectId));

export const saveTimelineFn = createServerFn({ method: "POST" })
  .validator(
    z.object({
      mode: z.enum(["archive", "dataset", "extract"]),
      title: z.string().trim().min(1).max(200),
      projectId: z.string().nullable().optional(),
      payload: z.custom<TimelineResponse>(
        (value) => typeof value === "object" && value !== null && Array.isArray((value as TimelineResponse).events),
      ),
    }),
  )
  .handler(({ data }) => saveTimeline(data));
