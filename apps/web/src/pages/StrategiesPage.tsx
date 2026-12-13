import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import type { Schemas } from "../api/client";
import { useRevision, useSpecifications } from "../api/research";
import {
  useReviewStrategy,
  useStageStrategy,
  useStrategies,
  useStrategy,
  useStrategyEnvironment,
} from "../api/strategies";
import { ApprovalDialog } from "../components/ApprovalDialog";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, Select } from "../components/ui";

function Editor({
  project,
  revision,
  current,
  latest,
  active,
  onSave,
}: {
  project: string;
  revision: string;
  current: Schemas["StrategyDetail"] | undefined;
  latest: number;
  active: boolean;
  onSave: (id: string) => void;
}) {
  const environment = useStrategyEnvironment();
  const save = useStageStrategy(project);
  const review = useReviewStrategy(project, current?.id ?? "");
  const [decision, setDecision] = useState<Schemas["StrategyReview"]["decision"] | null>(null);
  const [source, setSource] = useState(current?.source ?? "");
  const dirty = source !== (current?.source ?? "");
  const example = environment.data?.sma_source;
  return (
    <div className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor="strategy" className="text-sm font-semibold">
          Python source
        </label>
        {active && !source && (
          <Button disabled={!example} onClick={() => setSource(example ?? "")}>
            Load SMA example
          </Button>
        )}
        {current && (
          <span className="text-xs text-zinc-500">
            {current.origin} / {current.status} {current.decided_by && `by ${current.decided_by}`}
          </span>
        )}
      </div>
      <textarea
        id="strategy"
        spellCheck={false}
        readOnly={!active}
        value={source}
        onChange={(event) => setSource(event.target.value)}
        placeholder="def generate_signals(bars, params, warmup):"
        className="h-[45vh] w-full rounded-md border border-zinc-300 bg-white p-3 font-mono text-xs leading-relaxed dark:border-zinc-700 dark:bg-zinc-900"
      />
      <p className="text-sm text-zinc-600 dark:text-zinc-400">
        {source === example ? (
          "Built-in SMA crossover. Verify the rules and fast_window / slow_window parameters."
        ) : (
          <>
            Custom code requires Docker. {environment.data?.message}{" "}
            <Link className="underline" to="/settings">
              Check setup
            </Link>
          </>
        )}
      </p>
      {environment.error && <ErrorState error={environment.error} />}
      {current?.diff && !dirty && (
        <details>
          <summary className="cursor-pointer text-sm">Changes from v{current.version - 1}</summary>
          <pre className="mt-2 max-h-64 overflow-auto bg-zinc-100 p-2 text-xs dark:bg-zinc-800">
            {current.diff}
          </pre>
        </details>
      )}
      {current && !dirty && (
        <p className="break-all font-mono text-xs text-zinc-500">
          Source SHA-256 {current.source_sha256}
        </p>
      )}
      {active && (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            disabled={!dirty || !source.trim() || save.isPending}
            onClick={() =>
              save.mutate(
                { specification_revision_id: revision, base_version: latest, source },
                { onSuccess: (saved) => onSave(saved.id) },
              )
            }
          >
            Save as v{latest + 1}
          </Button>
          {dirty && <Button onClick={() => setSource(current?.source ?? "")}>Discard edits</Button>}
          {current?.status === "approved" && !dirty && (
            <Link
              className="self-center text-sm underline"
              to={`/projects/${encodeURIComponent(project)}/backtests?strategy=${current.id}`}
            >
              Configure backtest
            </Link>
          )}
          {current?.status === "draft" && !dirty && (
            <>
              <Button onClick={() => setDecision("approved")}>Approve code</Button>
              <Button onClick={() => setDecision("rejected")}>Reject code</Button>
            </>
          )}
        </div>
      )}
      {save.error && <ErrorState error={save.error} />}
      {current && decision && (
        <ApprovalDialog
          title={
            decision === "approved"
              ? `Approve strategy v${current.version}`
              : `Reject strategy v${current.version}`
          }
          contentSha256={current.content_sha256}
          pending={review.isPending}
          error={review.error}
          reject={decision === "rejected"}
          onClose={() => {
            setDecision(null);
            review.reset();
          }}
          onApprove={(reviewer) =>
            review.mutate(
              { reviewer, content_sha256: current.content_sha256, decision },
              { onSuccess: () => setDecision(null) },
            )
          }
        >
          <p className="text-sm">
            Review the code against the linked specification. The hash covers both inputs and the
            runtime. Nothing runs yet.
          </p>
        </ApprovalDialog>
      )}
    </div>
  );
}

