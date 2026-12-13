import { Archive, BookOpen, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { useCreateProject, useCreateSampleProject, useProjects } from "../api/queries";
import { Dialog } from "../components/Dialog";
import { ProjectForm } from "../components/ProjectForm";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, PageHeader } from "../components/ui";
import { formatDateTime } from "../lib/format";

export function ProjectsPage() {
  const [showArchived, setShowArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const projects = useProjects(showArchived);
  const create = useCreateProject();
  const sample = useCreateSampleProject();
  const navigate = useNavigate();
  const openProject = (id: string) => void navigate(`/projects/${encodeURIComponent(id)}`);

  const sampleButton = (
    <Button
      disabled={sample.isPending}
      onClick={() => sample.mutate(undefined, { onSuccess: (project) => openProject(project.id) })}
    >
      <BookOpen aria-hidden className="size-4" />
      {sample.isPending ? "Creating example…" : "Open the example project"}
    </Button>
  );

  const newProject = (
    <Button variant="primary" onClick={() => setCreating(true)}>
      <Plus aria-hidden className="size-4" />
      New project
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Projects"
        description="Each project holds papers, extracted evidence and strategy specifications."
        actions={
          <>
            {sampleButton}
            {newProject}
          </>
        }
      />
      {sample.isError ? <ErrorState error={sample.error} /> : null}
      <label className="mb-4 flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-400">
        <input
          type="checkbox"
          checked={showArchived}
          onChange={(event) => setShowArchived(event.target.checked)}
        />
        Show archived projects
      </label>
      {projects.isPending ? (
        <LoadingState label="Loading projects…" />
      ) : projects.isError ? (
        <ErrorState error={projects.error} onRetry={() => void projects.refetch()} />
      ) : projects.data.items.length === 0 ? (
        <EmptyState
          title={showArchived ? "No projects" : "No projects yet"}
          action={
            <div className="flex flex-wrap justify-center gap-2">
              {newProject}
              {sampleButton}
            </div>
          }
        >
          Create a project and import a research paper as a text-based PDF, or open the example: a
          synthetic paper with a draft specification and 731 daily bars, no AI provider needed.
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
          {projects.data.items.map((project) => (
            <li key={project.id}>
              <Link
                to={`/projects/${encodeURIComponent(project.id)}`}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 hover:bg-zinc-50 dark:hover:bg-zinc-800/60"
              >
                <div className="min-w-0 flex-1 basis-40">
                  <p className="truncate font-medium">
                    {project.name}
                    {project.archived ? (
                      <span className="ml-2 inline-flex items-center gap-1 rounded bg-zinc-200 px-1.5 py-0.5 text-xs font-normal text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                        <Archive aria-hidden className="size-3" />
                        Archived
                      </span>
                    ) : null}
                  </p>
                  {project.description ? (
                    <p className="truncate text-sm text-zinc-600 dark:text-zinc-400">
                      {project.description}
                    </p>
                  ) : null}
                </div>
                <time
                  dateTime={project.updated_at}
                  className="shrink-0 text-xs text-zinc-500"
                  title="Last updated"
                >
                  {formatDateTime(project.updated_at)}
                </time>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        title="New project"
        open={creating}
        onClose={() => {
          setCreating(false);
          create.reset();
        }}
      >
        <ProjectForm
          submitLabel="Create project"
          pending={create.isPending}
          error={create.error}
          onCancel={() => setCreating(false)}
          onSubmit={(input) =>
            create.mutate(input, {
              onSuccess: (project) => {
                setCreating(false);
                openProject(project.id);
              },
            })
          }
        />
      </Dialog>
    </>
  );
}
