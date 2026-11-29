import { useMemo, useRef, useState } from "react";
import { Button } from "@higgsfield/quanta/button";
import { Tabs } from "@higgsfield/quanta/tabs";
import { Typography } from "@higgsfield/quanta/typography";
import type { SavedTimelineRecord } from "@/lib/chronomind-timelines.server";
import type { ChronoEvent, TimelineFilterParams, TimelineResponse } from "@/lib/chronomind.types";

const QUICK_TOPICS = ["World War I", "French Revolution", "Roman Empire"] as const;

export function parseDateKey(dateStr?: string | null): [number, number, number] {
  if (!dateStr) return [Number.MAX_SAFE_INTEGER, 12, 31];
  const match = String(dateStr).trim().match(/^(-?\d+)(?:-(\d{1,2}))?(?:-(\d{1,2}))?/);
  if (!match) return [Number.MAX_SAFE_INTEGER, 12, 31];
  return [
    parseInt(match[1], 10),
    parseInt(match[2] ?? "1", 10),
    parseInt(match[3] ?? "1", 10),
  ];
}

export function formatYearLabel(dateStr?: string | null): string {
  const [year] = parseDateKey(dateStr);
  if (year === Number.MAX_SAFE_INTEGER) return "Unknown";
  return year < 0 ? `${Math.abs(year)} BCE` : String(year);
}

interface ChronologyWorkspaceProps {
  timeline: TimelineResponse | null;
  savedTimelines: SavedTimelineRecord[];
  mode: string;
  loading: boolean;
  error?: string | null;
  realGenerationCount: number;
  onRunQuery: (query: string) => void;
  onUploadDataset: (file: File) => void;
  onFilterDataset: (params: TimelineFilterParams) => void;
  onSelectSavedTimeline: (record: SavedTimelineRecord) => void;
  onReconstructEvent: (event: ChronoEvent) => void;
  onOpenAllGenerations: () => void;
  onOpenProjects: () => boolean;
  onFocusComposer: () => void;
}

