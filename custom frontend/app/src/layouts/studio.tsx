import type { ComponentProps, CSSProperties } from "react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import type { SubmitInputFor } from "@higgsfield/fnf/client";
import {
  costQueryOptions,
  flattenFeedPages,
  jobsFeedQueryOptions,
  prependGenerations,
  useFnfJobClient,
  useFnfMediaClient,
  useFnfScopeKey,
  useGenerationRun,
  useLiveFeedGenerations,
} from "@higgsfield/fnf-react";
import { Box as Icon3dBoxTopOutlined } from "lucide-react";
import { PaintBucket as IconBucketOutlined } from "lucide-react";
import { Compass as IconExploreOutlined } from "lucide-react";
import { Folder as IconProjectsOutlined } from "lucide-react";
import { Plus as IconPlusMediumOutlined } from "lucide-react";
import {
  PanelLeftClose as IconSidebarHiddenLeftWideOutlined,
  PanelLeftOpen as IconSidebarVisibleLeftWideOutlined,
} from "lucide-react";
import { Globe as IconWorldOutlined } from "lucide-react";
import { House as IconHomeFilled, Images as IconImagesFilled } from "@phosphor-icons/react";
import { Icon } from "@higgsfield/quanta/icon";
import { Button } from "@higgsfield/quanta/button";
import { Loader } from "@higgsfield/quanta/loader";
import { Modal } from "@higgsfield/quanta/modal";
import { Sidebar } from "@higgsfield/quanta/sidebar";
import { Tabs } from "@higgsfield/quanta/tabs";
import { Typography } from "@higgsfield/quanta/typography";
import type {
  AssetLibraryItem,
  AssetLibraryPagination,
  AssetSelection,
} from "@/components/asset-library";
import type { GalleryItem } from "@/components/gallery";
import {
  extractChronoMindTextFn,
  filterDatasetTimelineFn,
  listSavedTimelinesFn,
  queryChronoMindFn,
  saveTimelineFn,
} from "@/lib/chronomind.functions";
import { uploadDatasetFile } from "@/lib/chronomind.browser";
import type { SavedTimelineRecord } from "@/lib/chronomind-timelines.server";
import type { ChronoEvent, ColumnMapping, TimelineFilterParams, TimelineResponse } from "@/lib/chronomind.types";
import { ChronologyWorkspace } from "@/components/chronomind-workspace";
import { IconTile } from "@/components/icon-tile";
import { MyProjects } from "@/components/my-projects";
import type { MyProjectsProject } from "@/components/my-projects";
import { ProjectActions } from "@/components/project-actions";
import { ProjectCreateModal } from "@/components/project-create-modal";
import { SignInModal } from "@/components/sign-in-modal";
import { StudioPromptBox } from "@/components/studio-prompt-box";
import type {
  PromptModeOption,
  PromptSettingOption,
  PromptUploadOption,
} from "@/components/studio-prompt-box";
import type { TemplateItem } from "@/components/template-picker";
import { UserGenerations } from "@/components/user-generations";
import { appFaviconUrl, appMeta } from "@/lib/app-meta";
import { cn } from "@/lib/utils";
import { getSignInUrl, GUEST_SCOPE_KEY, STUDIO_JOBS, uploadAsset } from "@/lib/fnf.browser";
import {
  generationToAssetItem,
  generationToGalleryItem,
  getGenerationFailureLabel,
  getGenerationStatusLabel,
  mediaRefToAssetItem,
  selectGenerationMedia,
} from "@/lib/higgsfield-generation-results";
import {
  flattenMediaPages,
  getNextCursor,
  getNextStudioCursor,
  indexProjectItems,
} from "@/lib/studio-history";
import { linkProjectWithOneRetry } from "@/lib/project-link-retry";
import {
  createStudioProjectFn,
  deleteStudioProjectFn,
  linkStudioGenerationsFn,
  listStudioProjectsFn,
  renameStudioProjectFn,
} from "@/lib/studio-projects.functions";

/**
 * Production-ready Studio scaffold: one FNF-backed prompt state is shared by
 * the home and history docks; uploads are durable; history is cursor-paged and
 * virtualized; app projects and generation links are scoped/persisted in D1.
 * Keep the four Studio pillars when adapting: sidebar, hero, prompt dock, feed.
 */

type StudioGenerationInput = SubmitInputFor<typeof STUDIO_JOBS>;
type StudioProject = MyProjectsProject;
type StudioDockProps = Omit<ComponentProps<typeof StudioPromptBox>, "className" | "surface">;
type StudioView = { kind: "home" } | { kind: "all" } | { kind: "project"; projectId: string };

const HISTORY_QUERY = { type: "video" as const, size: 40 };
const IMAGE_LIBRARY_QUERY = { type: "image" as const, size: 40 };

const FORMATS = [
  { value: "timeline", title: "Timeline", subtitle: "Chronological extraction" },
  { value: "entities", title: "Entities", subtitle: "People, places and events" },
  { value: "relationships", title: "Relationships", subtitle: "Connected event clusters" },
  { value: "evidence", title: "Evidence", subtitle: "Source-aware chronology" },
];

const HOOKS = [
  { value: "trace", title: "Trace", },
  { value: "compare", title: "Compare", },
  { value: "causal", title: "Causal chain", },
  { value: "verify", title: "Verify", },
];