export function StrategiesPage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const specs = useSpecifications(projectId);
  const strategies = useStrategies(projectId);
  const versions = strategies.data?.items ?? [];
  const choices = (specs.data?.items ?? []).flatMap((spec) =>
    spec.revisions
      .filter(
        (revision) =>
          revision.status === "approved" ||
          versions.some((v) => v.specification_revision_id === revision.id),
      )
      .map((revision) => ({ spec, revision })),
  );
  const selected =
    choices.find((item) => item.revision.id === params.get("revision")) ?? choices[0];
  const revisionId = selected?.revision.id ?? "";
  const history = versions.filter((item) => item.specification_revision_id === revisionId);
  const selectedVersion = history.find((item) => item.id === params.get("strategy")) ?? history[0];
  const detail = useStrategy(projectId, selectedVersion?.id ?? "");
  const linked = useRevision(selected?.spec.id ?? "", selected?.revision.revision ?? null);
  const choose = (strategy: string) =>
    setParams({ revision: revisionId, strategy }, { replace: true });
  const base = `/projects/${encodeURIComponent(projectId)}/specifications`;
  const error = specs.error || strategies.error || detail.error || linked.error;
  if (error) return <ErrorState error={error} />;
  return (
    <>
      <PageHeader
        title="Strategies"
        description="Review signal code against an approved specification. Saving never runs the code."
      />
      {specs.isPending || strategies.isPending ? (
        <LoadingState />
      ) : !selected ? (
        <EmptyState
          title="Approve a specification first"
          action={
            <Link className="underline" to={base}>
              Open specifications
            </Link>
          }
        >
          Resolve any missing inputs and review assumptions before staging a strategy.
        </EmptyState>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 lg:grid-cols-2">
            <Field label="Specification revision">
              {(id) => (
                <Select
                  id={id}
                  value={revisionId}
                  onChange={(e) => setParams({ revision: e.target.value })}
                >
                  {choices.map(({ spec, revision }) => (
                    <option key={revision.id} value={revision.id}>
                      {spec.name} / r{revision.revision} / {revision.status}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            {!!history.length && (
              <Field label="Code version">
                {(id) => (
                  <Select
                    id={id}
                    value={selectedVersion?.id}
                    onChange={(e) => choose(e.target.value)}
                  >
                    {history.map((item) => (
                      <option key={item.id} value={item.id}>
                        v{item.version} / {item.status} / {item.runtime}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            )}
          </div>
          {selectedVersion && detail.isPending ? (
            <LoadingState />
          ) : (
            <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
              <Editor
                key={`${revisionId}/${selectedVersion?.id}`}
                project={projectId}
                revision={revisionId}
                current={detail.data}
                latest={history[0]?.version ?? 0}
                active={selected.revision.status === "approved"}
                onSave={choose}
              />
              <aside className="min-w-0 space-y-4">
                <Section title="Signals v1">
                  <p className="text-sm">
                    Yield one <code>(timestamp, entry, exit)</code> per bar. Use the exact timestamp
                    and two booleans. No signals during warm-up, conflicts or future data. OHLCV
                    values are decimal strings. Only the engine handles money.
                  </p>
                </Section>
                <Section title="Linked specification">
                  <Link
                    className="text-sm underline"
                    to={`${base}/${selected.spec.id}?revision=${selected.revision.revision}`}
                  >
                    Open revision {selected.revision.revision}
                  </Link>
                  {linked.data && (
                    <pre className="mt-2 max-h-[44vh] overflow-auto font-mono text-xs">
                      {JSON.stringify(linked.data.content, null, 2)}
                    </pre>
                  )}
                </Section>
              </aside>
            </div>
          )}
        </div>
      )}
    </>
  );
}