export function ChronologyWorkspace({
  timeline,
  savedTimelines,
  mode,
  loading,
  error,
  realGenerationCount,
  onRunQuery,
  onUploadDataset,
  onFilterDataset,
  onSelectSavedTimeline,
  onReconstructEvent,
  onOpenAllGenerations,
  onOpenProjects,
  onFocusComposer,
}: ChronologyWorkspaceProps) {
  const [zoom, setZoom] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeActor, setActiveActor] = useState<string>("All");
  const [activeSource, setActiveSource] = useState<string>("All");
  const [searchTerm, setSearchTerm] = useState("");
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const sortedEvents = useMemo(() => {
    const raw = timeline?.events ?? [];
    return [...raw].sort((a, b) => {
      const [ya, ma, da] = parseDateKey(a.date_normalized || a.raw_date_string);
      const [yb, mb, db] = parseDateKey(b.date_normalized || b.raw_date_string);
      return ya - yb || ma - mb || da - db;
    });
  }, [timeline?.events]);

  const sourceTabs = useMemo(() => {
    const unique = new Set<string>();
    for (const ev of sortedEvents) {
      for (const src of ev.sources) unique.add(src);
    }
    return unique.size > 1 ? ["All", ...Array.from(unique)] : [];
  }, [sortedEvents]);

  const actorTabs = useMemo(() => {
    const facetActors = timeline?.facets?.available_actors ?? [];
    if (facetActors.length > 0) return ["All", ...facetActors.slice(0, 5)];
    const unique = new Set<string>();
    for (const ev of sortedEvents) {
      for (const person of ev.people) {
        unique.add(person);
        if (unique.size >= 5) break;
      }
      if (unique.size >= 5) break;
    }
    return ["All", ...Array.from(unique)];
  }, [sortedEvents, timeline?.facets?.available_actors]);

  const visibleEvents = useMemo(() => {
    let list = sortedEvents;
    if (activeSource !== "All") {
      list = list.filter((ev) => ev.sources.includes(activeSource));
    }
    if (timeline?.dataset_id) return list;
    if (activeActor === "All") return list;
    return list.filter((ev) => ev.people.includes(activeActor));
  }, [activeActor, activeSource, sortedEvents, timeline?.dataset_id]);

  const selectedIndex = useMemo(() => {
    if (visibleEvents.length === 0) return -1;
    const found = selectedId != null ? visibleEvents.findIndex((ev) => ev.id === selectedId) : -1;
    return found >= 0 ? found : 0;
  }, [selectedId, visibleEvents]);

  const selected = selectedIndex >= 0 ? visibleEvents[selectedIndex] : null;
  const prevEvent = selectedIndex > 0 ? visibleEvents[selectedIndex - 1] : null;
  const nextEvent =
    selectedIndex >= 0 && selectedIndex < visibleEvents.length - 1
      ? visibleEvents[selectedIndex + 1]
      : null;

  const firstYear = visibleEvents.length > 0 ? formatYearLabel(visibleEvents[0].date_normalized) : "—";
  const lastYear =
    visibleEvents.length > 0
      ? formatYearLabel(visibleEvents[visibleEvents.length - 1].date_normalized)
      : "—";

  const mapNodes = useMemo(() => visibleEvents.slice(0, 6), [visibleEvents]);

  const confidencePercent = useMemo(() => {
    if (!selected) return "—";
    const score = selected.confidence?.overall_score ?? selected.relevance_score;
    return score != null ? `${Math.round(score * 100)}%` : "—";
  }, [selected]);

  const handleActorTabChange = (actorValue: string) => {
    setActiveActor(actorValue);
    if (timeline?.dataset_id) {
      onFilterDataset({
        datasetId: timeline.dataset_id,
        q: searchTerm.trim() || undefined,
        actor: actorValue === "All" ? undefined : actorValue,
        page: 1,
        pageSize: timeline.page_size ?? 25,
      });
    }
  };

  const handleDatasetSearch = (nextSearch: string) => {
    setSearchTerm(nextSearch);
    if (timeline?.dataset_id) {
      onFilterDataset({
        datasetId: timeline.dataset_id,
        q: nextSearch.trim() || undefined,
        actor: activeActor === "All" ? undefined : activeActor,
        page: 1,
        pageSize: timeline.page_size ?? 25,
      });
    }
  };

  const handlePageChange = (nextPage: number) => {
    if (!timeline?.dataset_id) return;
    onFilterDataset({
      datasetId: timeline.dataset_id,
      q: searchTerm.trim() || undefined,
      actor: activeActor === "All" ? undefined : activeActor,
      page: nextPage,
      pageSize: timeline.page_size ?? 25,
    });
  };

  const currentPage = timeline?.page ?? 1;
  const pageSize = timeline?.page_size ?? 25;
  const totalCount = timeline?.total_count ?? visibleEvents.length;
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));

  return (
    <>
      {mode === "dataset" ? (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 bg-white/5 px-4 py-3">
          <div>
            <p className="text-sm font-medium text-q-text-primary">Dataset Mode (.csv, .tsv, .json, .jsonl)</p>
            <p className="text-xs text-q-text-secondary">
              Upload any historical dataset up to 10 MB / 5,000 rows to normalize dates, extract entities, and link events.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.tsv,.json,.jsonl"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) onUploadDataset(file);
                e.target.value = "";
              }}
            />
            <Button
              variant="secondary"
              size="sm"
              disabled={loading}
              onClick={() => fileInputRef.current?.click()}
            >
              {loading ? "Processing dataset..." : "Upload dataset file"}
            </Button>
          </div>
        </div>
      ) : null}

      {savedTimelines.length > 0 ? (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <span className="text-xs uppercase tracking-wider text-q-text-secondary">Recent archives:</span>
          {savedTimelines.slice(0, 5).map((item) => (
            <Button
              key={item.id}
              variant="ghost"
              size="sm"
              onClick={() => {
                setSelectedId(null);
                setActiveActor("All");
                onSelectSavedTimeline(item);
              }}
            >
              {item.title}
            </Button>
          ))}
        </div>
      ) : null}

      {error ? (
        <div className="mb-6 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-300">
          {error}
        </div>
      ) : null}

      <section className="chronomind-workspace">
        <div className="chronomind-workspace-head">
          <div>
            <span className="chronomind-label">02 / CHRONOLOGY</span>
            <h2>{timeline?.topic ?? "Ask a historical question or upload a dataset"}</h2>
            {timeline?.summary ? (
              <p className="mt-1 max-w-2xl text-sm text-q-text-secondary line-clamp-2">{timeline.summary}</p>
            ) : null}
          </div>
          <div className="chronomind-controls">
            {sourceTabs.length > 0 ? (
              <Tabs.Root
                variant="segmented"
                shape="pill"
                surface="glass"
                tone="glass"
                value={activeSource}
                onValueChange={(v) => setActiveSource(String(v))}
              >
                <Tabs.List items={sourceTabs.map((src) => ({ value: src, label: src }))} />
              </Tabs.Root>
            ) : null}
            {actorTabs.length > 1 ? (
              <Tabs.Root
                variant="segmented"
                shape="pill"
                surface="glass"
                tone="glass"
                value={activeActor}
                onValueChange={(v) => handleActorTabChange(String(v))}
              >
                <Tabs.List items={actorTabs.map((actor) => ({ value: actor, label: actor }))} />
              </Tabs.Root>
            ) : null}
            <div className="chronomind-zoom" aria-label="Timeline zoom">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setZoom((z) => Math.max(0.75, +(z - 0.25).toFixed(2)))}
              >
                -
              </Button>
              <span>{Math.round(zoom * 100)}%</span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setZoom((z) => Math.min(1.75, +(z + 0.25).toFixed(2)))}
              >
                +
              </Button>
            </div>
          </div>
        </div>

        {timeline?.dataset_id ? (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <input
              type="search"
              value={searchTerm}
              onChange={(e) => handleDatasetSearch(e.target.value)}
              placeholder="Filter dataset events by keyword..."
              className="w-full max-w-xs rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-sm text-q-text-primary placeholder:text-q-text-secondary focus:outline-none"
            />
            {totalPages > 1 ? (
              <div className="flex items-center gap-2 text-xs text-q-text-secondary">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={currentPage <= 1 || loading}
                  onClick={() => handlePageChange(currentPage - 1)}
                >
                  Prev page
                </Button>
                <span>
                  Page {currentPage} of {totalPages} ({totalCount} events)
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={currentPage >= totalPages || loading}
                  onClick={() => handlePageChange(currentPage + 1)}
                >
                  Next page
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}

        {visibleEvents.length === 0 ? (
          <div className="rounded-2xl border border-white/10 bg-white/5 p-8 text-center">
            <Typography as="p" variant="body-md-regular" color="secondary" className="mb-4">
              {loading
                ? "Retrieving historical records and normalizing chronology..."
                : "No timeline loaded yet. Query a historical topic above or pick a starting topic:"}
            </Typography>
            <div className="flex flex-wrap justify-center gap-2">
              {QUICK_TOPICS.map((topic) => (
                <Button
                  key={topic}
                  variant="tertiary"
                  size="sm"
                  disabled={loading}
                  onClick={() => onRunQuery(topic)}
                >
                  {topic}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <div className="chronomind-timeline-frame">
              <div
                className="chronomind-axis"
                style={{ transform: `scaleX(${zoom})`, transformOrigin: "left center" }}
              >
                <div className="chronomind-line" />
                {visibleEvents.map((event, index) => (
                  <button
                    key={event.id}
                    type="button"
                    className={`chronomind-event ${selected?.id === event.id ? "is-selected" : ""}`}
                    style={{ left: `${(index / Math.max(visibleEvents.length - 1, 1)) * 100}%` }}
                    onClick={() => setSelectedId(event.id)}
                    aria-label={`Open ${event.title}, ${formatYearLabel(event.date_normalized)}`}
                  >
                    <span className="chronomind-marker" />
                    <span className="chronomind-year">{formatYearLabel(event.date_normalized)}</span>
                    <span className="chronomind-event-title">{event.title}</span>
                    <span className="chronomind-event-type">
                      {event.locations[0] ?? event.sources[0] ?? "Archive"}
                    </span>
                  </button>
                ))}
              </div>
              <div className="chronomind-range">
                <span>{firstYear}</span>
                <span>{lastYear}</span>
              </div>
            </div>

            {selected ? (
              <div className="chronomind-detail-grid">
                <article className="chronomind-event-sheet">
                  <div className="chronomind-sheet-index">
                    {selected.date_normalized}
                    {selected.raw_date_string && selected.raw_date_string !== selected.date_normalized
                      ? ` (${selected.raw_date_string})`
                      : ""}
                  </div>
                  <div className="chronomind-sheet-type">
                    {selected.locations.join(", ") || selected.sources.join(", ")}
                  </div>
                  <h3>{selected.title}</h3>
                  <p>{selected.description}</p>
                  {selected.people.length > 0 ? (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {selected.people.map((person) => (
                        <span
                          key={person}
                          className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-xs text-q-text-secondary"
                        >
                          {person}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <div className="chronomind-links">
                    <button
                      type="button"
                      disabled={prevEvent == null}
                      onClick={() => prevEvent && setSelectedId(prevEvent.id)}
                      className="disabled:opacity-40"
                    >
                      ← preceding event
                    </button>
                    <button
                      type="button"
                      disabled={nextEvent == null}
                      onClick={() => nextEvent && setSelectedId(nextEvent.id)}
                      className="disabled:opacity-40"
                    >
                      next event →
                    </button>
                  </div>
                </article>
                <aside className="chronomind-source-sheet">
                  <div className="chronomind-label">TRACE / EVIDENCE</div>
                  {selected.conflict_flag ? (
                    <div className="mb-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
                      Date conflict detected across sources
                    </div>
                  ) : null}
                  <div className="chronomind-confidence">
                    <span>{selected.confidence ? "Confidence" : "Relevance"}</span>
                    <strong>{confidencePercent}</strong>
                  </div>
                  {selected.confidence ? (
                    <>
                      <div className="chronomind-source-row">
                        <span>Source agreement</span>
                        <span>{Math.round(selected.confidence.source_agreement * 100)}%</span>
                      </div>
                      <div className="chronomind-source-row">
                        <span>Temporal consistency</span>
                        <span>{Math.round(selected.confidence.temporal_consistency * 100)}%</span>
                      </div>
                    </>
                  ) : null}
                  <div className="chronomind-source-row">
                    <span>Sources</span>
                    <span>{selected.sources.join(", ")}</span>
                  </div>
                  <div className="chronomind-source-row">
                    <span>People linked</span>
                    <span>{selected.people.length} entities</span>
                  </div>
                  <div className="chronomind-source-row">
                    <span>Preceding link</span>
                    <span>{selected.related_to ? selected.related_to.slice(0, 28) : "Root event"}</span>
                  </div>
                  {selected.key_facts.length > 0 ? (
                    <div className="mt-3 space-y-1 border-t border-white/10 pt-2 text-xs text-q-text-secondary">
                      {selected.key_facts.slice(0, 3).map((fact) => (
                        <p key={fact} className="line-clamp-2">
                          • {fact}
                        </p>
                      ))}
                    </div>
                  ) : null}
                  <div className="mt-3 flex flex-col gap-2">
                    <Button variant="primary" size="sm" onClick={() => onReconstructEvent(selected)}>
                      Reconstruct moment
                    </Button>
                    <Button variant="tertiary" size="sm" onClick={onOpenAllGenerations}>
                      Open generated archive media
                    </Button>
                  </div>
                </aside>
              </div>
            ) : null}
          </>
        )}
      </section>

      <section className="chronomind-map-section">
        <div className="chronomind-map-copy">
          <span className="chronomind-label">03 / RELATIONSHIP MAP</span>
          <h2>History is not a list.</h2>
          <p>
            ChronoMind surfaces the links between events, places and people so the gaps between dates become visible.
          </p>
        </div>
        <div className="chronomind-network" aria-label="Relationship map">
          {mapNodes.length === 0 ? (
            <span className="text-xs text-q-text-secondary">Load a timeline to inspect event links.</span>
          ) : (
            mapNodes.map((node, idx) => {
              const slotClasses = ["node-a", "node-b", "node-c", "node-d", "node-e", "node-a"];
              return (
                <button
                  key={node.id}
                  type="button"
                  onClick={() => setSelectedId(node.id)}
                  className={`node ${slotClasses[idx % slotClasses.length]}`}
                  title={node.title}
                >
                  {formatYearLabel(node.date_normalized)}
                </button>
              );
            })
          )}
          {mapNodes.length > 1 ? <span className="edge edge-a" /> : null}
          {mapNodes.length > 2 ? <span className="edge edge-b" /> : null}
          {mapNodes.length > 3 ? <span className="edge edge-c" /> : null}
          {mapNodes.length > 4 ? <span className="edge edge-d" /> : null}
        </div>
      </section>

      <section className="chronomind-footer-grid">
        <div>
          <span className="chronomind-label">{realGenerationCount} / GENERATED MEDIA</span>
          <h2>Reconstruct a moment.</h2>
          <p>
            Use the composer above or click Reconstruct moment on any event to turn an extracted historical moment into a visual scene.
          </p>
        </div>
        <div className="chronomind-actions">
          <Button variant="marketingPrimary" size="md" onClick={onFocusComposer}>
            Explore another query
          </Button>
          <Button variant="tertiary" size="md" onClick={() => onOpenProjects()}>
            Open archive projects
          </Button>
        </div>
      </section>
    </>
  );
}