const PROMPT_MODES: PromptModeOption[] = [
  { id: "archive", label: "Archive", icon: IconWorldOutlined },
  { id: "dataset", label: "Dataset", icon: Icon3dBoxTopOutlined },
];

const PROMPT_SETTINGS: PromptSettingOption[] = [
  {
    id: "format",
    start: <Icon as={IconBucketOutlined} size="sm" />,
    defaultValue: "timeline",
    options: FORMATS,
  },
  {
    id: "hook",
    start: <Icon as={IconBucketOutlined} size="sm" />,
    defaultValue: "trace",
    options: HOOKS,
  },
];

const PROMPT_UPLOADS: Array<Pick<PromptUploadOption, "id" | "label">> = [
  { id: "source", label: "Source file" },
  { id: "context", label: "Context" },
];

const GALLERY_TABS = [
  { value: "explore", label: "Explore", start: <Icon size="sm" as={IconExploreOutlined} /> },
  {
    value: "projects",
    label: "My Projects",
    start: <Icon size="sm" as={IconProjectsOutlined} />,
  },
];

const HERO_GLOW =
  "radial-gradient(60% 80% at 50% 0%, rgba(160,164,170,0.14) 0%, rgba(160,164,170,0.05) 42%, transparent 72%)";
const HERO_DOTS = "radial-gradient(rgba(255,255,255,0.2) 1px, transparent 1px)";
const HERO_DOTS_MASK =
  "radial-gradient(55% 70% at 50% 0%, #000 0%, rgba(0,0,0,0.35) 45%, transparent 75%)";

function generationTimestamp(item: GalleryItem): number {
  if (typeof item.createdAt === "number") {
    return item.createdAt > 10_000_000_000 ? item.createdAt : item.createdAt * 1000;
  }
  if (typeof item.createdAt === "string") {
    const timestamp = Date.parse(item.createdAt);
    return Number.isNaN(timestamp) ? Number.NEGATIVE_INFINITY : timestamp;
  }
  return Number.NEGATIVE_INFINITY;
}

function latestProjectCover(
  project: StudioProject,
  generations: GalleryItem[],
): string | undefined {
  const matching = generations.filter((item) => item.status === "ready" && item.src !== "");
  if (matching.length === 0) return project.cover;
  return matching.reduce((latest, item) =>
    generationTimestamp(item) > generationTimestamp(latest) ? item : latest,
  ).src;
}

function useRequiredFnfScopeKey(): string {
  const scopeKey = useFnfScopeKey();
  if (scopeKey == null) throw new Error("Studio requires a user/workspace cache scope.");
  return scopeKey;
}

