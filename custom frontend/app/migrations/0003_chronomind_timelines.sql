-- Persistent user/workspace-scoped ChronoMind timelines (additive D1 migration).
CREATE TABLE IF NOT EXISTS chronomind_timelines (
  id TEXT PRIMARY KEY,
  owner_key TEXT NOT NULL,
  project_id TEXT,
  mode TEXT NOT NULL,
  title TEXT NOT NULL,
  dataset_id TEXT,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS chronomind_timelines_owner_updated_idx
  ON chronomind_timelines (owner_key, updated_at DESC);

CREATE INDEX IF NOT EXISTS chronomind_timelines_project_idx
  ON chronomind_timelines (owner_key, project_id);
