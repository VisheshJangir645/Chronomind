import type { D1Database } from "@cloudflare/workers-types";
import type { TimelineResponse } from "./chronomind.types";
import { createServerFnf } from "./fnf.server";

export interface SavedTimelineRecord {
  id: string;
  projectId: string | null;
  mode: "archive" | "dataset" | "extract";
  title: string;
  datasetId: string | null;
  payload: TimelineResponse;
  createdAt: string;
  updatedAt: string;
}

interface TimelineRow {
  id: string;
  owner_key: string;
  project_id: string | null;
  mode: "archive" | "dataset" | "extract";
  title: string;
  dataset_id: string | null;
  payload_json: string;
  created_at: string;
  updated_at: string;
}

const devGlobal = globalThis as typeof globalThis & {
  __chronomindTimelineRows?: TimelineRow[];
};

function devRows(): TimelineRow[] {
  return (devGlobal.__chronomindTimelineRows ??= []);
}

async function database(): Promise<D1Database | null> {
  const isLocalDev = import.meta.env?.DEV === true || process.env.NODE_ENV === "test";
  try {
    const { bindings } = await import("./bindings.server");
    const db = bindings().DB;
    if (db) return db;
  } catch (error) {
    if (!isLocalDev) throw error;
  }
  if (isLocalDev) return null;
  throw new Error("ChronoMind database is unavailable because DB binding is not configured.");
}

async function resolveOwnerKey(): Promise<string> {
  try {
    const user = await createServerFnf().profile.getUser();
    if (user?.id) return `user:${user.id}`;
  } catch {
    // Guest fallback when unauthenticated
  }
  return "guest";
}

function rowToRecord(row: TimelineRow): SavedTimelineRecord {
  return {
    id: row.id,
    projectId: row.project_id,
    mode: row.mode,
    title: row.title,
    datasetId: row.dataset_id,
    payload: JSON.parse(row.payload_json) as TimelineResponse,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}

export async function listSavedTimelines(projectId?: string): Promise<SavedTimelineRecord[]> {
  const owner = await resolveOwnerKey();
  const db = await database();

  if (db == null) {
    return devRows()
      .filter((r) => r.owner_key === owner && (projectId == null || r.project_id === projectId))
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .slice(0, 20)
      .map(rowToRecord);
  }

  const stmt =
    projectId != null
      ? db
          .prepare(
            `SELECT id, owner_key, project_id, mode, title, dataset_id, payload_json, created_at, updated_at
             FROM chronomind_timelines
             WHERE owner_key = ? AND project_id = ?
             ORDER BY updated_at DESC
             LIMIT 20`,
          )
          .bind(owner, projectId)
      : db
          .prepare(
            `SELECT id, owner_key, project_id, mode, title, dataset_id, payload_json, created_at, updated_at
             FROM chronomind_timelines
             WHERE owner_key = ?
             ORDER BY updated_at DESC
             LIMIT 20`,
          )
          .bind(owner);

  const result = await stmt.all<TimelineRow>();
  return (result.results ?? []).map(rowToRecord);
}

export async function saveTimeline(input: {
  mode: "archive" | "dataset" | "extract";
  title: string;
  projectId?: string | null;
  payload: TimelineResponse;
}): Promise<SavedTimelineRecord> {
  const owner = await resolveOwnerKey();
  const db = await database();
  const id = crypto.randomUUID();
  const now = new Date().toISOString();
  const payloadJson = JSON.stringify(input.payload);
  const row: TimelineRow = {
    id,
    owner_key: owner,
    project_id: input.projectId ?? null,
    mode: input.mode,
    title: input.title,
    dataset_id: input.payload.dataset_id ?? null,
    payload_json: payloadJson,
    created_at: now,
    updated_at: now,
  };

  if (db == null) {
    const rows = devRows();
    rows.unshift(row);
    if (rows.length > 50) rows.length = 50;
    return rowToRecord(row);
  }

  await db
    .prepare(
      `INSERT INTO chronomind_timelines
         (id, owner_key, project_id, mode, title, dataset_id, payload_json, created_at, updated_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
    )
    .bind(
      row.id,
      row.owner_key,
      row.project_id,
      row.mode,
      row.title,
      row.dataset_id,
      row.payload_json,
      row.created_at,
      row.updated_at,
    )
    .run();

  return rowToRecord(row);
}