function StudioSidebar({
  view,
  onViewChange,
  projects,
  onCreateProject,
  onRenameProject,
  onDeleteProject,
  onClose,
}: {
  view: StudioView;
  onViewChange: (view: StudioView) => void;
  projects: StudioProject[];
  onCreateProject: (name: string) => Promise<void>;
  onRenameProject: (projectId: string, name: string) => Promise<void>;
  onDeleteProject: (projectId: string) => Promise<void>;
  onClose?: () => void;
}) {
  const title = appMeta.og_title?.trim() || "Studio";
  const handleNavigation = (nextView: StudioView) => {
    onViewChange(nextView);
    onClose?.();
  };

  return (
    <Sidebar.Root
      product="marketing-studio"
      flush={onClose != null}
      className={cn(onClose == null ? "m-2.5" : "m-0 !w-full")}
      style={
        {
          height: onClose == null ? "calc(100% - 20px)" : "100%",
          ["--q-sidebar-radius" as string]: onClose == null ? "12px" : "0px",
        } as CSSProperties
      }
    >
      <Sidebar.Header>
        <Sidebar.Switcher>
          <Sidebar.Logo>
            <span className="relative flex size-6 items-center justify-center overflow-hidden rounded-q-200 bg-q-brand-primary text-q-text-inverse">
              <span className="studio-sidebar-logo-mark flex size-full items-center justify-center">
                {appFaviconUrl != null ? (
                  <img src={appFaviconUrl} alt="" className="size-full object-cover" />
                ) : (
                  <span aria-hidden className="text-q-caption-xs-bold">
                    {title.slice(0, 1).toUpperCase()}
                  </span>
                )}
              </span>
              <span
                aria-hidden
                className="studio-sidebar-expand-icon pointer-events-none absolute inset-0 flex items-center justify-center"
              >
                <Icon as={IconSidebarVisibleLeftWideOutlined} size="md" />
              </span>
            </span>
          </Sidebar.Logo>
          <Sidebar.Title>{title}</Sidebar.Title>
        </Sidebar.Switcher>
        <Sidebar.Toggle
          aria-label={onClose != null ? "Close navigation" : undefined}
          onClick={
            onClose != null
              ? (event) => {
                  event.preventDefault();
                  onClose();
                }
              : undefined
          }
        >
          <Icon as={IconSidebarHiddenLeftWideOutlined} size="md" />
        </Sidebar.Toggle>
      </Sidebar.Header>

      <Sidebar.Body>
        <Sidebar.Section>
          <Sidebar.SectionItems>
            <Sidebar.Item
              selected={view.kind === "home"}
              onClick={() => handleNavigation({ kind: "home" })}
              start={<IconTile as={IconHomeFilled} gradient="blue" />}
              title="Chronology"
            />
            <Sidebar.Item
              selected={view.kind === "all"}
              onClick={() => handleNavigation({ kind: "all" })}
              start={<IconTile as={IconImagesFilled} gradient="purple" />}
              title="Generated Archive"
            />
          </Sidebar.SectionItems>
        </Sidebar.Section>

        <Sidebar.Section>
          <Sidebar.SectionHeader>
            <Sidebar.SectionTitle>Projects</Sidebar.SectionTitle>
            <Sidebar.SectionActions>
              <ProjectCreateModal
                onCreate={onCreateProject}
                trigger={
                  <Sidebar.ActionButton aria-label="New project">
                    <Icon as={IconPlusMediumOutlined} size="md" />
                  </Sidebar.ActionButton>
                }
              />
            </Sidebar.SectionActions>
          </Sidebar.SectionHeader>
          <Sidebar.SectionItems>
            {projects.length === 0 ? (
              <ProjectCreateModal
                onCreate={onCreateProject}
                trigger={
                  <Sidebar.Item
                    variant="project"
                    start={
                      <span className="relative flex size-6 items-center justify-center overflow-hidden rounded-q-200 border border-[rgba(197,197,197,0.3)] bg-[rgba(255,255,255,0.04)] text-q-icon-secondary shadow-[0_5px_6px_rgba(0,0,0,0.1),inset_0_-0.3px_5px_rgba(185,185,185,0.35)] backdrop-blur-[3.7px]">
                        <Icon as={IconPlusMediumOutlined} size="sm" />
                      </span>
                    }
                    title={
                      <span className="text-q-label-sm-medium text-q-text-secondary">
                        Add project
                      </span>
                    }
                  />
                }
              />
            ) : (
              projects.map((project) => {
                return (
                  <Sidebar.Item
                    key={project.id}
                    variant="project"
                    selected={view.kind === "project" && view.projectId === project.id}
                    onClick={() =>
                      handleNavigation({ kind: "project", projectId: project.id })
                    }
                    start={
                      <Sidebar.ProjectThumbnail
                        src={project.cover}
                        alt={project.cover ? `Latest generation in ${project.name}` : ""}
                        fallback={project.name.slice(0, 1).toUpperCase()}
                      />
                    }
                    title={project.name}
                    meta={project.generationCount.toLocaleString("en-US")}
                    action={
                      <ProjectActions
                        projectName={project.name}
                        onRename={(name) => onRenameProject(project.id, name)}
                        onDelete={() => onDeleteProject(project.id)}
                      />
                    }
                    actionVisibility="hover"
                  />
                );
              })
            )}
          </Sidebar.SectionItems>
        </Sidebar.Section>
      </Sidebar.Body>
    </Sidebar.Root>
  );
}

function BeforeState({
  generations,
  dock,
  timeline,
  savedTimelines,
  timelineLoading,
  timelineError,
  onRunQuery,
  onUploadDataset,
  onFilterDataset,
  onSelectSavedTimeline,
  onReconstructEvent,
  onOpenAllGenerations,
  onOpenProjects,
  projectError,
}: {
  generations: GalleryItem[];
  dock: StudioDockProps;
  timeline: TimelineResponse | null;
  savedTimelines: SavedTimelineRecord[];
  timelineLoading: boolean;
  timelineError?: string | null;
  onRunQuery: (query: string) => void;
  onUploadDataset: (file: File, mapping?: ColumnMapping) => void;
  onFilterDataset: (params: TimelineFilterParams) => void;
  onSelectSavedTimeline: (record: SavedTimelineRecord) => void;
  onReconstructEvent: (event: ChronoEvent) => void;
  onOpenAllGenerations: () => void;
  onOpenProjects: () => boolean;
  projectError?: string;
}) {
  const realGenerationCount = generations.filter((item) => item.status === "ready").length;

  return (
    <div className="chronomind-shell min-h-0 flex-1 overflow-y-auto">
      <section className="chronomind-hero">
        <div className="chronomind-kicker"><span className="chronomind-pulse" /> CHRONOMIND / HISTORICAL INTELLIGENCE</div>
        <div className="chronomind-hero-grid">
          <div>
            <Typography as="h1" variant="display-lg-bold" color="primary" className="chronomind-title">
              Memory,<br /><span>mapped.</span>
            </Typography>
            <Typography as="p" variant="body-md-regular" color="secondary" className="chronomind-intro">
              Turn questions and historical datasets into an explorable chronology. Follow events, people, places and the relationships that connect them.
            </Typography>
          </div>
          <div className="chronomind-stamp" aria-hidden="true">
            <span>ARCHIVE</span><strong>01</strong><span>QUERY / TRACE / VERIFY</span>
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
        loading={timelineLoading}
        error={timelineError}
        realGenerationCount={realGenerationCount}
        onRunQuery={onRunQuery}
        onUploadDataset={onUploadDataset}
        onFilterDataset={onFilterDataset}
        onSelectSavedTimeline={onSelectSavedTimeline}
        onReconstructEvent={onReconstructEvent}
        onOpenAllGenerations={onOpenAllGenerations}
        onOpenProjects={onOpenProjects}
        onFocusComposer={() =>
          document.getElementById("chronomind-composer")?.scrollIntoView({ behavior: "smooth" })
        }
      />

      {projectError ? <Typography as="p" variant="body-sm-regular" color="danger" className="px-4 pb-8">{projectError}</Typography> : null}
    </div>
  );
}

