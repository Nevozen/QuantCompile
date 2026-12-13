import { Archive, ArchiveRestore, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { ApiError } from "../api/client";
import { useDatasets } from "../api/datasets";
import { usePapers } from "../api/papers";
import { useDeleteProject, useProject, useUpdateProject } from "../api/queries";
import { useSpecifications } from "../api/research";
import { useRuns } from "../api/runs";
import { Dialog } from "../components/Dialog";
import { ProjectForm } from "../components/ProjectForm";
import { ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, TextInput } from "../components/ui";
import { formatDateTime } from "../lib/format";

function DeleteProjectDialog({
  projectId,
  name,
  open,
  onClose,
}: {
  projectId: string;
  name: string;
  open: boolean;
  onClose: () => void;
}) {
  const [confirmation, setConfirmation] = useState("");
  const remove = useDeleteProject(projectId);
  const navigate = useNavigate();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    remove.mutate(confirmation, { onSuccess: () => void navigate("/") });
  };

  return (
    <Dialog title="Delete project" open={open} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          This permanently deletes the project and all of its records. It cannot be undone. Archive
          the project instead if you may need it later.
        </p>
        <Field label={`Type "${name}" to confirm`}>
          {(id) => (
            <TextInput
              id={id}
              value={confirmation}
              autoComplete="off"
              onChange={(event) => setConfirmation(event.target.value)}
            />
          )}
        </Field>
        {remove.error ? (
          <p role="alert" className="text-sm text-red-700 dark:text-red-400">
            {remove.error instanceof ApiError ? remove.error.message : "Deletion failed."}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button
            type="submit"
            variant="danger"
            disabled={confirmation !== name || remove.isPending}
          >
            Delete project
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ContentCard({
  title,
  to,
  count,
  empty,
  failed,
}: {
  title: string;
  to: string;
  count: number | undefined;
  empty: string;
  failed: boolean;
}) {
  return (
    <Link
      to={to}
      className="rounded-lg border border-zinc-200 bg-white p-4 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:bg-zinc-800/60"
    >
      <p className="text-sm font-semibold">{title}</p>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
        {failed
          ? "Could not be loaded."
          : count === undefined
            ? "Loading…"
            : count === 0
              ? empty
              : `${count} in this project`}
      </p>
    </Link>
  );
}

export function ProjectPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const update = useUpdateProject(projectId);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const papers = usePapers(projectId);
  const specifications = useSpecifications(projectId);
  const datasets = useDatasets(projectId);
  const runs = useRuns(projectId);

  if (project.isPending) return <LoadingState label="Loading project…" />;
  if (project.isError) {
    return <ErrorState error={project.error} onRetry={() => void project.refetch()} />;
  }
  const data = project.data;

  return (
    <>
      <PageHeader
        title={data.name}
        description={data.description || "No description."}
        actions={
          <>
            <Button onClick={() => setEditing(true)}>
              <Pencil aria-hidden className="size-4" />
              Edit
            </Button>
            <Button
              disabled={update.isPending}
              onClick={() => update.mutate({ archived: !data.archived })}
            >
              {data.archived ? (
                <ArchiveRestore aria-hidden className="size-4" />
              ) : (
                <Archive aria-hidden className="size-4" />
              )}
              {data.archived ? "Restore" : "Archive"}
            </Button>
            <Button variant="danger" onClick={() => setDeleting(true)}>
              <Trash2 aria-hidden className="size-4" />
              Delete
            </Button>
          </>
        }
      />
      {data.archived ? (
        <p className="mb-4 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          This project is archived. It is hidden from the project list until you restore it.
        </p>
      ) : null}
      <div className="mb-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <ContentCard
          title="Papers"
          to={`/projects/${encodeURIComponent(projectId)}/papers`}
          count={papers.data?.items.length}
          failed={papers.isError}
          empty="Import a text-based PDF to start."
        />
        <ContentCard
          title="Specifications"
          to={`/projects/${encodeURIComponent(projectId)}/specifications`}
          count={specifications.data?.items.length}
          failed={specifications.isError}
          empty="Draft a specification from an imported paper."
        />
        <ContentCard
          title="Datasets"
          to={`/projects/${encodeURIComponent(projectId)}/datasets`}
          count={datasets.data?.items.length}
          failed={datasets.isError}
          empty="Import OHLCV bars from a local CSV or Parquet file."
        />
      </div>
      {runs.data && (
        <div className="mb-4">
          <Section title="Recent backtests">
            {runs.data.items.length ? (
              runs.data.items.slice(0, 3).map(({ job, plan }) => (
                <Link
                  key={job.id}
                  className="block py-1 text-sm underline"
                  to={`/projects/${encodeURIComponent(projectId)}/backtests?run=${job.id}`}
                >
                  {plan.dataset.symbol} / v{plan.strategy_version} / {job.milestone ?? job.state} /{" "}
                  {job.state} / {formatDateTime(job.created_at)}
                </Link>
              ))
            ) : (
              <p className="text-sm">
                Review the assumptions in a specification, approve a code version and select a
                dataset to run your first backtest.
              </p>
            )}
          </Section>
        </div>
      )}
      <Section title="Details">
        <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-zinc-500">Created</dt>
          <dd>{formatDateTime(data.created_at)}</dd>
          <dt className="text-zinc-500">Last updated</dt>
          <dd>{formatDateTime(data.updated_at)}</dd>
          <dt className="text-zinc-500">Project ID</dt>
          <dd className="font-mono text-xs">{data.id}</dd>
        </dl>
      </Section>
      <Dialog
        title="Edit project"
        open={editing}
        onClose={() => {
          setEditing(false);
          update.reset();
        }}
      >
        <ProjectForm
          initial={{ name: data.name, description: data.description }}
          submitLabel="Save"
          pending={update.isPending}
          error={update.error}
          onCancel={() => setEditing(false)}
          onSubmit={(input) => update.mutate(input, { onSuccess: () => setEditing(false) })}
        />
      </Dialog>
      <DeleteProjectDialog
        projectId={projectId}
        name={data.name}
        open={deleting}
        onClose={() => setDeleting(false)}
      />
    </>
  );
}
