import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { useDataset, useDatasets } from "../api/datasets";
import { useSpecifications } from "../api/research";
import {
  type Protocol,
  type RunPlan,
  type RunRequest,
  usePreviewRun,
  useQueueRun,
} from "../api/runs";
import { useStrategies, useStrategyEnvironment } from "../api/strategies";
import { formatDateTime, utcBar } from "../lib/format";
import { ApprovalDialog } from "./ApprovalDialog";
import { experimentInput, ExperimentSetup, ProtocolSummary } from "./ExperimentSetup";
import { EmptyState, ErrorState, LoadingState } from "./states";
import { Button, Field, Section, Select, TextInput } from "./ui";

export function InputSummary({ plan }: { plan: RunPlan }) {
  const policy = plan.execution;
  return (
    <div className="space-y-2 text-sm break-words">
      <p className="font-medium">
        {plan.name} / v{plan.strategy_version} / {plan.runtime}
      </p>
      <p>
        {plan.dataset.symbol} on {plan.dataset.venue} / {plan.dataset.timeframe} /{" "}
        {plan.research_mode}
      </p>
      <p>
        {plan.start} to {plan.end} (inclusive). Warm-up: {policy.warmup_bars} bars.
      </p>
      {plan.observed_bars != null && (
        <p>
          {plan.observed_bars.toLocaleString()} observed bars.{" "}
          {plan.observed_bars > 100000 &&
            "Results stay local. Research ZIPs require a window of up to 100,000 bars."}
        </p>
      )}
      <p>
        {policy.initial_cash} cash / fraction {policy.position_fraction} / fees {policy.fee_bps} bps
        / slippage {policy.slippage_bps} bps / annual risk-free fraction {policy.risk_free_rate}.
      </p>
      <p>
        {plan.engine} / {plan.split.replaceAll("_", " ")}. Close signals fill at the next open.
        Gaps: {policy.missing_bar_policy}. No forced liquidation.
      </p>
      {plan.overrides.length > 0 && (
        <p className="text-amber-800 dark:text-amber-300">
          Different from specification (accounting only): {plan.overrides.join("; ")}
        </p>
      )}
      {plan.assumptions.length > 0 && (
        <details>
          <summary className="cursor-pointer">
            Approved assumptions ({plan.assumptions.length})
          </summary>
          <ul className="list-disc space-y-1 pl-5">
            {plan.assumptions.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function WindowInputs({
  previous,
  last,
}: {
  previous: RunPlan | undefined;
  last: string | undefined;
}) {
  const [dates, setDates] = useState({
    start: previous?.start.slice(0, 19) ?? "",
    end: previous?.end.slice(0, 19) ?? "",
  });
  return (
    <>
      {last && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Quick window (UTC)</span>
          {[1, 7, 30].map((days) => (
            <Button
              key={days}
              onClick={() =>
                setDates({
                  start: new Date(Date.parse(last) - (days * 1440 - 1) * 60000)
                    .toISOString()
                    .slice(0, 19),
                  end: last.slice(0, 19),
                })
              }
            >
              Last {days === 1 ? "day" : `${days} days`}
            </Button>
          ))}
          <Button variant="ghost" onClick={() => setDates({ start: "", end: "" })}>
            Clear
          </Button>
        </div>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {(["start", "end"] as const).map((key) => (
          <Field key={key} label={key === "start" ? "Start (UTC)" : "End (UTC)"}>
            {(id) => (
              <TextInput
                id={id}
                type="datetime-local"
                step="1"
                name={key}
                value={dates[key]}
                onChange={(event) => setDates({ ...dates, [key]: event.target.value })}
              />
            )}
          </Field>
        ))}
      </div>
    </>
  );
}

export function RunSetup({
  project,
  strategy,
  previous,
  previousProtocol,
  validate,
  onQueued,
}: {
  project: string;
  strategy: string;
  previous: RunPlan | undefined;
  previousProtocol: Protocol | null;
  validate: boolean;
  onQueued: (id: string) => void;
}) {
  const specs = useSpecifications(project);
  const strategies = useStrategies(project);
  const datasets = useDatasets(project);
  const environment = useStrategyEnvironment();
  const preview = usePreviewRun(project);
  const queue = useQueueRun(project);
  const [selected, setSelected] = useState(previous?.strategy_id ?? strategy);
  const [dataset, setDataset] = useState(previous?.dataset_id ?? "");
  const [reviewing, setReviewing] = useState(false);
  const [reject, setReject] = useState(false);
  const choices = (strategies.data?.items ?? []).flatMap((code) => {
    const linked = specs.data?.items.find(
      (spec) =>
        spec.paper_id &&
        spec.revisions.some(
          (r) => r.id === code.specification_revision_id && r.status === "approved",
        ),
    );
    return linked && code.status === "approved" ? [{ linked, code }] : [];
  });
  const data = datasets.data?.items ?? [];
  const chosen = selected || choices[0]?.code.id || "";
  const target = dataset || data[0]?.id || "";
  const detail = useDataset(project, target);
  const report = detail.data?.report;
  const fraction = report?.first_timestamp.match(/\.\d+/)?.[0] ?? "";
  const option = choices.find((choice) => choice.code.id === chosen);
  const needsDocker = option?.code.runtime === "docker";
  const error = strategies.error || specs.error || datasets.error;
  const base = `/projects/${encodeURIComponent(project)}`;
  const policy = previous?.execution;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (key: string) => String(form.get(key) ?? "").trim();
    const endpoint = (value: string) => (value ? utcBar(value, fraction) : null);
    const request: RunRequest = {
      dataset_id: target,
      strategy_id: chosen,
      start: endpoint(read("start")),
      end: endpoint(read("end")),
      initial_cash: read("initial_cash"),
      position_fraction: read("position_fraction") || null,
      fee_bps: read("fee_bps") || null,
      slippage_bps: read("slippage_bps") || null,
      risk_free_rate: read("risk_free_rate"),
      missing_bar_policy: read("gaps") === "stop" ? "stop" : "warn",
      experiment: experimentInput(form, fraction),
    };
    setReject(false);
    preview.mutate(request, { onSuccess: () => setReviewing(true) });
  }

  if (error) return <ErrorState error={error} />;
  if (strategies.isPending || specs.isPending || datasets.isPending) return <LoadingState />;
  if (!choices.length || !data.length)
    return (
      <EmptyState
        title={!choices.length ? "Approve strategy code first" : "Import a dataset first"}
        action={
          <Link className="underline" to={`${base}/${!choices.length ? "strategies" : "datasets"}`}>
            {!choices.length ? "Open strategies" : "Open datasets"}
          </Link>
        }
      >
        A backtest needs approved code and a matching, immutable OHLCV dataset.
      </EmptyState>
    );
  return (
    <Section title="Configure a backtest">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 lg:grid-cols-2">
          <Field label="Approved strategy">
            {(id) => (
              <Select id={id} value={chosen} onChange={(event) => setSelected(event.target.value)}>
                {!option && (
                  <option value={chosen} disabled>
                    Version no longer approved
                  </option>
                )}
                {choices.map(({ linked, code }) => (
                  <option key={code.id} value={code.id}>
                    {linked.name} / r{linked.approved_revision} / v{code.version} / {code.runtime}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Dataset version">
            {(id) => (
              <Select id={id} value={target} onChange={(event) => setDataset(event.target.value)}>
                {data.map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.declaration.symbol} / {version.declaration.venue} /{" "}
                    {version.declaration.timeframe} / {formatDateTime(version.created_at)} /{" "}
                    {version.id.slice(0, 8)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        {detail.error && <ErrorState error={detail.error} />}
        {report && (
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            {report.rows.toLocaleString()} bars from {report.first_timestamp} to{" "}
            {report.last_timestamp} / {report.missing_bars} missing.{" "}
            {report.rows > 100000
              ? needsDocker
                ? "Choose up to 100,000 bars for custom code."
                : "Leave dates empty to stream the full history with the example SMA. Choose up to 100,000 bars for a holdout or a research ZIP."
              : "Leave dates empty for all bars."}{" "}
            Use exact bar opens including warm-up.
            {fraction && ` The dataset's ${fraction}s offset is applied to all entered times.`}
          </p>
        )}
        <WindowInputs
          key={target}
          previous={target === previous?.dataset_id ? previous : undefined}
          last={
            detail.data?.version?.declaration.timeframe === "1m" && report && report.rows >= 43200
              ? report.last_timestamp
              : undefined
          }
        />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {(
            [
              ["initial_cash", "Starting cash", policy?.initial_cash ?? "10000"],
              ["position_fraction", "Cash fraction (0 to 1]", policy?.position_fraction],
              ["fee_bps", "Fee (bps)", policy?.fee_bps],
              ["slippage_bps", "Slippage (bps)", policy?.slippage_bps],
              ["risk_free_rate", "Annual risk-free rate (fraction)", policy?.risk_free_rate ?? "0"],
            ] as const
          ).map(([name, label, value]) => (
            <Field key={name} label={label}>
              {(id) => (
                <TextInput
                  id={id}
                  name={name}
                  inputMode="decimal"
                  pattern="[0-9]+([.][0-9]+)?"
                  defaultValue={value ?? ""}
                  placeholder="From approved specification"
                  required={name === "initial_cash" || name === "risk_free_rate"}
                />
              )}
            </Field>
          ))}
          <Field label="Missing bar policy">
            {(id) => (
              <Select id={id} name="gaps" defaultValue={policy?.missing_bar_policy ?? "warn"}>
                <option value="warn">Skip fill and warn</option>
                <option value="stop">Stop the run</option>
              </Select>
            )}
          </Field>
        </div>
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
          A basis point is 0.01%. Overrides change accounting only. The signal function always
          receives approved parameters.
        </p>
        <ExperimentSetup previous={previousProtocol} enabled={validate} />
        {needsDocker && !environment.data?.docker_ready && (
          <p role="status" className="text-sm">
            {environment.data?.message || "Docker readiness required."}{" "}
            <Link className="underline" to="/settings">
              Check setup
            </Link>
          </p>
        )}
        {preview.error && <ErrorState error={preview.error} />}
        <Button
          type="submit"
          variant="primary"
          disabled={
            preview.isPending ||
            !option ||
            !report ||
            (needsDocker && !environment.data?.docker_ready)
          }
        >
          Review inputs
        </Button>
      </form>
      {reviewing && preview.data && preview.variables && (
        <ApprovalDialog
          title={
            reject
              ? "Reject this attempt"
              : preview.data.review.protocol
                ? "Approve holdout access"
                : "Approve this backtest"
          }
          reject={reject}
          contentSha256={preview.data.content_sha256}
          error={queue.error}
          pending={queue.isPending}
          onClose={() => {
            setReviewing(false);
            queue.reset();
          }}
          onApprove={(approved_by) => {
            const { review, content_sha256 } = preview.data;
            queue.mutate(
              {
                approved_by,
                decision: reject ? "rejected" : "approved",
                content_sha256,
                request: preview.variables,
                approval_id: review.approval_id,
                expires_at: review.expires_at,
              },
              { onSuccess: (run) => onQueued(run.job.id) },
            );
          }}
        >
          <InputSummary plan={preview.data.review.plan} />
          {preview.data.review.protocol && (
            <ProtocolSummary protocol={preview.data.review.protocol} />
          )}
          <p className="text-sm">
            {reject
              ? "Save a rejected attempt without running code or reserving the holdout."
              : "Approval reserves this period and runs the strategy after a synthetic preflight. Fills assume liquidity."}
          </p>
          <Button disabled={queue.isPending} onClick={() => setReject(!reject)}>
            {reject ? "Return to approval" : "Record a rejection instead"}
          </Button>
        </ApprovalDialog>
      )}
    </Section>
  );
}
