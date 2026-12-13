import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect } from "vitest";

import { json, mockApi, renderApp } from "../test/render";

const project = { id: "p", name: "Fixture" };
const path = "/api/v1/projects/p";
const start = "2020-01-01T00:00:00Z";
const end = "2021-12-31T00:00:00Z";
const dataset = { symbol: "SYN/USD", venue: "synthetic", timeframe: "1d" };
const plan = {
  start,
  end,
  dataset,
  project_id: "p",
  name: "Crossing",
  strategy_version: 1,
  runtime: "builtin_sma",
  execution: { initial_cash: "1234", fee_bps: "10", slippage_bps: "5", warmup_bars: 50 },
  split: "full_window",
  overrides: [],
  assumptions: [],
};
const run = {
  job: { id: "run-1", state: "running", created_at: start, milestone: "Computing portfolios" },
  plan,
  manifest: null,
};
const digest = "c".repeat(64);

it("shows failed and rejected trials without treating them as measured holdouts", async () => {
  const user = userEvent.setup();
  const trial = {
    ...run,
    job: { ...run.job, state: "failed", error_code: "missing_bar", error_message: "Gap at 5" },
    protocol: {
      experiment: { hypothesis: "Test the risk budget", holdout_start: "2021-01-01T00:00:00Z" },
      development_bars: 366,
      holdout_bars: 365,
      prior_exposure: true,
      grid: [],
      prefixes: [366],
    },
  };
  const rejected = {
    ...trial,
    job: { ...run.job, id: "run-2", state: "cancelled", milestone: "rejected" },
  };
  const calls = mockApi({
    [`GET ${path}`]: () => json(project),
    [`GET ${path}/runs`]: () => json({ items: [trial, rejected], total: 2 }),
    [`GET ${path}/runs/run-1`]: () => json(trial),
    [`GET ${path}/runs/run-2`]: () => json(rejected),
  });
  renderApp("/projects/p/experiments");
  await user.click(await screen.findByRole("button", { name: "Set run-1 as A" }));
  await user.click(screen.getByRole("button", { name: "Set run-2 as B" }));
  expect(await screen.findByText(/At least one attempt has no completed holdout/)).toBeVisible();
  expect(screen.getByText("missing_bar: Gap at 5")).toBeVisible();
  expect(screen.getAllByText(/Exploratory only/)).toHaveLength(2);
  expect(screen.getByRole("heading", { name: "run-2 / rejected" })).toBeVisible();
  expect(calls.some((req) => req.url.includes("/validation"))).toBe(false);
});

it("sends the reviewed request only after approval and cancels without loading results", async () => {
  const user = userEvent.setup();
  let cancelled = false;
  const calls = mockApi({
    [`GET ${path}`]: () => json(project),
    [`GET ${path}/specifications`]: () =>
      json({
        items: [
          {
            name: "SMA",
            paper_id: "pdf",
            approved_revision: 2,
            revisions: [{ id: "r", status: "approved" }],
          },
        ],
      }),
    [`GET ${path}/strategies`]: () =>
      json({
        items: [
          {
            id: "s",
            status: "approved",
            runtime: "builtin_sma",
            version: 1,
            specification_revision_id: "r",
          },
        ],
      }),
    [`GET ${path}/datasets`]: () =>
      json({ items: [{ id: "d", declaration: dataset, created_at: start }] }),
    [`GET ${path}/datasets/d`]: () =>
      json({ report: { rows: 731, first_timestamp: start, last_timestamp: end, missing_bars: 0 } }),
    "GET /api/v1/strategy-environment": () => json({ docker_ready: false }),
    [`GET ${path}/runs`]: () => json({ items: [], total: 0 }),
    [`POST ${path}/runs/preview`]: () =>
      json({ review: { approval_id: "ticket", expires_at: end, plan }, content_sha256: digest }),
    [`POST ${path}/runs`]: () => json(run, 202),
    [`GET ${path}/runs/run-1`]: () =>
      json(cancelled ? { ...run, job: { ...run.job, state: "cancelled" } } : run),
    "POST /api/v1/jobs/run-1/cancel": () => {
      cancelled = true;
      return json({});
    },
  });
  renderApp("/projects/p/backtests");
  const input = await screen.findByLabelText("Starting cash");
  await user.clear(input);
  await user.type(input, "1234");
  await user.click(screen.getByRole("button", { name: "Review inputs" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(`SHA-256 ${digest}`)).toBeInTheDocument();
  const submission = () => calls.find((r) => r.method === "POST" && r.url.endsWith("/runs"));
  expect(submission()).toBeUndefined();
  await user.clear(within(dialog).getByLabelText("Approved by"));
  await user.type(within(dialog).getByLabelText("Approved by"), "Test");
  await user.click(within(dialog).getByRole("button", { name: "Approve" }));
  expect(await screen.findByText("Computing portfolios")).toBeInTheDocument();
  await expect(submission()!.json()).resolves.toMatchObject({
    approved_by: "Test",
    approval_id: "ticket",
    content_sha256: digest,
    request: { initial_cash: "1234", dataset_id: "d", strategy_id: "s" },
  });
  await user.click(screen.getByRole("button", { name: "Cancel run" }));
  await waitFor(() => expect(screen.getByText(/Backtest run-1 \/ cancelled/)).toBeInTheDocument());
  expect(calls.some((r) => r.url.endsWith("/results"))).toBe(false);
});

it("distinguishes engine metrics, undefined ratios and an open position from closed trades", async () => {
  const points = [
    { timestamp: start, position: "0", cash: "1000", equity: "1000", drawdown: "0" },
    { timestamp: end, position: "10", cash: "0", equity: "950", drawdown: "0.05" },
  ];
  const portfolio = {
    points,
    metrics: {
      total_return: { value: "-0.05" },
      max_drawdown: { value: "0.05" },
      win_rate: { value: null, reason: "no_closed_trades" },
    },
    fills: [],
    trades: [],
    warnings: [{ code: "open_position_at_end", bar: 1 }],
  };
  mockApi({
    [`GET ${path}`]: () => json(project),
    [`GET ${path}/runs`]: () => json({ items: [], total: 0 }),
    [`GET ${path}/runs/run-1`]: () =>
      json({
        ...run,
        job: { ...run.job, state: "succeeded" },
        manifest: { bars: 2, run_id: "run-1", results_sha256: digest },
      }),
    [`GET ${path}/runs/run-1/results`]: () =>
      json({ strategy: portfolio, benchmark: portfolio, excess_total_return: "0" }),
  });
  renderApp("/projects/p/backtests?run=run-1");
  expect(await screen.findByText(/Open position at end: 10 units/)).toBeInTheDocument();
  expect(screen.getAllByText("Undefined (no closed trades)")).toHaveLength(2);
  expect(screen.getByRole("img", { name: /Equity at close/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "warnings (1)" }));
  expect(screen.getByText("open position at end")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Export research package"));
  const download = screen.getByRole("button", { name: "Download research ZIP" });
  const include = screen.getByLabelText("Include all normalized OHLCV bars");
  expect(include).not.toBeChecked();
  await userEvent.click(include);
  expect(download).toBeDisabled();
  const rights = screen.getByLabelText("I have permission to redistribute this dataset");
  await userEvent.click(rights);
  expect(download).toBeEnabled();
  await userEvent.click(include);
  await userEvent.click(include);
  expect(download).toBeDisabled();
});
