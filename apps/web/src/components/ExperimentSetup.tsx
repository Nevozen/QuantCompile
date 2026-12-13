import { useState } from "react";

import type { Schemas } from "../api/client";
import type { Protocol } from "../api/runs";
import { utcBar } from "../lib/format";
import { Field, Select, TextArea, TextInput } from "./ui";

type Claim = Schemas["PaperClaim-Input"];
const conditions = ["market", "data", "period", "costs", "methodology"] as const;

export function experimentInput(
  form: FormData,
  fraction: string,
): Schemas["Experiment-Input"] | null {
  if (!form.has("validate")) return null;
  const read = (key: string) => String(form.get(key) ?? "").trim();
  const match = (key: string) => {
    const value = read(key);
    return value === "same" || value === "different" ? value : "unknown";
  };
  const claim: Claim | null = form.has("compare")
    ? {
        metric: read("measure") as Claim["metric"],
        page: Number(read("page")),
        value: read("value"),
        excerpt: read("excerpt"),
        notes: read("notes"),
        market: match("market"),
        data: match("data"),
        period: match("period"),
        costs: match("costs"),
        methodology: match("methodology"),
      }
    : null;
  return {
    hypothesis: read("hypothesis"),
    holdout_start: utcBar(read("holdout"), fraction),
    claim,
  };
}

export function ExperimentSetup({
  previous,
  enabled,
}: {
  previous: Protocol | null;
  enabled: boolean;
}) {
  const prior = previous?.experiment;
  const claim = prior?.claim;
  const [validate, setValidate] = useState(enabled || !!prior);
  const [compare, setCompare] = useState(!!claim);
  return (
    <fieldset className="min-w-0 space-y-3 border-y border-zinc-200 py-4 text-sm dark:border-zinc-800">
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          name="validate"
          checked={validate}
          onChange={(e) => setValidate(e.target.checked)}
        />
        Validate with a chronological holdout
      </label>
      {!validate ? (
        <p className="text-xs text-zinc-500">
          An ordinary run also counts as exposure to its dates. Reserve a holdout before testing on
          those bars.
        </p>
      ) : (
        <>
          <div className="grid gap-3 md:grid-cols-[1fr_auto]">
            <Field label="Hypothesis">
              {(id) => (
                <TextInput
                  id={id}
                  name="hypothesis"
                  required
                  maxLength={200}
                  defaultValue={prior?.hypothesis}
                  placeholder="What are you testing?"
                />
              )}
            </Field>
            <Field label="Holdout starts (UTC)">
              {(id) => (
                <TextInput
                  id={id}
                  name="holdout"
                  required
                  type="datetime-local"
                  step="1"
                  defaultValue={prior?.holdout_start.slice(0, 19)}
                />
              )}
            </Field>
          </div>
          <p>
            Earlier bars form the development window. The test starts flat with fresh cash. Separate
            evaluations compare the approved costs, zero costs and an extra 10/5 bps for
            fees/slippage. Prefix and repeat checks run the signal function multiple times.
          </p>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              name="compare"
              checked={compare}
              onChange={(e) => setCompare(e.target.checked)}
            />
            Compare a paper metric with the holdout
          </label>
          {compare && (
            <>
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label="Paper measure">
                  {(id) => (
                    <Select name="measure" id={id} defaultValue={claim?.metric}>
                      <option value="total_return">Total return (%)</option>
                      <option value="max_drawdown">Max drawdown (%)</option>
                      <option value="sharpe">Sharpe (ratio)</option>
                    </Select>
                  )}
                </Field>
                <Field label="Printed value">
                  {(id) => (
                    <TextInput
                      id={id}
                      name="value"
                      required
                      pattern="[+\-]?[0-9]+([.][0-9]+)?"
                      defaultValue={claim?.value}
                      placeholder="12.5 for 12.5%"
                    />
                  )}
                </Field>
                <Field label="PDF page">
                  {(id) => (
                    <TextInput
                      id={id}
                      name="page"
                      type="number"
                      min={1}
                      required
                      defaultValue={claim?.page}
                    />
                  )}
                </Field>
              </div>
              <Field label="Exact quote including the value and unit">
                {(id) => (
                  <TextArea
                    id={id}
                    name="excerpt"
                    required
                    minLength={3}
                    maxLength={500}
                    defaultValue={claim?.excerpt}
                  />
                )}
              </Field>
              <p>Which conditions match the original research?</p>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
                {conditions.map((name) => (
                  <Field label={name[0]!.toUpperCase() + name.slice(1)} key={name}>
                    {(id) => (
                      <Select id={id} name={name} defaultValue={claim?.[name] ?? "unknown"}>
                        <option value="unknown">Unknown</option>
                        <option value="different">Different</option>
                        <option value="same">Same</option>
                      </Select>
                    )}
                  </Field>
                ))}
              </div>
              <Field label="Reason for comparison or discrepancies">
                {(id) => (
                  <TextInput
                    id={id}
                    name="notes"
                    required
                    maxLength={1000}
                    defaultValue={claim?.notes}
                  />
                )}
              </Field>
            </>
          )}
        </>
      )}
    </fieldset>
  );
}

export function ProtocolSummary({ protocol }: { protocol: Protocol }) {
  const { experiment, development_bars, holdout_bars, prior_exposure } = protocol;
  const { claim } = experiment;
  return (
    <div className="space-y-2 border-l-2 border-teal-600 pl-3 text-sm break-words">
      <p className="font-medium">{experiment.hypothesis}</p>
      <p>
        Development: {development_bars} bars through {protocol.development_end}. Holdout:{" "}
        {holdout_bars} bars from {experiment.holdout_start}. Reset cash, no carried orders.
      </p>
      <p className={prior_exposure ? "font-semibold text-amber-800 dark:text-amber-300" : ""}>
        {prior_exposure
          ? "Exploratory only: an earlier attempt overlaps this holdout."
          : "No earlier overlapping attempt recorded here. Prior use elsewhere is unknown."}
      </p>
      <details>
        <summary className="cursor-pointer">Frozen checks and costs</summary>
        <p>Prefix lengths: {protocol.prefixes.join(", ")}. Repeat the full run once.</p>
        {protocol.grid.map((row) => (
          <p key={row.name}>
            {row.name}: {row.fee_bps} fee / {row.slippage_bps} slippage (bps)
          </p>
        ))}
      </details>
      {claim && (
        <>
          <p>
            Transcribed {claim.metric.replaceAll("_", " ")}: {claim.value}
            {claim.metric !== "sharpe" && "%"} / PDF p. {claim.page}
          </p>
          <blockquote className="whitespace-pre-wrap">{claim.excerpt}</blockquote>
          <p>
            {conditions.map((name) => `${name}: ${claim[name]}`).join("; ")}. {claim.notes}
          </p>
        </>
      )}
    </div>
  );
}
