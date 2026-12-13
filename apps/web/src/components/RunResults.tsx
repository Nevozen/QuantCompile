import { useEffect, useMemo, useState } from "react";

import type { Schemas } from "../api/client";
import { type Scenario, useLedger, useResults, useRunPoint } from "../api/runs";
import { ErrorState, LoadingState } from "./states";
import { Button, Section, TextInput } from "./ui";

type Results = Schemas["Results"] | Schemas["Overview"];
type Point = Schemas["Point"];
type ViewProps = { project: string; id: string; results: Results };

function count(portfolio: Results["strategy"], table: Schemas["Ledger"]) {
  return "counts" in portfolio ? portfolio.counts[table]! : portfolio[table].length;
}

const decimal = new Intl.NumberFormat("en", { maximumFractionDigits: 4 });
const percent = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 2 });

function number(value: string | number, asPercent = false) {
  const amount = Number(value);
  if (amount !== 0 && (Math.abs(amount) < 0.0001 || Math.abs(amount) >= 1e12)) {
    return (amount * (asPercent ? 100 : 1)).toExponential(3) + (asPercent ? "%" : "");
  }
  return (asPercent ? percent : decimal).format(amount);
}

export function metric(item: Schemas["Metric"] | undefined, percentage = false) {
  return item?.value != null
    ? number(item.value, percentage)
    : `Undefined (${item?.reason?.replaceAll("_", " ") ?? "not available"})`;
}

const measures = [
  ["total_return", "Total return", true],
  ["cagr", "CAGR", true],
  ["max_drawdown", "Maximum drawdown", true],
  ["volatility_annualized", "Annual volatility", true],
  ["sharpe", "Sharpe", false],
  ["sortino", "Sortino", false],
  ["trade_count", "Closed trades", false],
  ["fill_count", "Fills", false],
  ["win_rate", "Win rate", true],
  ["profit_factor", "Profit factor", false],
  ["turnover", "Turnover / starting cash", false],
  ["total_fees", "Fees", false],
  ["total_slippage_cost", "Slippage cost", false],
] as const;

