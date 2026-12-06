import { Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { ApiError } from "../api/client";
import { usePapers } from "../api/papers";
import { useCreateSpecification, useSpecifications } from "../api/research";
import { Dialog } from "../components/Dialog";
import { RevisionStatus } from "../components/IssueList";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, TextInput } from "../components/ui";
import { formatDateTime } from "../lib/format";

function NewSpecificationDialog({
  projectId,
  onClose,
}: {
  projectId: string;
  onClose: () => void;
}) {
  const papers = usePapers(projectId);
  const create = useCreateSpecification(projectId);
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [paperId, setPaperId] = useState("");
  const options = papers.data?.items ?? [];
  const selected = paperId || options[0]?.id || "";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(
      { name: name.trim(), paper_id: selected },
      {
        onSuccess: (spec) =>
          void navigate(
            `/projects/${encodeURIComponent(projectId)}/specifications/${encodeURIComponent(spec.id)}`,
          ),
      },
    );
  };

  return (
    <Dialog title="New specification" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name">
          {(id) => (
            <TextInput
              id={id}
              value={name}
              maxLength={200}
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <Field label="Paper" hint="Evidence in the specification is checked against this paper.">
          {(id, describedBy) => (
            <select
              id={id}
              aria-describedby={describedBy}
              className="w-full rounded-md border border-zinc-300 bg-white px-2 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
              value={selected}
              onChange={(event) => setPaperId(event.target.value)}
            >
              {options.map((paper) => (
                <option key={paper.id} value={paper.id}>
                  {paper.title}
                </option>
              ))}
            </select>
          )}
        </Field>
        <p className="text-xs text-zinc-500">
          Revision 1 starts from a template in which everything the paper must supply is empty or
          unknown.
        </p>
        {create.error ? (
          <p role="alert" className="text-sm text-red-700 dark:text-red-400">
            {create.error instanceof ApiError ? create.error.message : "Creation failed."}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button
            type="submit"
            variant="primary"
            disabled={!name.trim() || !selected || create.isPending}
          >
            Create specification
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function SpecificationsPage() {
  const { projectId = "" } = useParams();
  const specifications = useSpecifications(projectId);
  const papers = usePapers(projectId);
  const [creating, setCreating] = useState(false);
  const hasPapers = (papers.data?.items.length ?? 0) > 0;
  const base = `/projects/${encodeURIComponent(projectId)}`;

  const newButton = (
    <Button variant="primary" disabled={!hasPapers} onClick={() => setCreating(true)}>
      <Plus aria-hidden className="size-4" />
      New specification
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Specifications"
        description="Versioned, evidence-linked strategy specifications. Approved revisions are immutable."
        actions={newButton}
      />
      {specifications.isPending || papers.isPending ? (
        <LoadingState label="Loading specifications…" />
      ) : specifications.isError ? (
        <ErrorState error={specifications.error} onRetry={() => void specifications.refetch()} />
      ) : specifications.data.items.length === 0 ? (
        <EmptyState
          title="No specifications yet"
          action={hasPapers ? newButton : <Link to={`${base}/papers`}>Import a paper</Link>}
        >
          {hasPapers
            ? "Create a specification from one of this project's papers."
            : "A specification is drafted from a paper, so import a paper first."}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
          {specifications.data.items.map((spec) => (
            <li key={spec.id}>
              <Link
                to={`${base}/specifications/${encodeURIComponent(spec.id)}`}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 hover:bg-zinc-50 dark:hover:bg-zinc-800/60"
              >
                <div className="min-w-0 flex-1 basis-60">
                  <p className="truncate font-medium">{spec.name}</p>
                  <p className="text-xs text-zinc-500">
                    {spec.latest_revision} revision{spec.latest_revision === 1 ? "" : "s"} · updated{" "}
                    {formatDateTime(spec.updated_at)}
                  </p>
                </div>
                {spec.approved_revision !== null ? (
                  <span className="flex items-center gap-1 text-xs">
                    <RevisionStatus status="approved" /> revision {spec.approved_revision}
                  </span>
                ) : (
                  <RevisionStatus status="draft" />
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {creating ? (
        <NewSpecificationDialog projectId={projectId} onClose={() => setCreating(false)} />
      ) : null}
    </>
  );
}
