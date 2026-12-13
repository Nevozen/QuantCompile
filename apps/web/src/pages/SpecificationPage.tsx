import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import type { SpecificationRevision } from "../api/client";
import { useDatasets } from "../api/datasets";
import {
  useApproveRevision,
  useRevision,
  useSaveRevision,
  useSpecification,
  useValidateSpecification,
} from "../api/research";
import { ApprovalDialog } from "../components/ApprovalDialog";
import { Dialog } from "../components/Dialog";
import { IssueList, RevisionStatus } from "../components/IssueList";
import { ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, Select } from "../components/ui";
import { formatDateTime } from "../lib/format";

function useDebounced<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

function Assumptions({ text, onEdit }: { text: string; onEdit: (text: string) => void }) {
  let draft;
  try {
    draft = JSON.parse(text);
  } catch {
    return null;
  }
  if (!Array.isArray(draft?.assumptions) || !draft.assumptions.length) return null;
  return (
    <Section title="Review assumptions">
      <p className="mb-3 text-xs text-zinc-500">
        Check only the assumptions you accept, then save and review the new revision.
      </p>
      {draft.assumptions.map(
        (item: { description: string; status: string }, index: number) =>
          typeof item?.description === "string" && (
            <label key={index} className="mb-3 flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={item.status === "approved"}
                onChange={(event) => {
                  item.status = event.target.checked ? "approved" : "pending_review";
                  onEdit(JSON.stringify(draft, null, 2));
                }}
              />
              {item.description}
            </label>
          ),
      )}
    </Section>
  );
}

