import { useState } from "react";

import type { Schemas } from "../api/client";
import { type Scenario, useValidation } from "../api/runs";
import { metric, RunResults } from "./RunResults";
import { ErrorState, LoadingState } from "./states";
import { Button, Section } from "./ui";

const names = {
  development: "Development",
  holdout: "Holdout",
  frictionless: "Zero cost",
  stress: "Stress",
  full: "Full window",
};

export function Findings({ report }: { report: Schemas["ValidationReport"] }) {
  const { comparison } = report;
  const suffix = comparison.unit === "percent" ? "%" : "";
  return (
    <div className="space-y-3 text-sm break-words">
      <dl className="divide-y divide-zinc-200 dark:divide-zinc-800">
        {report.checks.map((check) => (
          <div key={check.name} className="grid gap-x-4 gap-y-1 py-2 xl:grid-cols-[12rem_1fr]">
            <dt className="font-medium">{check.name}</dt>
            <dd>
              <strong
                className={
                  check.status === "failed"
                    ? "text-red-700 dark:text-red-400"
                    : check.status === "passed"
                      ? "text-teal-800 dark:text-teal-300"
                      : "text-amber-800 dark:text-amber-300"
                }
              >
                {check.status.replaceAll("_", " ")}
              </strong>{" "}
              / {check.evidence}
            </dd>
          </div>
        ))}
      </dl>
      {comparison.metric && (
        <div className="space-y-1 border-l-2 border-zinc-400 pl-3">
          <p className="font-medium">
            {comparison.metric.replaceAll("_", " ")} /{" "}
            {comparison.comparable ? "comparable by declaration" : "not comparable"}
          </p>
          <p>
            Paper: {comparison.reported}
            {suffix}
          </p>
          <p>
            Engine: {comparison.computed == null ? "undefined" : `${comparison.computed}${suffix}`}
          </p>
          {comparison.difference != null && (
            <p>
              Engine minus paper: {comparison.difference}
              {suffix ? " pp" : ""} {comparison.comparable ? "" : "(descriptive only)"}
            </p>
          )}
        </div>
      )}
      <ul className="list-disc space-y-1 pl-4 text-xs text-zinc-600 dark:text-zinc-400">
        {report.caveats.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </div>
  );
}

export function ValidationResults({ project, id }: { project: string; id: string }) {
  const query = useValidation(project, id);
  const [view, setView] = useState<Scenario | "full">("holdout");
  if (query.isPending) return <LoadingState label="Verifying validation report..." />;
  if (query.error) return <ErrorState error={query.error} />;
  const report = query.data;
  const selected = report.outcomes.find((row) => row.scenario === view);
  return (
    <>
      <Section title="Chronological validation">
        <div className="mb-3 overflow-auto">
          <table className="w-full text-right text-sm whitespace-nowrap tabular-nums">
            <thead>
              <tr>
                <th className="text-left">Window</th>
                {[
                  "Fee / slip (bps)",
                  "Strategy",
                  "Buy & hold",
                  "Excess (pp)",
                  "Drawdown",
                  "Trades",
                ].map((text) => (
                  <th key={text} className="pl-4">
                    {text}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {report.outcomes.map((row) => (
                <tr key={row.scenario} className="border-t border-zinc-200 dark:border-zinc-800">
                  <th scope="row" className="py-2 text-left font-medium">
                    {names[row.scenario]}
                  </th>
                  <td>
                    {row.fee_bps} / {row.slippage_bps}
                  </td>
                  <td>{metric(row.strategy.total_return, true)}</td>
                  <td>{metric(row.benchmark.total_return, true)}</td>
                  <td>{metric({ value: row.excess_total_return }, true).replace("%", "")}</td>
                  <td>{metric(row.strategy.max_drawdown, true)}</td>
                  <td>{metric(row.strategy.trade_count)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-zinc-500">
          Zero cost and stress use the same holdout signals. Passing a check is not a profitability
          or replication verdict.
        </p>
        <Findings report={report} />
      </Section>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Portfolio details">
        {([...report.outcomes.map((row) => row.scenario), "full"] as const).map((name) => (
          <Button
            key={name}
            variant={view === name ? "primary" : "secondary"}
            aria-pressed={view === name}
            onClick={() => setView(name)}
          >
            {names[name]}
          </Button>
        ))}
      </div>
      <p className="text-sm font-medium">
        {names[view]} /{" "}
        {selected
          ? `${selected.start} to ${selected.end} / ${selected.bars} bars`
          : "Unsplit reference, not a holdout"}
      </p>
      <RunResults
        key={view}
        project={project}
        id={id}
        scenario={view === "full" ? undefined : view}
      />
    </>
  );
}
