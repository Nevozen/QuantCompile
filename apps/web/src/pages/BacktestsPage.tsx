import { Link, useParams, useSearchParams } from "react-router";

import { type Run, useCancelRun, useRun, useRuns } from "../api/runs";
import { ProtocolSummary } from "../components/ExperimentSetup";
import { ResearchExport } from "../components/ResearchExport";
import { RunResults } from "../components/RunResults";
import { InputSummary, RunSetup } from "../components/RunSetup";
import { ErrorState, LoadingState } from "../components/states";
import { Button, PageHeader, Section } from "../components/ui";
import { ValidationResults } from "../components/ValidationResults";
import { formatDateTime } from "../lib/format";

function Attempt({ run, onRetry }: { run: Run; onRetry: () => void }) {
  const { plan, job, manifest } = run;
  const cancel = useCancelRun(plan.project_id);
  const active = job.state === "running" || job.state === "queued";
  return (
    <div className="min-w-0 space-y-4">
      <Section
        title={`Backtest ${job.id.slice(0, 8)} / ${job.milestone === "rejected" ? "rejected" : job.state}`}
      >
        <InputSummary plan={plan} />
        {run.protocol && (
          <div className="mt-3">
            <ProtocolSummary protocol={run.protocol} />
          </div>
        )}
        {!manifest?.validation && !active && (
          <p className="mt-2 text-sm">Validation: not run{run.protocol ? " to completion" : ""}.</p>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          {active ? (
            <>
              <span role="status">
                {job.cancel_requested ? "Stopping..." : (job.milestone ?? job.state)}
              </span>
              <Button
                onClick={() => cancel.mutate(job.id)}
                disabled={cancel.isPending || job.cancel_requested}
              >
                Cancel run
              </Button>
            </>
          ) : (
            <Button onClick={onRetry}>Review for another run</Button>
          )}
          {manifest && (
            <details className="min-w-0 max-w-full">
              <summary className="cursor-pointer">Run manifest and hashes</summary>
              <pre className="mt-2 max-h-72 overflow-auto text-xs">
                {JSON.stringify({ plan, protocol: run.protocol, manifest }, null, 2)}
              </pre>
            </details>
          )}
        </div>
        {job.error_message && (
          <p role="alert" className="mt-2 text-sm text-amber-800 dark:text-amber-300">
            {job.error_code}: {job.error_message}
          </p>
        )}
        {cancel.error && <ErrorState error={cancel.error} />}
        {manifest &&
          (manifest.bars > 100000 ? (
            <p className="mt-3 text-xs text-zinc-500">
              This run stays local. For a replayable research ZIP, review a window of up to 100,000
              bars.
            </p>
          ) : (
            <ResearchExport plan={plan} manifest={manifest} />
          ))}
      </Section>
      {job.state === "succeeded" &&
        manifest &&
        (run.protocol ? (
          <ValidationResults project={plan.project_id} id={job.id} />
        ) : (
          <RunResults project={plan.project_id} id={job.id} indexed={!!manifest.storage} />
        ))}
    </div>
  );
}

export function BacktestsPage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const offset = Math.max(0, Number.parseInt(params.get("offset") ?? "0", 10) || 0);
  const runId = params.get("run") ?? "";
  const run = useRun(projectId, runId);
  const currentJob = run.data?.job;
  const watching = currentJob?.state === "queued" || currentJob?.state === "running";
  const history = useRuns(projectId, offset, watching ? runId : undefined);
  const showForm = !runId || params.has("repeat");
  return (
    <>
      <PageHeader
        title="Backtests"
        description="Simulated next-open fills and a buy-and-hold comparison over the same window."
        actions={runId ? <Button onClick={() => setParams({})}>New backtest</Button> : null}
      />
      <div className="grid gap-5 lg:grid-cols-[13rem_minmax(0,1fr)]">
        <nav aria-label="Backtest history" className="min-w-0 space-y-2">
          <h2 className="text-sm font-semibold">Attempts ({history.data?.total ?? 0})</h2>
          <Link
            className="block text-xs underline"
            to={`/projects/${encodeURIComponent(projectId)}/experiments`}
          >
            Compare experiments
          </Link>
          {history.isPending ? (
            <LoadingState />
          ) : history.error ? (
            <ErrorState error={history.error} />
          ) : !history.data.total ? (
            <p className="text-sm text-zinc-500">No runs yet.</p>
          ) : (
            <>
              <div className="max-h-60 overflow-auto lg:max-h-[70vh]">
                {history.data.items.map(({ job, plan, protocol }) => (
                  <button
                    key={job.id}
                    type="button"
                    aria-current={job.id === runId && !showForm ? "page" : undefined}
                    className="block w-full rounded-md p-2 text-left text-sm hover:bg-zinc-100 aria-[current=page]:bg-zinc-200 dark:hover:bg-zinc-800 dark:aria-[current=page]:bg-zinc-800"
                    onClick={() => setParams({ run: job.id, offset: String(offset) })}
                  >
                    <span className="block truncate font-medium">
                      {plan.dataset.symbol} / v{plan.strategy_version}
                    </span>
                    <span className="block text-xs text-zinc-500">
                      {formatDateTime(job.created_at)}
                    </span>
                    <span className="text-xs">
                      {job.milestone === "rejected" ? "rejected" : job.state} / {job.id.slice(0, 8)}
                      {protocol ? " / split" : ""}
                    </span>
                  </button>
                ))}
              </div>
              {history.data.total > 25 && (
                <div className="flex gap-2">
                  <Button
                    disabled={!offset}
                    onClick={() => setParams({ offset: String(offset - 25) })}
                  >
                    Newer
                  </Button>
                  <Button
                    disabled={offset + 25 >= history.data.total}
                    onClick={() => setParams({ offset: String(offset + 25) })}
                  >
                    Older
                  </Button>
                </div>
              )}
            </>
          )}
        </nav>
        <div className="min-w-0">
          {runId && run.isPending ? (
            <LoadingState />
          ) : run.error ? (
            <ErrorState error={run.error} />
          ) : showForm ? (
            <RunSetup
              key={`${projectId}-${runId}-${params.has("validate")}`}
              project={projectId}
              strategy={params.get("strategy") ?? ""}
              previous={run.data?.plan}
              previousProtocol={run.data?.protocol ?? null}
              validate={params.has("validate")}
              onQueued={(id) => setParams({ run: id })}
            />
          ) : (
            run.data && (
              <Attempt
                key={runId}
                run={run.data}
                onRetry={() => setParams({ run: runId, repeat: "1" })}
              />
            )
          )}
        </div>
      </div>
    </>
  );
}