function Performance({ results }: { results: Results }) {
  return (
    <Section title="Engine metrics">
      <div className="overflow-auto">
        <table className="w-full text-right text-sm tabular-nums">
          <thead>
            <tr>
              <th className="text-left">Measure</th>
              <th>Strategy</th>
              <th>Buy &amp; hold</th>
            </tr>
          </thead>
          <tbody>
            {measures.map(([key, label, ratio]) => (
              <tr key={key} className="border-t border-zinc-200 dark:border-zinc-800">
                <th scope="row" className="py-2 text-left font-normal">
                  {label}
                </th>
                {[results.strategy, results.benchmark].map((portfolio, i) => (
                  <td key={i} className="pl-3" title={String(portfolio.metrics[key]?.value ?? "")}>
                    {metric(portfolio.metrics[key], ratio)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-zinc-500">
        Annualized on a continuous 365-day calendar. Fees and slippage in quote units. Slippage is
        already reflected in fill prices. Cash benchmark allocation: 100%.
      </p>
    </Section>
  );
}

// Keep both extremes of each bucket so an excursion never disappears between display samples.
function extrema(points: Point[], key: "equity" | "drawdown") {
  const step = Math.ceil(points.length / 600);
  const indices = new Set<number>([0, points.length - 1]);
  for (let start = 0; start < points.length; start += step) {
    let low = start,
      high = start;
    for (let i = start + 1; i < Math.min(points.length, start + step); i++) {
      const value = Number(points[i]![key]);
      if (value < Number(points[low]![key])) low = i;
      if (value > Number(points[high]![key])) high = i;
    }
    indices.add(low);
    indices.add(high);
  }
  return [...indices]
    .sort((a, b) => a - b)
    .map((i): [number, number] => [Date.parse(points[i]!.timestamp), Number(points[i]![key])]);
}

function Charts({ results, project, id }: ViewProps) {
  const indexed = "bars" in results;
  const last = (indexed ? results.bars : results.strategy.points.length) - 1;
  const [cursor, setCursor] = useState(last);
  const [settled, setSettled] = useState(last);
  useEffect(() => {
    if (!indexed || cursor === last) return;
    const timer = window.setTimeout(() => setSettled(cursor), 90);
    return () => window.clearTimeout(timer);
  }, [cursor, indexed, last]);
  const query = useRunPoint(
    project,
    id,
    indexed && cursor !== last && settled === cursor ? cursor : null,
  );
  const selected = !indexed
    ? { strategy: results.strategy.points[cursor]!, benchmark: results.benchmark.points[cursor]! }
    : cursor === last
      ? { strategy: results.strategy.final, benchmark: results.benchmark.final }
      : query.data;
  return (
    <>
      {indexed && (
        <form
          className="flex flex-wrap items-center gap-2 text-sm"
          onSubmit={(event) => {
            event.preventDefault();
            setCursor(Number(new FormData(event.currentTarget).get("bar")));
          }}
        >
          <label className="flex items-center gap-2">
            Bar index
            <span className="w-32">
              <TextInput
                type="number"
                name="bar"
                min={0}
                max={last}
                step={1}
                required
                placeholder={String(cursor)}
              />
            </span>
          </label>
          <Button type="submit">Inspect bar</Button>
          <span className="text-xs text-zinc-500">0 to {last.toLocaleString()} / UTC</span>
        </form>
      )}
      <div className="grid min-w-0 gap-4 xl:grid-cols-2">
        {(["equity", "drawdown"] as const).map((field) => (
          <Curve key={field} {...{ results, field, cursor, setCursor, selected, last }} />
        ))}
      </div>
      {query.error && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
    </>
  );
}

function Curve({
  results,
  field,
  cursor,
  setCursor,
  selected,
  last,
}: {
  results: Results;
  field: "equity" | "drawdown";
  cursor: number;
  setCursor: (bar: number) => void;
  selected: Pick<Schemas["PointPair"], "strategy" | "benchmark"> | undefined;
  last: number;
}) {
  const drawdown = field === "drawdown";
  const data = useMemo(() => {
    const start = "bars" in results ? results.start : results.strategy.points[0]!.timestamp;
    const end =
      "bars" in results
        ? results.strategy.final.timestamp
        : results.strategy.points.at(-1)!.timestamp;
    const origin = Date.parse(start);
    const elapsed = Date.parse(end) - origin;
    const x = (time: number) => 85 + ((time - origin) * 701) / elapsed;
    const series = [results.strategy, results.benchmark].map((portfolio) =>
      "points" in portfolio ? extrema(portfolio.points, field) : portfolio[field],
    );
    const values = series.flat().map(([, value]) => value);
    const low = drawdown ? 0 : Math.min(...values);
    const high = Math.max(...values);
    const y = (amount: number) => {
      const ratio = (amount - low) / (high - low || 1);
      return 14 + (drawdown ? ratio : 1 - ratio) * 169;
    };
    const lines = series.map((points) =>
      points.map(([time, value]) => `${x(time).toFixed(2)},${y(value).toFixed(2)}`).join(" "),
    );
    return { lines, x, y, start, end, ticks: high === low ? [low] : [low, (low + high) / 2, high] };
  }, [drawdown, field, results]);
  const point = selected?.strategy;
  const comparison = selected?.benchmark;
  const marker = point && data.x(Date.parse(point.timestamp));
  const label = drawdown ? "Drawdown from peak" : "Equity at close";
  return (
    <Section title={label}>
      <div className="flex flex-wrap justify-between gap-2 text-xs tabular-nums">
        <span>{point?.timestamp ?? `Bar ${cursor}`}</span>
        <span className="font-medium text-sky-800 dark:text-sky-300" title={point?.[field]}>
          Strategy {point ? number(point[field], drawdown) : "..."}
        </span>
        <span
          className="font-medium text-amber-800 dark:text-amber-300"
          title={comparison?.[field]}
        >
          Buy &amp; hold {comparison ? number(comparison[field], drawdown) : "..."}
        </span>
      </div>
      <svg
        className="my-2 w-full"
        viewBox="0 0 800 200"
        role="img"
        aria-label={`${label}: strategy versus buy and hold`}
      >
        {data.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={85}
              x2={786}
              y1={data.y(tick)}
              y2={data.y(tick)}
              stroke="currentColor"
              opacity=".15"
            />
            <text x={79} y={data.y(tick) + 4} textAnchor="end" fill="currentColor" fontSize={18}>
              {drawdown
                ? `${(tick * 100).toFixed(1)}%`
                : tick.toLocaleString("en", { maximumSignificantDigits: 3, notation: "compact" })}
            </text>
          </g>
        ))}
        <polyline
          points={data.lines[1]}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeDasharray="6 4"
          className="text-amber-600 dark:text-amber-300"
        />
        <polyline
          points={data.lines[0]}
          fill="none"
          stroke="currentColor"
          strokeWidth="2.25"
          className="text-sky-700 dark:text-sky-300"
        />
        {marker !== undefined && (
          <line x1={marker} x2={marker} y1="8" y2="188" stroke="currentColor" opacity=".55" />
        )}
      </svg>
      <input
        aria-label={`Inspect ${label.toLowerCase()}`}
        aria-valuetext={
          point && comparison
            ? `${point.timestamp}, strategy ${point[field]}, benchmark ${comparison[field]}`
            : `Bar ${cursor}`
        }
        className="w-full accent-sky-700"
        type="range"
        min={0}
        max={last}
        value={cursor}
        onChange={(event) => setCursor(Number(event.target.value))}
      />
      <div className="flex justify-between gap-2 text-xs text-zinc-500">
        <span>{data.start.slice(0, 10)}</span>
        <span>{data.end.slice(0, 10)}</span>
      </div>
      {!drawdown && point && (
        <p className="mt-2 text-xs tabular-nums">
          Bar {cursor} / Cash {number(point.cash)} / Units {number(point.position)} /{" "}
          {point.entry ? "Enter" : point.exit ? "Exit" : "No signal"}
        </p>
      )}
    </Section>
  );
}

const tables = {
  fills: ["Bar open (UTC)", "Side", "Units", "Price", "Notional", "Fee", "Slippage cost"],
  trades: ["Entry UTC", "Exit UTC", "Net P&L"],
  warnings: ["Bar open (UTC)", "Warning"],
};

function Ledger({ project, id, results }: ViewProps) {
  const [book, setBook] = useState<"strategy" | "benchmark">("strategy");
  const [table, setTable] = useState<keyof typeof tables>("fills");
  const [offset, setOffset] = useState(0);
  const portfolio = results[book];
  const total = count(portfolio, table);
  const local = "points" in portfolio;
  const initial =
    "bars" in results && book === "strategy" && table === "fills" && offset === 0
      ? results.first_fills
      : null;
  const query = useLedger(project, id, book, table, offset, !local && !initial && total > 0);
  const page = local ? portfolio : (initial ?? query.data);
  const first = local ? offset : 0;
  const timestamp = (bar: number) =>
    local ? portfolio.points[bar]!.timestamp : query.data?.timestamps[bar];
  const rows = !page
    ? []
    : table === "fills"
      ? page.fills
          .slice(first, first + 25)
          .map((f) => [
            f.timestamp,
            f.side,
            number(f.quantity),
            number(f.price),
            number(f.notional),
            number(f.fee),
            number(f.slippage_cost),
          ])
      : table === "trades"
        ? page.trades
            .slice(first, first + 25)
            .map((t) => [timestamp(t.entry_bar), timestamp(t.exit_bar), number(t.pnl)])
        : page.warnings
            .slice(first, first + 25)
            .map((notice) => [timestamp(notice.bar), notice.code.replaceAll("_", " ")]);
  return (
    <Section title="Execution log">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <select
          className="mr-2 bg-transparent text-sm"
          aria-label="Portfolio"
          value={book}
          onChange={(e) => {
            setBook(e.target.value === "strategy" ? "strategy" : "benchmark");
            setOffset(0);
          }}
        >
          <option value="strategy">Strategy</option>
          <option value="benchmark">Buy &amp; hold</option>
        </select>
        {(Object.keys(tables) as (keyof typeof tables)[]).map((key) => (
          <Button
            key={key}
            aria-pressed={table === key}
            variant={table === key ? "primary" : "secondary"}
            onClick={() => {
              setTable(key);
              setOffset(0);
            }}
          >
            {key} ({count(portfolio, key)})
          </Button>
        ))}
      </div>
      {query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : total && !page ? (
        <LoadingState label={`Reading ${table}...`} />
      ) : total ? (
        <>
          <div className="overflow-auto">
            <table className="w-full text-left text-sm whitespace-nowrap tabular-nums">
              <thead>
                <tr>
                  {tables[table].map((label) => (
                    <th key={label} className="pr-4">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((values, index) => (
                  <tr key={index} className="border-t border-zinc-200 dark:border-zinc-800">
                    {values.map((cell, i) => (
                      <td key={i} className="py-1.5 pr-4">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {total > 25 && (
            <div className="mt-2 flex items-center gap-2 text-xs">
              <Button disabled={!offset} onClick={() => setOffset(offset - 25)}>
                Previous
              </Button>
              {offset + 1} to {offset + rows.length} of {total}
              <Button disabled={offset + 25 >= total} onClick={() => setOffset(offset + 25)}>
                Next
              </Button>
            </div>
          )}
        </>
      ) : (
        <p className="text-sm">No {table}.</p>
      )}
    </Section>
  );
}

export function RunResults({
  project,
  id,
  scenario,
  indexed = false,
}: {
  project: string;
  id: string;
  scenario?: Scenario | undefined;
  indexed?: boolean;
}) {
  const query = useResults(project, id, scenario, indexed);
  if (query.isPending) return <LoadingState label="Verifying results..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const results = query.data;
  const portfolio = results.strategy;
  const end = "points" in portfolio ? portfolio.points.at(-1)! : portfolio.final;
  return (
    <div className="min-w-0 space-y-4">
      <dl className="grid grid-cols-2 gap-4 border-y border-zinc-200 py-4 sm:grid-cols-4 dark:border-zinc-800">
        {[
          ["Ending equity", number(end.equity)],
          ["Total return", metric(portfolio.metrics.total_return, true)],
          [
            "Excess vs. buy & hold",
            `${number(results.excess_total_return, true).replace("%", "")} pp`,
          ],
          ["Max drawdown", metric(portfolio.metrics.max_drawdown, true)],
        ].map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-zinc-500">{label}</dt>
            <dd className="mt-1 text-lg font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-sm">
        {Number(end.position)
          ? `Open position at end: ${number(end.position)} units, marked at close.`
          : "Flat at the end."}{" "}
        {count(portfolio, "warnings")} strategy warnings. Bar fills are estimates and assume
        liquidity. Gaps are not filled.
        {("bars" in results || results.strategy.points.length > 600) &&
          " Plots retain bucket extremes; use the sliders to inspect every bar."}
      </p>
      <Charts results={results} project={project} id={id} />
      <Ledger results={results} project={project} id={id} />
      <Performance results={results} />
    </div>
  );
}
