import { Link, useParams, useSearchParams } from "react-router";

import { type Run, useRun, useRuns, useValidation } from "../api/runs";
import { ProtocolSummary } from "../components/ExperimentSetup";
import { metric } from "../components/RunResults";
import { InputSummary } from "../components/RunSetup";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, PageHeader, Section } from "../components/ui";
import { Findings } from "../components/ValidationResults";
import { formatDateTime } from "../lib/format";

function Trial({ run }: { run: Run }) {
  const { job, plan, protocol, manifest } = run;
  const result = useValidation(plan.project_id, manifest?.validation ? job.id : "");
  const holdout = result.data?.outcomes.find((row) => row.scenario === "holdout");
  return (
    <Section
      title={`${job.id.slice(0, 8)} / ${job.milestone === "rejected" ? "rejected" : job.state}`}
    >
      <div className="space-y-3 text-sm">
        <InputSummary plan={plan} />
        {protocol && <ProtocolSummary protocol={protocol} />}
        {job.error_message && (
          <p>
            {job.error_code}: {job.error_message}
          </p>
        )}
        {!manifest?.validation ? (
          <p>Validation: not run to completion.</p>
        ) : result.error ? (
          <ErrorState error={result.error} />
        ) : result.data && holdout ? (
          <>
            <p className="font-semibold tabular-nums">
              Holdout {metric(holdout.strategy.total_return, true)} / buy &amp; hold{" "}
              {metric(holdout.benchmark.total_return, true)}
            </p>
            <Findings report={result.data} />
          </>
        ) : (
          <LoadingState />
        )}
        <Link
          className="underline"
          to={`/projects/${encodeURIComponent(plan.project_id)}/backtests?run=${job.id}`}
        >
          Open attempt
        </Link>
      </div>
    </Section>
  );
}

function comparison(a: Run, b: Run) {
  if (!a.manifest?.validation || !b.manifest?.validation)
    return "At least one attempt has no completed holdout.";
  const mismatches = [];
  if (
    a.plan.parquet_sha256 !== b.plan.parquet_sha256 ||
    a.plan.dataset.symbol !== b.plan.dataset.symbol ||
    a.plan.dataset.venue !== b.plan.dataset.venue
  )
    mismatches.push("dataset");
  if (
    a.plan.start !== b.plan.start ||
    a.plan.end !== b.plan.end ||
    a.protocol?.experiment.holdout_start !== b.protocol?.experiment.holdout_start
  )
    mismatches.push("dates or split");
  if (
    a.plan.engine !== b.plan.engine ||
    a.plan.benchmark !== b.plan.benchmark ||
    JSON.stringify(a.plan.execution) !== JSON.stringify(b.plan.execution)
  )
    mismatches.push("engine or execution inputs");
  if (a.plan.paper_sha256 !== b.plan.paper_sha256) mismatches.push("paper");
  return mismatches.length
    ? `Different ${mismatches.join(", ")}. Not a like-for-like comparison.`
    : "Matching market snapshot, window and execution settings. Check exposure, assumptions and implementation differences before interpreting returns.";
}

export function ExperimentsPage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const offset = Math.max(0, Number.parseInt(params.get("offset") ?? "0", 10) || 0);
  const history = useRuns(projectId, offset);
  const left = params.get("left") ?? "";
  const right = params.get("right") ?? "";
  const a = useRun(projectId, left);
  const b = useRun(projectId, right);
  const base = `/projects/${encodeURIComponent(projectId)}/backtests`;
  const update = (name: string, value: string) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(name, value);
      else next.delete(name);
      return next;
    });
  const error = history.error || a.error || b.error;
  return (
    <>
      <PageHeader
        title="Experiments"
        description="All attempts in submission order, newest first. Select two to compare their evidence."
        actions={
          <Link className="text-sm font-medium underline" to={`${base}?validate`}>
            New holdout
          </Link>
        }
      />
      {error ? (
        <ErrorState error={error} />
      ) : !history.data ? (
        <LoadingState />
      ) : !history.data.total ? (
        <EmptyState title="No attempts yet">
          Define the holdout before opening the test period.
        </EmptyState>
      ) : (
        <div className="min-w-0 space-y-4">
          <Section title={`Attempt register (${history.data.total})`}>
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-sm whitespace-nowrap">
                <thead className="sticky top-0 bg-white dark:bg-zinc-900">
                  <tr>
                    {["Review", "Trial", "Market", "Decision / state", "Holdout", "Select"].map(
                      (k) => (
                        <th className="pb-2 pr-4" key={k}>
                          {k}
                        </th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {history.data.items.map(({ job, plan, protocol }) => (
                    <tr key={job.id} className="border-t border-zinc-200 dark:border-zinc-800">
                      <td className="py-2 pr-4">
                        <Link className="underline" to={`${base}?run=${job.id}`}>
                          {formatDateTime(job.created_at)}
                        </Link>
                      </td>
                      <td
                        className="max-w-60 truncate pr-4"
                        title={protocol?.experiment.hypothesis}
                      >
                        {protocol?.experiment.hypothesis ?? "Full window"} / {job.id.slice(0, 8)}
                      </td>
                      <td className="pr-4">
                        {plan.dataset.symbol} / v{plan.strategy_version}
                      </td>
                      <td className="pr-4">
                        {job.milestone === "rejected" ? "rejected" : job.state}
                      </td>
                      <td className="pr-4">
                        {!protocol || job.milestone === "rejected"
                          ? "not run"
                          : protocol.prior_exposure
                            ? "exploratory"
                            : "first reservation"}
                      </td>
                      <td className="space-x-1 py-1">
                        {(["left", "right"] as const).map((key, i) => {
                          const selected = params.get(key) === job.id;
                          const label = i === 0 ? "A" : "B";
                          return (
                            <Button
                              key={key}
                              aria-label={`Set ${job.id.slice(0, 8)} as ${label}`}
                              aria-pressed={selected}
                              variant={selected ? "primary" : "secondary"}
                              disabled={(i === 0 ? right : left) === job.id}
                              onClick={() => update(key, selected ? "" : job.id)}
                            >
                              {label}
                            </Button>
                          );
                        })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {history.data.total > 25 && (
              <div className="mt-2 space-x-2">
                <Button disabled={!offset} onClick={() => update("offset", String(offset - 25))}>
                  Newer
                </Button>
                <Button
                  disabled={offset + 25 >= history.data.total}
                  onClick={() => update("offset", String(offset + 25))}
                >
                  Older
                </Button>
              </div>
            )}
          </Section>
          {a.data && b.data && (
            <p role="status" className="text-sm font-medium">
              {comparison(a.data, b.data)}
            </p>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            {[a, b].map((query, i) => (
              <div key={i} className="min-w-0">
                {query.data && (
                  <>
                    <h2 className="mb-2 text-sm font-medium">Trial {i === 0 ? "A" : "B"}</h2>
                    <Trial run={query.data} />
                  </>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
