import {
  FileText,
  FlaskConical,
  FolderOpen,
  LayoutDashboard,
  ListChecks,
  Settings,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { NavLink, Outlet, useMatch } from "react-router";

import { useProject } from "../api/queries";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  end?: boolean;
}

export const projectSections: { path: string; label: string; icon: NavItem["icon"] }[] = [
  { path: "", label: "Overview", icon: LayoutDashboard },
  { path: "papers", label: "Papers", icon: FileText },
  { path: "specifications", label: "Specifications", icon: ListChecks },
];

function NavEntry({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <NavLink
      to={item.to}
      end={item.end ?? false}
      className={({ isActive }) =>
        `flex items-center gap-2 rounded-md px-2 py-1.5 text-sm ${
          isActive
            ? "bg-zinc-200/70 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50"
            : "text-zinc-600 hover:bg-zinc-200/40 dark:text-zinc-400 dark:hover:bg-zinc-800/60"
        }`
      }
    >
      <Icon aria-hidden className="size-4" />
      {item.label}
    </NavLink>
  );
}

function ProjectNav({ projectId }: { projectId: string }) {
  const project = useProject(projectId);
  const base = `/projects/${encodeURIComponent(projectId)}`;
  return (
    <div className="mt-6">
      <p
        className="truncate px-2 text-xs font-semibold uppercase tracking-wide text-zinc-500"
        title={project.data?.name}
      >
        {project.data?.name ?? "Project"}
      </p>
      <nav aria-label="Project" className="mt-2 space-y-0.5">
        {projectSections.map((section) => (
          <NavEntry
            key={section.path}
            item={{
              to: section.path ? `${base}/${section.path}` : base,
              label: section.label,
              icon: section.icon,
              end: section.path === "",
            }}
          />
        ))}
      </nav>
    </div>
  );
}

export function Layout({ children }: { children?: ReactNode }) {
  const match = useMatch("/projects/:projectId/*");
  const projectId = match?.params.projectId;
  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 shrink-0 flex-col border-r border-zinc-200 bg-zinc-100/60 p-3 dark:border-zinc-800 dark:bg-zinc-900/40">
        <div className="mb-6 flex items-center gap-2 px-2 pt-1">
          <FlaskConical aria-hidden className="size-5" />
          <span className="font-semibold tracking-tight">QuantCompile</span>
        </div>
        <nav aria-label="Main" className="space-y-0.5">
          <NavEntry item={{ to: "/", label: "Projects", icon: FolderOpen, end: true }} />
          <NavEntry item={{ to: "/settings", label: "Settings", icon: Settings }} />
        </nav>
        {projectId ? <ProjectNav projectId={projectId} /> : null}
        <p className="mt-auto px-2 pt-6 text-xs text-zinc-500">
          Research software. Not investment advice.
        </p>
      </aside>
      <main className="min-w-0 flex-1 px-8 py-6">{children ?? <Outlet />}</main>
    </div>
  );
}