function AfterPromptDock({ dock }: { dock: StudioDockProps }) {
  return (
    <div
      className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-center px-2 pb-2 pt-16 sm:px-4 sm:pb-4 sm:pt-24"
      style={{
        backgroundImage:
          "linear-gradient(to bottom, transparent 0%, var(--hf-color-background-primary) 100%)",
      }}
    >
      <StudioPromptBox
        {...dock}
        surface="glass"
        className="pointer-events-auto w-[900px] max-w-full"
      />
    </div>
  );
}

function GenerationsState({
  items,
  previewItems,
  title,
  loading,
  error,
  hasMore,
  loadingMore,
  onLoadMore,
  manualLoadMore,
  dock,
}: {
  items: GalleryItem[];
  previewItems: GalleryItem[];
  title: string;
  loading: boolean;
  error?: string;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => Promise<unknown>;
  manualLoadMore: boolean;
  dock: StudioDockProps;
}) {
  const emptyStateImages = useMemo(() => {
    const ready = previewItems
      .filter((item) => item.status === "ready" && item.src !== "")
      .slice(0, 3)
      .map((item) => item.src);
    const neutral = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='600' height='360' viewBox='0 0 600 360'%3E%3Crect width='600' height='360' fill='%23101210'/%3E%3Cpath d='M60 180h480' stroke='%23b99470' stroke-opacity='.35'/%3E%3Ccircle cx='300' cy='180' r='28' fill='none' stroke='%23b99470' stroke-opacity='.7'/%3E%3C/svg%3E";
    return [ready[0] ?? neutral, ready[1] ?? neutral, ready[2] ?? neutral] as const;
  }, [previewItems]);
  const showBlockingError = error != null && items.length === 0 && !import.meta.env.DEV;
  const showInlineError = error != null && !import.meta.env.DEV;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="flex min-h-0 flex-1 flex-col px-2 pb-[22rem] pt-2 sm:px-4 sm:pb-40 sm:pt-4">
        {loading ? (
          <div className="flex h-full items-center justify-center">
            <Loader size="md" color="neutral" aria-label="Loading generation history" />
          </div>
        ) : showBlockingError ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <Typography as="p" variant="body-sm-regular" color="danger">
              {error}
            </Typography>
            <Button variant="tertiary" size="sm" onClick={() => void onLoadMore()}>
              Retry
            </Button>
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col gap-3">
            {showInlineError ? (
              <div className="flex shrink-0 items-center justify-between gap-3 rounded-q-300 bg-q-transparent-light-05 px-3 py-2">
                <Typography as="p" variant="caption-sm-regular" color="danger">
                  {error}
                </Typography>
                <Button variant="tertiary" size="xs" onClick={() => void onLoadMore()}>
                  Retry
                </Button>
              </div>
            ) : null}
            <UserGenerations
              items={items}
              title={title}
              emptyState={{
                images: emptyStateImages,
                title:
                  title === "All Generations" ? "No generations yet" : `No generations in ${title}`,
                description: "Describe an idea below, then generate the first result.",
              }}
              hasMore={hasMore && !manualLoadMore}
              loadingMore={loadingMore}
              onLoadMore={onLoadMore}
            />
            {manualLoadMore && hasMore ? (
              <div className="flex shrink-0 justify-center">
                <Button
                  variant="tertiary"
                  size="sm"
                  disabled={loadingMore}
                  onClick={() => void onLoadMore()}
                >
                  {loadingMore ? "Loading…" : "Load older"}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </div>
      <AfterPromptDock dock={dock} />
    </div>
  );
}

export function StudioTemplate() {
  const jobClient = useFnfJobClient<typeof STUDIO_JOBS>();
  const mediaClient = useFnfMediaClient();
  const scopeKey = useRequiredFnfScopeKey();
  const isGuest = scopeKey === GUEST_SCOPE_KEY;
  const queryClient = useQueryClient();
  const run = useGenerationRun(jobClient, { scopeKey });
  const [view, setView] = useState<StudioView>({ kind: "home" });
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState("archive");
  const [settingValues, setSettingValues] = useState<Record<string, string>>({
    format: "timeline",
    hook: "trace",
  });
  const [activeTimeline, setActiveTimeline] = useState<TimelineResponse | null>(null);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const [references, setReferences] = useState<Record<string, AssetSelection | undefined>>({});
  const [localUploads, setLocalUploads] = useState<AssetLibraryItem[]>([]);
  const [linkOverrides, setLinkOverrides] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pendingSignInUrl, setPendingSignInUrl] = useState<string | null>(null);
  const prependedIds = useRef(new Set<string>());
  const linkingIds = useRef(new Set<string>());
  const runProjectId = useRef<string | undefined>(undefined);
  const navigateToAllOnSubmitRef = useRef(false);
  const projectsQueryKey = useMemo(
    () => ["studio", "scope", scopeKey, "projects"] as const,
    [scopeKey],
  );

  const history = useInfiniteQuery({
    ...jobsFeedQueryOptions(jobClient, HISTORY_QUERY, { scopeKey }),
    getNextPageParam: getNextStudioCursor,
    select: flattenFeedPages,
    enabled: !isGuest,
  });
  const imageHistory = useInfiniteQuery({
    ...jobsFeedQueryOptions(jobClient, IMAGE_LIBRARY_QUERY, { scopeKey }),
    getNextPageParam: getNextStudioCursor,
    select: flattenFeedPages,
    enabled: !isGuest,
  });
  const liveGenerations = useMemo(
    () => [...(history.data ?? []), ...(imageHistory.data ?? [])],
    [history.data, imageHistory.data],
  );
  useLiveFeedGenerations(jobClient, liveGenerations, { scopeKey });
  const persistedUploads = useInfiniteQuery({
    queryKey: ["fnf", "scope", scopeKey, "media", "image"],
    queryFn: ({ pageParam }) =>
      mediaClient.list({
        type: "image",
        size: 40,
        ...(pageParam !== undefined ? { cursor: pageParam } : {}),
      }),
    initialPageParam: undefined as string | number | undefined,
    getNextPageParam: getNextCursor,
    select: flattenMediaPages,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
    enabled: !isGuest,
  });
  const projectData = useQuery({
    queryKey: projectsQueryKey,
    queryFn: () => listStudioProjectsFn(),
    refetchOnWindowFocus: false,
    enabled: !isGuest,
  });
  const savedTimelinesQueryKey = useMemo(
    () => ["chronomind", "scope", scopeKey, "timelines"] as const,
    [scopeKey],
  );
  const savedTimelinesQuery = useQuery({
    queryKey: savedTimelinesQueryKey,
    queryFn: () => listSavedTimelinesFn(),
    refetchOnWindowFocus: false,
  });

  const generations = useMemo(() => {
    const runIds = new Set(run.generations.map((generation) => generation.id));
    return [
      ...run.generations,
      ...(history.data ?? []).filter((generation) => !runIds.has(generation.id)),
    ];
  }, [history.data, run.generations]);
  const generationProjects = useMemo(() => {
    const result: Record<string, string> = {};
    for (const link of projectData.data?.links ?? []) result[link.generationId] = link.projectId;
    return { ...result, ...linkOverrides };
  }, [linkOverrides, projectData.data?.links]);
  const galleryItems = useMemo(
    () =>
      generations
        .map((generation) => generationToGalleryItem(generation, generationProjects[generation.id]))
        .filter((item): item is GalleryItem => item != null),
    [generationProjects, generations],
  );
  const projectItems = useMemo(() => indexProjectItems(galleryItems), [galleryItems]);
  const projects = useMemo<StudioProject[]>(
    () =>
      (projectData.data?.projects ?? []).map((project) => {
        const items = projectItems.get(project.id) ?? [];
        const base: StudioProject = {
          id: project.id,
          name: project.name,
          generationCount: project.generationCount,
          updatedAt: project.updatedAt,
        };
        const cover = latestProjectCover(base, items);
        return cover ? { ...base, cover } : base;
      }),
    [projectData.data?.projects, projectItems],
  );
  const selectedProject = useMemo(
    () =>
      view.kind === "project"
        ? projects.find((project) => project.id === view.projectId)
        : undefined,
    [projects, view],
  );
  const visibleItems = useMemo(
    () => (view.kind === "project" ? (projectItems.get(view.projectId) ?? []) : galleryItems),
    [galleryItems, projectItems, view],
  );
  const libraryGenerations = useMemo(() => {
    const generationIds = new Set(generations.map((generation) => generation.id));
    return [
      ...generations,
      ...(imageHistory.data ?? []).filter((generation) => !generationIds.has(generation.id)),
    ];
  }, [generations, imageHistory.data]);

  const libraryItems = useMemo(() => {
    const localIds = new Set(localUploads.map((item) => item.ref?.id));
    return [
      ...localUploads,
      ...(persistedUploads.data ?? [])
        .filter((ref) => !localIds.has(ref.id))
        .map(mediaRefToAssetItem)
        .filter((item): item is AssetLibraryItem => item != null),
      ...libraryGenerations
        .map(generationToAssetItem)
        .filter((item): item is AssetLibraryItem => item != null),
    ];
  }, [libraryGenerations, localUploads, persistedUploads.data]);
  const loadMoreUploads =
    persistedUploads.data == null ||
    (persistedUploads.error != null && !persistedUploads.isFetchNextPageError)
      ? persistedUploads.refetch
      : persistedUploads.fetchNextPage;
  const loadMoreLibraryVideos =
    history.data == null || (history.error != null && !history.isFetchNextPageError)
      ? history.refetch
      : history.fetchNextPage;
  const loadMoreLibraryImages =
    imageHistory.data == null || (imageHistory.error != null && !imageHistory.isFetchNextPageError)
      ? imageHistory.refetch
      : imageHistory.fetchNextPage;

  const libraryPagination = useMemo<AssetLibraryPagination>(
    () => ({
      uploads: {
        hasMore: persistedUploads.hasNextPage === true,
        loading: persistedUploads.isPending || persistedUploads.isFetchingNextPage,
        ...(persistedUploads.error instanceof Error
          ? { error: persistedUploads.error.message }
          : {}),
        onLoadMore: loadMoreUploads,
      },
      image: {
        hasMore: imageHistory.hasNextPage === true,
        loading: imageHistory.isPending || imageHistory.isFetchingNextPage,
        ...(imageHistory.error instanceof Error ? { error: imageHistory.error.message } : {}),
        onLoadMore: loadMoreLibraryImages,
      },
      video: {
        hasMore: history.hasNextPage === true,
        loading: history.isPending || history.isFetchingNextPage,
        ...(history.error instanceof Error ? { error: history.error.message } : {}),
        onLoadMore: loadMoreLibraryVideos,
      },
    }),
    [
      history.error,
      history.hasNextPage,
      history.isFetchingNextPage,
      history.isPending,
      imageHistory.error,
      imageHistory.hasNextPage,
      imageHistory.isFetchingNextPage,
      imageHistory.isPending,
      loadMoreLibraryImages,
      loadMoreLibraryVideos,
      loadMoreUploads,
      persistedUploads.error,
      persistedUploads.hasNextPage,
      persistedUploads.isFetchingNextPage,
      persistedUploads.isPending,
    ],
  );

  const input = useMemo<StudioGenerationInput>(() => {
    const format = settingValues.format ?? "timeline";
    const hook = settingValues.hook ?? "trace";
    const selections = Object.values(references).flatMap((selection) =>
      selection?.ref ? [{ kind: selection.kind, ref: selection.ref }] : [],
    );
    const images = selections.filter(({ kind }) => kind !== "video").map(({ ref }) => ref);
    const videos = selections.filter(({ kind }) => kind === "video").map(({ ref }) => ref);
    const formatLabel = FORMATS.find((candidate) => candidate.value === format)?.title ?? format;
    const hookLabel = HOOKS.find((candidate) => candidate.value === hook)?.title ?? hook;
    const instruction = [
      `Build a ${formatLabel} ${mode} historical analysis with a ${hookLabel} structure. Extract dates, entities, relationships and source evidence from the supplied material.`,
      prompt.trim(),
    ]
      .filter(Boolean)
      .join("\n\n");

    return {
      model: "seedance_2_0",
      prompt: { instruction },
      ...(images.length > 0 || videos.length > 0
        ? {
            media: {
              ...(images.length > 0 ? { image: images } : {}),
              ...(videos.length > 0 ? { video: videos } : {}),
            },
          }
        : {}),
      settings: {
        duration: 8,
        aspectRatio: "16:9",
        resolution: "720p",
        mode: "std",
        batchSize: 1,
        generateAudio: true,
        bitrateMode: "standard",
      },
    };
  }, [mode, prompt, references, settingValues.format, settingValues.hook]);

  const hasReference = Object.values(references).some((selection) => selection?.ref != null);
  const canGenerate = prompt.trim().length > 0 || hasReference;
  const runFailure = useMemo(() => {
    for (const generation of run.generations) {
      const media = selectGenerationMedia(generation);
      if (media.kind !== "empty" || !media.terminal) continue;
      return (
        getGenerationFailureLabel(generation) ??
        (media.reason === "preview_unavailable"
          ? "The generation completed without previewable media."
          : getGenerationStatusLabel(generation))
      );
    }
    return undefined;
  }, [run.generations]);
  const cost = useQuery({
    ...costQueryOptions(jobClient, input, { enabled: canGenerate, scopeKey }),
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    const fresh =
      history.data == null
        ? []
        : run.generations.filter((generation) => !prependedIds.current.has(generation.id));
    if (fresh.length > 0) {
      for (const generation of fresh) prependedIds.current.add(generation.id);
      prependGenerations(queryClient, HISTORY_QUERY, fresh, { scopeKey });
    }

    const projectId = runProjectId.current;
    if (!projectId) return;
    const unlinked = run.generations.filter((generation) => !linkingIds.current.has(generation.id));
    if (unlinked.length === 0) return;
    const ids = unlinked.map((generation) => generation.id);
    for (const id of ids) linkingIds.current.add(id);
    setLinkOverrides((current) => ({
      ...current,
      ...Object.fromEntries(ids.map((id) => [id, projectId])),
    }));
    void linkProjectWithOneRetry(() =>
      linkStudioGenerationsFn({ data: { projectId, generationIds: ids } }),
    )
      .then(() => queryClient.invalidateQueries({ queryKey: projectsQueryKey }))
      .catch((error: unknown) => {
        for (const id of ids) linkingIds.current.delete(id);
        setLinkOverrides((current) => {
          const next = { ...current };
          for (const id of ids) delete next[id];
          return next;
        });
        setSubmitError(error instanceof Error ? error.message : "Could not save the project link.");
      });
  }, [history.data, projectsQueryKey, queryClient, run.generations, scopeKey]);

  useEffect(() => {
    if (!navigateToAllOnSubmitRef.current || run.generations.length === 0) return;
    navigateToAllOnSubmitRef.current = false;
    setView({ kind: "all" });
  }, [run.generations.length]);

  const handleUpload = async (file: File): Promise<AssetSelection> => {
    const uploaded = await uploadAsset(file);
    const item = { ...uploaded, kind: "upload" as const, personal: true };
    setLocalUploads((current) => [
      item,
      ...current.filter((candidate) => candidate.ref?.id !== uploaded.ref?.id),
    ]);
    return item;
  };

  const handleCreateProject = async (name: string) => {
    const project = await createStudioProjectFn({ data: { name } });
    await queryClient.invalidateQueries({ queryKey: projectsQueryKey });
    setView({ kind: "project", projectId: project.id });
  };

  const handleRenameProject = async (projectId: string, name: string) => {
    await renameStudioProjectFn({ data: { projectId, name } });
    await queryClient.invalidateQueries({ queryKey: projectsQueryKey });
  };

  const handleDeleteProject = async (projectId: string) => {
    await deleteStudioProjectFn({ data: { projectId } });
    await queryClient.invalidateQueries({ queryKey: projectsQueryKey });
    if (view.kind === "project" && view.projectId === projectId) {
      setView({ kind: "all" });
    }
  };

  const handleUseTemplate = (template: TemplateItem) => {
    setPrompt(`${template.title} — ${template.subtitle}`);
    setSettingValues((current) => ({ ...current, format: template.category }));
  };

  const allowPersonalNavigation = useCallback(() => {
    const signInUrl = getSignInUrl(
      scopeKey,
      `${window.location.pathname}${window.location.search}${window.location.hash}`,
    );
    if (signInUrl != null) {
      setPendingSignInUrl(signInUrl);
      return false;
    }
    return true;
  }, [scopeKey]);

  const handleViewChange = useCallback(
    (nextView: StudioView) => {
      if (nextView.kind !== "home" && !allowPersonalNavigation()) return;
      setView(nextView);
    },
    [allowPersonalNavigation],
  );

  const runArchiveQuery = useCallback(
    async (rawQuery: string) => {
      const trimmed = rawQuery.trim();
      if (!trimmed || timelineLoading) return;
      setTimelineLoading(true);
      setTimelineError(null);
      try {
        const isLongNarrative = trimmed.length > 220 && trimmed.includes(".");
        const result = isLongNarrative
          ? await extractChronoMindTextFn({ data: { text: trimmed } })
          : await queryChronoMindFn({ data: { query: trimmed } });
        setActiveTimeline(result);
        void saveTimelineFn({
          data: {
            mode: isLongNarrative ? "extract" : "archive",
            title: result.topic?.trim() || trimmed.slice(0, 60),
            projectId: view.kind === "project" ? view.projectId : null,
            payload: result,
          },
        }).then(() => queryClient.invalidateQueries({ queryKey: savedTimelinesQueryKey }));
      } catch (err) {
        setTimelineError(err instanceof Error ? err.message : "Could not generate timeline.");
      } finally {
        setTimelineLoading(false);
      }
    },
    [queryClient, savedTimelinesQueryKey, timelineLoading, view],
  );

  const handleUploadDataset = useCallback(
    async (file: File, mapping?: ColumnMapping) => {
      if (timelineLoading) return;
      setTimelineLoading(true);
      setTimelineError(null);
      try {
        const result = await uploadDatasetFile(file, { mapping });
        setActiveTimeline(result);
        void saveTimelineFn({
          data: {
            mode: "dataset",
            title: result.topic?.trim() || file.name,
            projectId: view.kind === "project" ? view.projectId : null,
            payload: result,
          },
        }).then(() => queryClient.invalidateQueries({ queryKey: savedTimelinesQueryKey }));
      } catch (err) {
        setTimelineError(err instanceof Error ? err.message : "Could not process dataset.");
      } finally {
        setTimelineLoading(false);
      }
    },
    [queryClient, savedTimelinesQueryKey, timelineLoading, view],
  );

  const handleFilterDataset = useCallback(
    async (params: TimelineFilterParams) => {
      setTimelineLoading(true);
      setTimelineError(null);
      try {
        const result = await filterDatasetTimelineFn({ data: params });
        setActiveTimeline(result);
      } catch (err) {
        setTimelineError(err instanceof Error ? err.message : "Could not filter dataset.");
      } finally {
        setTimelineLoading(false);
      }
    },
    [],
  );

  const handleReconstructEvent = useCallback(
    (event: ChronoEvent) => {
      if (!allowPersonalNavigation() || run.status === "submitting") return;
      const scenePrompt = `Historical scene reconstruction (${event.date_normalized}): ${event.title}. ${event.description}`;
      setPrompt(scenePrompt);
      setSubmitError(null);
      runProjectId.current = view.kind === "project" ? view.projectId : undefined;
      navigateToAllOnSubmitRef.current = runProjectId.current == null;
      void run
        .start({
          ...input,
          prompt: { instruction: scenePrompt },
        })
        .then((created) => {
          if (created.length === 0) navigateToAllOnSubmitRef.current = false;
        });
    },
    [allowPersonalNavigation, input, run, view],
  );

  const handleGenerate = () => {
    if (!canGenerate) return;
    if (view.kind === "home" && mode === "archive") {
      void runArchiveQuery(prompt);
      return;
    }
    if (run.status === "submitting") return;
    if (!allowPersonalNavigation()) return;
    setSubmitError(null);
    runProjectId.current = view.kind === "project" ? view.projectId : undefined;
    // The host approval iframe owns confirmation. Do not navigate away from
    // Home until the approved submit has actually created a generation.
    navigateToAllOnSubmitRef.current = runProjectId.current == null;
    void run.start(input).then((generations) => {
      if (generations.length === 0) navigateToAllOnSubmitRef.current = false;
    });
  };

  const promptUploads = PROMPT_UPLOADS.map((upload) => ({
    ...upload,
    selection: references[upload.id],
  }));
  const dock: StudioDockProps = {
    modes: PROMPT_MODES,
    mode,
    onModeChange: setMode,
    settings: PROMPT_SETTINGS,
    settingValues,
    onSettingChange: (id, value) => setSettingValues((current) => ({ ...current, [id]: value })),
    uploads: promptUploads,
    assetLibrary: {
      items: libraryItems,
      onUpload: handleUpload,
      pagination: libraryPagination,
    },
    onAddMedia: (selection) => {
      const target = PROMPT_UPLOADS.find((upload) => references[upload.id] == null)?.id;
      if (target == null) {
        setSubmitError("Remove a Product or Avatar reference before adding another.");
        return;
      }
      setSubmitError(null);
      setReferences((current) => ({ ...current, [target]: selection }));
    },
    onUploadSelect: (id, selection) => {
      setSubmitError(null);
      setReferences((current) => ({ ...current, [id]: selection }));
    },
    onUploadRemove: (id) => {
      setSubmitError(null);
      setReferences((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
    },
    onSelectTemplate: handleUseTemplate,
    prompt,
    onPromptChange: setPrompt,
    cost: cost.data?.credits ?? "—",
    onGenerate: handleGenerate,
    submitting:
      (view.kind === "home" && mode === "archive" && timelineLoading) ||
      run.status === "submitting",
    generateDisabled:
      !canGenerate || (view.kind === "home" && mode === "archive" && timelineLoading),
    error: submitError ?? run.error?.message ?? runFailure ?? run.warning ?? undefined,
  };

  return (
    <div className="flex h-dvh overflow-hidden bg-q-background-primary">
      <SignInModal
        open={pendingSignInUrl != null}
        signInUrl={pendingSignInUrl}
        onOpenChange={(open) => {
          if (!open) setPendingSignInUrl(null);
        }}
      />
      <div className="hidden h-full shrink-0 lg:block">
        <StudioSidebar
          view={view}
          onViewChange={handleViewChange}
          projects={projects}
          onCreateProject={handleCreateProject}
          onRenameProject={handleRenameProject}
          onDeleteProject={handleDeleteProject}
        />
      </div>
      <main className="relative flex min-w-0 flex-1 flex-col">
        <div className="absolute left-3 top-3 z-20 lg:hidden">
          <Modal.Root open={mobileSidebarOpen} onOpenChange={setMobileSidebarOpen}>
            <Modal.Trigger
              render={
                <Button
                  variant="tertiary"
                  size="sm"
                  iconOnly
                  aria-label="Open navigation"
                  start={<Icon as={IconSidebarVisibleLeftWideOutlined} size="md" />}
                />
              }
            />
            <Modal.Content
              size="xs"
              className="!left-0 !top-0 !h-dvh !max-h-none !w-[min(20rem,calc(100vw-1rem))] !rounded-l-none !rounded-r-[var(--hf-radius-600)] !p-0 ![transform:translateX(0)] data-[ending-style]:![transform:translateX(-100%)] data-[starting-style]:![transform:translateX(-100%)]"
            >
              <Modal.Title className="sr-only">Studio navigation</Modal.Title>
              <StudioSidebar
                view={view}
                onViewChange={handleViewChange}
                projects={projects}
                onCreateProject={handleCreateProject}
                onRenameProject={handleRenameProject}
                onDeleteProject={handleDeleteProject}
                onClose={() => setMobileSidebarOpen(false)}
              />
            </Modal.Content>
          </Modal.Root>
        </div>
        {view.kind === "home" ? (
          <BeforeState
            generations={galleryItems}
            dock={dock}
            timeline={activeTimeline}
            savedTimelines={savedTimelinesQuery.data ?? []}
            timelineLoading={timelineLoading}
            timelineError={timelineError}
            onRunQuery={(q) => {
              setPrompt(q);
              void runArchiveQuery(q);
            }}
            onUploadDataset={(file, mapping) => void handleUploadDataset(file, mapping)}
            onFilterDataset={(params) => void handleFilterDataset(params)}
            onSelectSavedTimeline={(record) => {
              setActiveTimeline(record.payload);
              setTimelineError(null);
            }}
            onReconstructEvent={handleReconstructEvent}
            onOpenAllGenerations={() => handleViewChange({ kind: "all" })}
            onOpenProjects={allowPersonalNavigation}
            projectError={
              projectData.error instanceof Error ? projectData.error.message : undefined
            }
          />
        ) : (
          <GenerationsState
            items={visibleItems}
            previewItems={galleryItems}
            title={selectedProject?.name ?? "All Generations"}
            loading={history.isPending && visibleItems.length === 0}
            error={history.error instanceof Error ? history.error.message : undefined}
            hasMore={history.error == null && history.hasNextPage === true}
            loadingMore={history.isFetchingNextPage}
            onLoadMore={loadMoreLibraryVideos}
            manualLoadMore={view.kind === "project"}
            dock={dock}
          />
        )}
      </main>
    </div>
  );
}
