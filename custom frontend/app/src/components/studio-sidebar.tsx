import type { CSSProperties } from "react";
import { Plus as IconPlusMediumOutlined } from "lucide-react";
import {
  PanelLeftClose as IconSidebarHiddenLeftWideOutlined,
  PanelLeftOpen as IconSidebarVisibleLeftWideOutlined,
} from "lucide-react";
import { House as IconHomeFilled } from "@phosphor-icons/react";
import { Icon } from "@higgsfield/quanta/icon";
import { Sidebar } from "@higgsfield/quanta/sidebar";
import { Typography } from "@higgsfield/quanta/typography";
import { IconTile } from "@/components/icon-tile";
import type { MyProjectsProject } from "@/components/my-projects";
import { ProjectActions } from "@/components/project-actions";
import { ProjectCreateModal } from "@/components/project-create-modal";
import { appFaviconUrl, appMeta } from "@/lib/app-meta";
import { cn } from "@/lib/utils";

export type StudioView = { kind: "home" } | { kind: "all" } | { kind: "project"; projectId: string };
export type StudioProject = MyProjectsProject;

export function StudioSidebar({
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
  const title = appMeta.og_title?.trim() || "ChronoMind";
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
              projects.map((project) => (
                <Sidebar.Item
                  key={project.id}
                  variant="project"
                  selected={view.kind === "project" && view.projectId === project.id}
                  onClick={() => handleNavigation({ kind: "project", projectId: project.id })}
                  start={
                    <Sidebar.ProjectThumbnail
                      src={project.cover}
                      alt={project.cover ? `Cover for ${project.name}` : ""}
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
              ))
            )}
          </Sidebar.SectionItems>
        </Sidebar.Section>
      </Sidebar.Body>
    </Sidebar.Root>
  );
}