function AdaptMarket({
  original,
  onEdit,
  onClose,
}: {
  original: string;
  onEdit: (text: string) => void;
  onClose: () => void;
}) {
  const { projectId = "" } = useParams();
  const datasets = useDatasets(projectId);
  const versions = datasets.data?.items ?? [];
  return (
    <Dialog title="Adapt to a dataset" open onClose={onClose}>
      {datasets.isPending ? (
        <LoadingState />
      ) : datasets.error ? (
        <ErrorState error={datasets.error} />
      ) : !versions.length ? (
        <p className="text-sm">Import a dataset in this project first.</p>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            const version = versions.find(({ id }) => id === form.get("version"));
            if (!version) return;
            const { symbol, timeframe, venue } = version.declaration;
            const draft = JSON.parse(original);
            draft.research_mode = "adaptation";
            draft.market = {
              ...draft.market,
              asset_class: form.get("market"),
              symbols: [symbol],
              venue,
              timeframe,
            };
            draft.approval = { status: "draft" };
            onEdit(JSON.stringify(draft, null, 2));
            onClose();
          }}
        >
          <Field label="Dataset version">
            {(id) => (
              <Select id={id} name="version" required defaultValue="">
                <option disabled value="">
                  Choose a local dataset
                </option>
                {versions.map(({ id, declaration }) => (
                  <option key={id} value={id}>
                    {declaration.symbol} / {declaration.venue} / {declaration.timeframe} /{" "}
                    {id.slice(0, 8)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Asset class">
            {(id) => (
              <Select id={id} name="market" required defaultValue="">
                <option disabled value="">
                  Choose the market
                </option>
                <option value="crypto_spot">Crypto spot</option>
                <option value="synthetic_spot">Synthetic spot</option>
              </Select>
            )}
          </Field>
          <p className="text-sm">
            This changes the market in the editor and marks the study as an adaptation, not a
            replication. The paper, citations, parameters and costs stay unchanged. Review them
            before saving a new revision.
          </p>
          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary">
              Apply to draft
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function RevisionEditor({
  specId,
  revision,
  latestRevision,
  onSaved,
}: {
  specId: string;
  revision: SpecificationRevision;
  latestRevision: number;
  onSaved: (revision: number) => void;
}) {
  const original = JSON.stringify(revision.content, null, 2);
  const [text, setText] = useState(original);
  const [approving, setApproving] = useState(false);
  const [adapting, setAdapting] = useState(false);
  const dirty = text !== original;
  const debounced = useDebounced(text, 400);
  const validation = useValidateSpecification(specId, debounced, dirty && debounced === text);
  const save = useSaveRevision(specId);
  const approve = useApproveRevision(specId);

  const issues = dirty ? validation.data?.issues : revision.issues;
  const blockers = dirty ? validation.data?.approval_blockers : revision.approval_blockers;
  const canApprove =
    !dirty && revision.status === "draft" && revision.approval_blockers.length === 0;

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_22rem]">
      <div className="min-w-0 space-y-3">
        <textarea
          aria-label="Specification JSON"
          spellCheck={false}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="h-[65vh] w-full rounded-md border border-zinc-300 bg-white p-3 font-mono text-xs leading-relaxed dark:border-zinc-700 dark:bg-zinc-900"
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            disabled={!dirty || save.isPending}
            onClick={() =>
              save.mutate(
                { content_text: text, base_revision: latestRevision },
                { onSuccess: (saved) => onSaved(saved.revision) },
              )
            }
          >
            {save.isPending ? "Saving…" : `Save as revision ${latestRevision + 1}`}
          </Button>
          <Button disabled={!canApprove} onClick={() => setApproving(true)}>
            Approve revision {revision.revision}
          </Button>
          {dirty ? (
            <Button variant="ghost" onClick={() => setText(original)}>
              Discard changes
            </Button>
          ) : revision.content &&
            typeof revision.content === "object" &&
            "market" in revision.content ? (
            <Button onClick={() => setAdapting(true)}>Adapt to a dataset</Button>
          ) : null}
          <span className="text-xs text-zinc-500">
            <code>spec_id</code>, <code>revision</code> and <code>approval</code> are managed by
            QuantCompile.
          </span>
        </div>
        {save.error ? <ErrorState error={save.error} /> : null}
      </div>
      <aside className="space-y-4">
        <Assumptions text={text} onEdit={setText} />
        <Section
          title={dirty ? "Checks for unsaved text" : `Checks for revision ${revision.revision}`}
        >
          {dirty && (validation.isPending || debounced !== text) ? (
            <LoadingState label="Validating…" />
          ) : dirty && validation.isError ? (
            <ErrorState error={validation.error} />
          ) : (
            <div className="space-y-4">
              <IssueList
                issues={issues ?? []}
                title="Issues"
                emptyText="Valid against schema version 1 and the linked paper."
              />
              {revision.status === "draft" || dirty ? (
                <IssueList
                  issues={(blockers ?? []).filter(
                    (blocker) => !(issues ?? []).some((issue) => issue.path === blocker.path),
                  )}
                  title="Blocks approval"
                  emptyText="Nothing else blocks approval."
                />
              ) : null}
            </div>
          )}
        </Section>
      </aside>
      {adapting && (
        <AdaptMarket original={original} onEdit={setText} onClose={() => setAdapting(false)} />
      )}
      {approving ? (
        <ApprovalDialog
          title={`Approve revision ${revision.revision}`}
          contentSha256={revision.content_sha256}
          pending={approve.isPending}
          error={approve.error}
          onClose={() => setApproving(false)}
          onApprove={(approvedBy) =>
            approve.mutate(
              {
                revision: revision.revision,
                content_sha256: revision.content_sha256,
                approved_by: approvedBy,
              },
              { onSuccess: () => setApproving(false) },
            )
          }
        />
      ) : null}
    </div>
  );
}

export function SpecificationPage() {
  const { projectId = "", specId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const specification = useSpecification(specId);
  const requested = Number.parseInt(params.get("revision") ?? "", 10);
  const latest = specification.data?.latest_revision ?? null;
  const selected = Number.isInteger(requested) && requested >= 1 ? requested : latest;
  const revision = useRevision(specId, selected);

  if (specification.isPending) return <LoadingState label="Loading specification…" />;
  if (specification.isError) {
    return <ErrorState error={specification.error} onRetry={() => void specification.refetch()} />;
  }
  const spec = specification.data;
  const base = `/projects/${encodeURIComponent(projectId)}`;

  return (
    <>
      <PageHeader
        title={spec.name}
        description={
          <>
            {spec.paper_id ? (
              <Link
                className="underline"
                to={`${base}/papers/${encodeURIComponent(spec.paper_id)}`}
              >
                Linked paper
              </Link>
            ) : (
              "The linked paper was deleted"
            )}
            {spec.approved_revision !== null
              ? ` · revision ${spec.approved_revision} approved`
              : " · no approved revision"}
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-[11rem_1fr]">
        <nav aria-label="Revisions" className="space-y-0.5">
          {spec.revisions.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-current={item.revision === selected ? "page" : undefined}
              onClick={() => setParams({ revision: String(item.revision) }, { replace: true })}
              className={`w-full rounded-md px-2 py-1.5 text-left text-sm ${
                item.revision === selected
                  ? "bg-zinc-200/70 dark:bg-zinc-800"
                  : "hover:bg-zinc-200/40 dark:hover:bg-zinc-800/60"
              }`}
            >
              <span className="flex items-center justify-between gap-2">
                Revision {item.revision}
                <RevisionStatus status={item.status} />
              </span>
              <span className="block text-xs text-zinc-500">
                {formatDateTime(item.created_at)}
                {item.issue_count > 0 ? ` · ${item.issue_count} issues` : ""}
              </span>
            </button>
          ))}
        </nav>
        {revision.isPending ? (
          <LoadingState label="Loading revision…" />
        ) : revision.isError ? (
          <ErrorState error={revision.error} onRetry={() => void revision.refetch()} />
        ) : (
          <div className="min-w-0">
            {revision.data.status === "approved" ? (
              <p className="mb-3 text-sm text-zinc-600 dark:text-zinc-400">
                Approved by {revision.data.approved_by} on{" "}
                {revision.data.approved_at ? formatDateTime(revision.data.approved_at) : ""}. This
                revision cannot change; saving edits creates a new draft revision.{" "}
                <Link className="underline" to={`${base}/strategies?revision=${revision.data.id}`}>
                  Review strategy code
                </Link>
              </p>
            ) : null}
            <RevisionEditor
              key={`${revision.data.id}-${revision.data.status}`}
              specId={specId}
              revision={revision.data}
              latestRevision={spec.latest_revision}
              onSaved={(number) => setParams({ revision: String(number) }, { replace: true })}
            />
          </div>
        )}
      </div>
    </>
  );
}
