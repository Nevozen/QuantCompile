import { Archive, ArchiveRestore, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { ApiError } from "../api/client";
import { useDeleteProject, useProject, useUpdateProject } from "../api/queries";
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

export function ProjectPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const update = useUpdateProject(projectId);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);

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
