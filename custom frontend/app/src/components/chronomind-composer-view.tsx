import type { ComponentProps } from "react";
import { Typography } from "@higgsfield/quanta/typography";
import { ChronologyWorkspace } from "@/components/chronomind-workspace";
import { StudioPromptBox } from "@/components/studio-prompt-box";
import type { SavedTimelineRecord } from "@/lib/chronomind-timelines.server";
import type { ColumnMapping, TimelineFilterParams, TimelineResponse } from "@/lib/chronomind.types";

export type StudioDockProps = Omit<ComponentProps<typeof StudioPromptBox>, "className" | "surface">;

export function ChronoMindComposerView({
  dock,
  timeline,
  savedTimelines,
  timelineLoading,
  timelineProgress,
  timelineStatusLabel,
  timelineError,
  activeFormat,
  activeHook,
  onRunQuery,
  onUploadDataset,
  onFilterDataset,
  onSelectSavedTimeline,
  projectError,
}: {
  dock: StudioDockProps;
  timeline: TimelineResponse | null;
  savedTimelines: SavedTimelineRecord[];
  timelineLoading: boolean;
  timelineProgress?: number | null;
  timelineStatusLabel?: string | null;
  timelineError?: string | null;
  activeFormat: string;
  activeHook: string;
  onRunQuery: (query: string) => void;
  onUploadDataset: (file: File, mapping?: ColumnMapping) => void;
  onFilterDataset: (params: TimelineFilterParams) => void;
  onSelectSavedTimeline: (record: SavedTimelineRecord) => void;
  projectError?: string;
}) {
  return (
    <div className="chronomind-shell min-h-0 flex-1 overflow-y-auto">
      <section className="chronomind-hero">
        <div className="chronomind-kicker">
          <span className="chronomind-pulse" /> CHRONOMIND / HISTORICAL INTELLIGENCE
        </div>
        <div className="chronomind-hero-grid">
          <div>
            <Typography as="h1" variant="display-lg-bold" color="primary" className="chronomind-title">
              Memory,
              <br />
              <span>mapped.</span>
            </Typography>
            <Typography as="p" variant="body-md-regular" color="secondary" className="chronomind-intro">
              Turn questions and historical datasets into an explorable chronology. Follow events,
              people, places and the relationships that connect them.
            </Typography>
          </div>
          <div className="chronomind-stamp" aria-hidden="true">
            <span>ARCHIVE</span>
            <strong>01</strong>
            <span>QUERY / TRACE / VERIFY</span>
          </div>
        </div>
      </section>

      <section id="chronomind-composer" className="chronomind-query-band">
        <div className="chronomind-query-copy">
          <span className="chronomind-label">01 / ASK THE ARCHIVE</span>
          <h2>What happened, and what connects it?</h2>
          <p>Try a question, upload a dataset, or start from a saved chronology.</p>
        </div>
        <StudioPromptBox {...dock} />
      </section>

      <ChronologyWorkspace
        timeline={timeline}
        savedTimelines={savedTimelines}
        mode={dock.mode}
        activeFormat={activeFormat}
        activeHook={activeHook}
        loading={timelineLoading}
        loadingProgress={timelineProgress}
        loadingLabel={timelineStatusLabel}
        error={timelineError}
        onRunQuery={onRunQuery}
        onUploadDataset={onUploadDataset}
        onFilterDataset={onFilterDataset}
        onSelectSavedTimeline={onSelectSavedTimeline}
      />

      {projectError ? (
        <Typography as="p" variant="body-sm-regular" color="danger" className="px-4 pb-8">
          {projectError}
        </Typography>
      ) : null}
    </div>
  );
}
