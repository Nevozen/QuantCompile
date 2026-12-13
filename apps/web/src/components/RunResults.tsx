import { useMemo, useState } from "react";

import type { Schemas } from "../api/client";
import { type Scenario, useResults } from "../api/runs";
import { ErrorState, LoadingState } from "./states";
import { Button, Section } from "./ui";

type Portfolio = Schemas["Portfolio"];
type Results = Schemas["Results"];
type Point = Schemas["Point"];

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
  return [...indices].sort((a, b) => a - b).map((i) => points[i]!);
}

function Curve({ results, field }: { results: Results; field: "equity" | "drawdown" }) {
  const [cursor, setCursor] = useState(results.strategy.points.length - 1);
  const drawdown = field === "drawdown";
  const data = useMemo(() => {
    const points = results.strategy.points;
    const start = Date.parse(points[0]!.timestamp);
    const elapsed = Date.parse(points.at(-1)!.timestamp) - start;
    const x = (point: Point) => 85 + ((Date.parse(point.timestamp) - start) * 701) / elapsed;
    const series = [results.strategy, results.benchmark].map((portfolio) =>
      extrema(portfolio.points, field),
    );
    const values = series.flat().map((point) => Number(point[field]));
    const low = drawdown ? 0 : Math.min(...values);
    const high = Math.max(...values);
    const y = (amount: number) => {
      const ratio = (amount - low) / (high - low || 1);
      return 14 + (drawdown ? ratio : 1 - ratio) * 169;
    };
    const lines = series.map((points) =>
      points
        .map((point) => `${x(point).toFixed(2)},${y(Number(point[field])).toFixed(2)}`)
        .join(" "),
    );
    return { lines, x, y, ticks: high === low ? [low] : [low, (low + high) / 2, high] };
  }, [drawdown, field, results]);
  const point = results.strategy.points[cursor]!;
  const comparison = results.benchmark.points[cursor]!;
  const label = drawdown ? "Drawdown from peak" : "Equity at close";
  return (
    <Section title={label}>
      <div className="flex flex-wrap justify-between gap-2 text-xs tabular-nums">
        <span>{point.timestamp}</span>
        <span className="font-medium text-sky-800 dark:text-sky-300">
          Strategy {number(point[field], drawdown)}
        </span>
        <span className="font-medium text-amber-800 dark:text-amber-300">
          Buy &amp; hold {number(comparison[field], drawdown)}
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
        <line
          x1={data.x(point)}
          x2={data.x(point)}
          y1="8"
          y2="188"
          stroke="currentColor"
          opacity=".55"
        />
      </svg>
      <input
        aria-label={`Inspect ${label.toLowerCase()}`}
        aria-valuetext={`${point.timestamp}, strategy ${point[field]}, benchmark ${comparison[field]}`}
        className="w-full accent-sky-700"
        type="range"
        min={0}
        max={results.strategy.points.length - 1}
        value={cursor}
        onChange={(event) => setCursor(Number(event.target.value))}
      />
      <div className="flex justify-between gap-2 text-xs text-zinc-500">
        <span>{results.strategy.points[0]!.timestamp.slice(0, 10)}</span>
        <span>{results.strategy.points.at(-1)!.timestamp.slice(0, 10)}</span>
      </div>
      {!drawdown && (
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

function Ledger({ results }: { results: Results }) {
  const [book, setBook] = useState<"strategy" | "benchmark">("strategy");
  const [table, setTable] = useState<keyof typeof tables>("fills");
  const [offset, setOffset] = useState(0);
  const portfolio: Portfolio = results[book];
  const count = portfolio[table].length;
  const rows =
    table === "fills"
      ? portfolio.fills
          .slice(offset, offset + 25)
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
        ? portfolio.trades
            .slice(offset, offset + 25)
            .map((t) => [
              portfolio.points[t.entry_bar]!.timestamp,
              portfolio.points[t.exit_bar]!.timestamp,
              number(t.pnl),
            ])
        : portfolio.warnings
            .slice(offset, offset + 25)
            .map((notice) => [
              portfolio.points[notice.bar]!.timestamp,
              notice.code.replaceAll("_", " "),
            ]);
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
            {key} ({portfolio[key].length})
          </Button>
        ))}
      </div>
      {count ? (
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
          {count > 25 && (
            <div className="mt-2 flex items-center gap-2 text-xs">
              <Button disabled={!offset} onClick={() => setOffset(offset - 25)}>
                Previous
              </Button>
              {offset + 1} to {offset + rows.length} of {count}
              <Button disabled={offset + 25 >= count} onClick={() => setOffset(offset + 25)}>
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
}: {
  project: string;
  id: string;
  scenario?: Scenario | undefined;
}) {
  const query = useResults(project, id, scenario);
  if (query.isPending) return <LoadingState label="Verifying results..." />;
  if (query.isError) return <ErrorState error={query.error} />;
  const results = query.data;
  const portfolio = results.strategy;
  const end = portfolio.points.at(-1)!;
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
        {portfolio.warnings.length} strategy warnings. Bar fills are estimates and assume liquidity.
        Gaps are not filled.
        {portfolio.points.length > 600 &&
          " Plots retain bucket extremes; use the sliders to inspect every bar."}
      </p>
      <div className="grid min-w-0 gap-4 xl:grid-cols-2">
        <Curve results={results} field="equity" />
        <Curve results={results} field="drawdown" />
      </div>
      <Ledger results={results} />
      <Performance results={results} />
    </div>
  );
}
