import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import type { Schemas } from "../api/client";
import { json, mockApi, renderApp } from "../test/render";

const declaration: Schemas["DatasetImport"] = {
  symbol: "SYN/USD",
  venue: "synthetic",
  source: "fixture",
  license: "MIT",
  timezone: "UTC",
  timeframe: "1h",
  timestamp_convention: "bar_close",
  columns: {
    timestamp: "time",
    open: "open",
    high: "high",
    low: "low",
    close: "close",
    volume: "volume",
  },
};

const detail: Schemas["DatasetDetail"] = {
  version: {
    id: "version1",
    project_id: "p1",
    created_at: "2026-12-13T00:00:00Z",
    csv_sha256: "a".repeat(64),
    parquet_sha256: "b".repeat(64),
    report_sha256: "c".repeat(64),
    declaration,
  },
  report: {
    format_version: 1,
    writer: "pyarrow 26.0.1",
    tzdata: "2026.6",
    transformations: ["Subtract 1h from bar closes"],
    rows: 2,
    first_timestamp: "2024-01-01T00:00:00Z",
    last_timestamp: "2024-01-01T03:00:00Z",
    missing_bars: 2,
    gaps: [{ first_missing: "2024-01-01T01:00:00Z", missing_bars: 2 }],
    preview: [
      {
        timestamp: "2024-01-01T00:00:00Z",
        open: "1.000000000000000001",
        high: "3",
        low: "1",
        close: "2",
        volume: "5",
      },
      {
        timestamp: "2024-01-01T03:00:00Z",
        open: "2",
        high: "3",
        low: "1",
        close: "2",
        volume: "7",
      },
    ],
  },
};

it("keeps the mapping after a rejection and shows the imported version and gaps", async () => {
  const user = userEvent.setup();
  let attempts = 0;
  mockApi({
    "GET /api/v1/projects/p1": () => json({ name: "Study" }),
    "GET /api/v1/projects/p1/datasets": () =>
      json({ items: attempts === 2 ? [detail.version] : [] }),
    "GET /api/v1/projects/p1/datasets/version1": () => json(detail),
    "POST /api/v1/projects/p1/datasets": () => {
      attempts++;
      return attempts === 1
        ? json(
            {
              error: {
                code: "invalid_mapping",
                message: "No matching CSV column for timestamp.",
                details: {},
                request_id: "r",
              },
            },
            422,
          )
        : json(detail, 201);
    },
  });
  renderApp("/projects/p1/datasets");
  await screen.findByText("No datasets yet");
  await user.click(screen.getByRole("button", { name: "Import CSV" }));
  expect(screen.getByRole("button", { name: "Import dataset" })).toBeDisabled();
  const file = new File(["time,open,high,low,close,volume"], "prices.csv", { type: "text/csv" });
  await user.upload(screen.getByLabelText("CSV file"), file);
  await user.type(screen.getByLabelText("Symbol"), "SYN/USD");
  await user.type(screen.getByLabelText("Venue"), "synthetic");
  await user.type(screen.getByLabelText("Source"), "fixture");
  await user.type(screen.getByLabelText("License notes"), "MIT");
  await user.selectOptions(screen.getByLabelText("Timeframe"), "1h");
  await user.selectOptions(screen.getByLabelText("Timestamps"), "bar_close");
  const submit = screen.getByRole("button", { name: "Import dataset" });
  await user.click(submit);
  expect(await screen.findByRole("alert")).toHaveTextContent("No matching CSV column");
  await user.clear(screen.getByLabelText("Timestamp"));
  await user.type(screen.getByLabelText("Timestamp"), "time");
  await user.click(submit);
  expect(await screen.findByText("Missing bars: 2 / Gaps: 1")).toBeInTheDocument();
  expect(screen.getByText("2024-01-01T01:00:00Z: 2 missing")).toBeInTheDocument();
  expect(screen.getByText("1.000000000000000001")).toBeInTheDocument();
  expect(screen.getByText(detail.version.parquet_sha256)).toBeInTheDocument();
  const post = vi.mocked(fetch).mock.calls.findLast(([, init]) => init?.method === "POST");
  const form = post?.[1]?.body as FormData;
  expect(JSON.parse(String(form.get("declaration")))).toEqual({
    ...declaration,
    source_format: "csv",
  });
  expect(
    vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith("/datasets/version1")),
  ).toBe(false);
  expect((form.get("file") as File).name).toBe("prices.csv");
});

it("accepts a large Parquet source and suggests its editable one-minute mapping", async () => {
  const user = userEvent.setup();
  mockApi({
    "GET /api/v1/projects/p1": () => json({ name: "Study" }),
    "GET /api/v1/projects/p1/datasets": () => json({ items: [] }),
    "POST /api/v1/projects/p1/datasets": () =>
      json({ error: { code: "invalid_ohlc", message: "Check price bounds." } }, 422),
  });
  renderApp("/projects/p1/datasets");
  await user.click(await screen.findByRole("button", { name: "Import Parquet" }));
  const file = new File(["PAR1"], "TEST_crypto_1m_2024-01-01.parquet");
  Object.defineProperty(file, "size", { value: 104 * 1024 * 1024 });
  await user.upload(screen.getByLabelText("Parquet file"), file);
  expect(screen.getByLabelText("Symbol")).toHaveValue("TEST");
  expect(screen.getByLabelText("Timeframe")).toHaveValue("1m");
  expect(screen.getByLabelText("Time zone")).toHaveAttribute("readonly");
  expect(screen.getByLabelText("Timestamp")).toHaveValue("time");
  await user.type(screen.getByLabelText("Venue"), "spot");
  await user.type(screen.getByLabelText("Source"), "local");
  await user.type(screen.getByLabelText("License notes"), "private");
  await user.click(screen.getByRole("button", { name: "Import dataset" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Check price bounds.");
  const post = vi.mocked(fetch).mock.calls.findLast(([, init]) => init?.method === "POST");
  const form = post?.[1]?.body as FormData;
  expect(JSON.parse(String(form.get("declaration")))).toMatchObject({
    source_format: "parquet",
    timeframe: "1m",
    columns: { timestamp: "time" },
  });
});
