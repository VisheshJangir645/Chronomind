import { useCallback, useMemo, useState } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  useFnfMediaClient,
  useFnfScopeKey,
} from "@higgsfield/fnf-react";
import { Box as Icon3dBoxTopOutlined } from "lucide-react";
import { PaintBucket as IconBucketOutlined } from "lucide-react";
import {
  Globe as IconWorldOutlined,
  PanelLeftOpen as IconSidebarVisibleLeftWideOutlined,
} from "lucide-react";
import { Icon } from "@higgsfield/quanta/icon";
import { Button } from "@higgsfield/quanta/button";
import { Modal } from "@higgsfield/quanta/modal";
import type {
  AssetLibraryItem,
  AssetLibraryPagination,
  AssetSelection,
} from "@/components/asset-library";
import {
  ChronoMindComposerView,
  type StudioDockProps,
} from "@/components/chronomind-composer-view";
import { SignInModal } from "@/components/sign-in-modal";
import type {
  PromptModeOption,
  PromptSettingOption,
  PromptUploadOption,
} from "@/components/studio-prompt-box";
import {
  StudioSidebar,
  type StudioProject,
  type StudioView,
} from "@/components/studio-sidebar";
import type { TemplateItem } from "@/components/template-picker";
import {
  extractChronoMindTextFn,
  filterDatasetTimelineFn,
  listSavedTimelinesFn,
  queryChronoMindFn,
  saveTimelineFn,
} from "@/lib/chronomind.functions";
import { uploadDatasetFile } from "@/lib/chronomind.browser";
import type {
  ColumnMapping,
  TimelineFilterParams,
  TimelineResponse,
} from "@/lib/chronomind.types";
import { GUEST_SCOPE_KEY, uploadAsset } from "@/lib/fnf.browser";
import { mediaRefToAssetItem } from "@/lib/higgsfield-generation-results";
import { flattenMediaPages, getNextCursor } from "@/lib/studio-history";
import {
  createStudioProjectFn,
  deleteStudioProjectFn,
  listStudioProjectsFn,
  renameStudioProjectFn,
} from "@/lib/studio-projects.functions";

const FORMATS = [
  { value: "timeline", title: "Timeline", subtitle: "Chronological extraction" },
  { value: "entities", title: "Entities", subtitle: "People, places and events" },
  { value: "relationships", title: "Relationships", subtitle: "Connected event clusters" },
  { value: "evidence", title: "Evidence", subtitle: "Source-aware chronology" },
];

const HOOKS = [
  { value: "trace", title: "Trace" },
  { value: "compare", title: "Compare" },
  { value: "causal", title: "Causal chain" },
  { value: "verify", title: "Verify" },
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

function useRequiredFnfScopeKey(): string {
  const scopeKey = useFnfScopeKey();
  if (scopeKey == null) throw new Error("Studio requires a user/workspace cache scope.");
  return scopeKey;
}

export function StudioTemplate() {
  const mediaClient = useFnfMediaClient();
  const scopeKey = useRequiredFnfScopeKey();
  const isGuest = scopeKey === GUEST_SCOPE_KEY;
  const queryClient = useQueryClient();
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
  const [timelineProgress, setTimelineProgress] = useState<number | null>(null);
  const [timelineStatusLabel, setTimelineStatusLabel] = useState<string | null>(null);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const [references, setReferences] = useState<Record<string, AssetSelection | undefined>>({});
  const [localUploads, setLocalUploads] = useState<AssetLibraryItem[]>([]);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pendingSignInUrl, setPendingSignInUrl] = useState<string | null>(null);

  const projectsQueryKey = useMemo(
    () => ["studio", "scope", scopeKey, "projects"] as const,
    [scopeKey],
  );
  const savedTimelinesQueryKey = useMemo(
    () => ["chronomind", "scope", scopeKey, "timelines"] as const,
    [scopeKey],
  );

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
  });

  const savedTimelinesQuery = useQuery({
    queryKey: savedTimelinesQueryKey,
    queryFn: () => listSavedTimelinesFn(),
    refetchOnWindowFocus: false,
  });

  const projects = useMemo<StudioProject[]>(
    () =>
      (projectData.data?.projects ?? []).map((project) => ({
        id: project.id,
        name: project.name,
        generationCount: project.generationCount,
        updatedAt: project.updatedAt,
      })),
    [projectData.data?.projects],
  );

  const libraryItems = useMemo(() => {
    const localIds = new Set(localUploads.map((item) => item.ref?.id));
    return [
      ...localUploads,
      ...(persistedUploads.data ?? [])
        .filter((ref) => !localIds.has(ref.id))
        .map(mediaRefToAssetItem)
        .filter((item): item is AssetLibraryItem => item != null),
    ];
  }, [localUploads, persistedUploads.data]);

  const loadMoreUploads =
    persistedUploads.data == null ||
    (persistedUploads.error != null && !persistedUploads.isFetchNextPageError)
      ? persistedUploads.refetch
      : persistedUploads.fetchNextPage;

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
      image: { hasMore: false, loading: false, onLoadMore: () => Promise.resolve() },
      video: { hasMore: false, loading: false, onLoadMore: () => Promise.resolve() },
    }),
    [
      loadMoreUploads,
      persistedUploads.error,
      persistedUploads.hasNextPage,
      persistedUploads.isFetchingNextPage,
      persistedUploads.isPending,
    ],
  );

  const hasReference = Object.values(references).some((selection) => selection?.ref != null);
  const canGenerate = prompt.trim().length > 0 || hasReference;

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
      setView({ kind: "home" });
    }
  };

  const handleUseTemplate = (template: TemplateItem) => {
    setPrompt(`${template.title} — ${template.subtitle}`);
    setSettingValues((current) => ({ ...current, format: template.category }));
  };

  const handleViewChange = useCallback((nextView: StudioView) => {
    setView(nextView);
  }, []);

  const runArchiveQuery = useCallback(
    async (rawQuery: string) => {
      const trimmed = rawQuery.trim();
      if (!trimmed || timelineLoading) return;
      const isLongNarrative = trimmed.length > 220 && trimmed.includes(".");
      setTimelineLoading(true);
      setTimelineProgress(null);
      setTimelineStatusLabel(
        isLongNarrative
          ? "Extracting chronology & entities from narrative..."
          : "Fetching historical records & building chronology...",
      );
      setTimelineError(null);
      try {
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
        setTimelineProgress(null);
        setTimelineStatusLabel(null);
      }
    },
    [queryClient, savedTimelinesQueryKey, timelineLoading, view],
  );

  const handleUploadDataset = useCallback(
    async (file: File, mapping?: ColumnMapping) => {
      if (timelineLoading) return;
      setTimelineLoading(true);
      setTimelineProgress(4);
      setTimelineStatusLabel(`Uploading & inferring schema for ${file.name}...`);
      setTimelineError(null);
      try {
        const result = await uploadDatasetFile(file, {
          mapping,
          onProgress: (pct, message) => {
            setTimelineProgress(pct);
            if (message) {
              setTimelineStatusLabel(message);
            }
          },
        });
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
        setTimelineProgress(null);
        setTimelineStatusLabel(null);
      }
    },
    [queryClient, savedTimelinesQueryKey, timelineLoading, view],
  );

  const handleFilterDataset = useCallback(async (params: TimelineFilterParams) => {
    setTimelineLoading(true);
    setTimelineProgress(null);
    setTimelineStatusLabel("Filtering dataset records & updating facets...");
    setTimelineError(null);
    try {
      const result = await filterDatasetTimelineFn({ data: params });
      setActiveTimeline(result);
    } catch (err) {
      setTimelineError(err instanceof Error ? err.message : "Could not filter dataset.");
    } finally {
      setTimelineLoading(false);
      setTimelineProgress(null);
      setTimelineStatusLabel(null);
    }
  }, []);

  const handleGenerate = () => {
    if (mode === "dataset") {
      if (activeTimeline?.dataset_id) {
        void handleFilterDataset({
          datasetId: activeTimeline.dataset_id,
          q: prompt.trim() || undefined,
          page: 1,
          pageSize: activeTimeline.page_size ?? 25,
        });
      } else {
        setTimelineError(
          "Upload a CSV, TSV, JSON, or JSONL dataset file using + or Source file first.",
        );
      }
      return;
    }
    if (!canGenerate) return;
    if (mode === "archive") {
      void runArchiveQuery(prompt);
    }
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
        setSubmitError("Remove an existing source or context reference before adding another.");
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
    cost: "—",
    onGenerate: handleGenerate,
    onDatasetFile: (file) => {
      setMode("dataset");
      void handleUploadDataset(file);
    },
    submitting: timelineLoading,
    generateDisabled:
      timelineLoading ||
      (mode === "dataset" ? activeTimeline?.dataset_id == null && prompt.trim() === "" : !canGenerate),
    error: submitError ?? undefined,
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
        <ChronoMindComposerView
          dock={dock}
          timeline={activeTimeline}
          savedTimelines={
            view.kind === "project"
              ? (savedTimelinesQuery.data ?? []).filter((t) => t.projectId === view.projectId)
              : (savedTimelinesQuery.data ?? [])
          }
          timelineLoading={timelineLoading}
          timelineProgress={timelineProgress}
          timelineStatusLabel={timelineStatusLabel}
          timelineError={timelineError}
          activeFormat={settingValues.format ?? "timeline"}
          activeHook={settingValues.hook ?? "trace"}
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
          projectError={
            projectData.error instanceof Error ? projectData.error.message : undefined
          }
        />
      </main>
    </div>
  );
}
