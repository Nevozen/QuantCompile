import { FileUp } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";

import type { Schemas } from "../api/client";
import { useDataset, useDatasets } from "../api/datasets";
import { DatasetForm } from "../components/DatasetForm";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, Select } from "../components/ui";
import { formatDateTime } from "../lib/format";

function Coverage({ report }: { report: Schemas["DatasetReport"] }) {
  const [limit, setLimit] = useState(10);
  return (
    <Section title="Coverage">
      <p className="mb-3 text-sm tabular-nums">
        <strong>{report.rows.toLocaleString()} bars</strong> from {report.first_timestamp} to{" "}
        {report.last_timestamp}
      </p>
      {report.missing_bars ? (
        <div className="rounded-md bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <p className="font-semibold">
            Missing bars: {report.missing_bars.toLocaleString()} / Gaps: {report.gaps.length}
          </p>
          <p>Intervals are continuous. Market closures also count as gaps.</p>
          <ul className="my-2 space-y-1 font-mono text-xs">
            {report.gaps.slice(0, limit).map((gap) => (
              <li key={gap.first_missing}>
                {gap.first_missing}: {gap.missing_bars} missing
              </li>
            ))}
          </ul>
          {report.gaps.length > limit && (
            <Button onClick={() => setLimit(limit + 10)}>Show more gaps</Button>
          )}
        </div>
      ) : (
        <p className="text-sm text-emerald-700 dark:text-emerald-400">
          No gaps between the first and last bar.
        </p>
      )}
      <div className="mt-4 overflow-x-auto">
        <table className="w-full text-right font-mono text-xs whitespace-nowrap tabular-nums">
          <caption className="mb-2 text-left font-sans text-sm text-zinc-500">
            Normalized preview (up to 5 bars)
          </caption>
          <thead>
            <tr className="text-zinc-500">
              {["Bar open (UTC)", "Open", "High", "Low", "Close", "Volume"].map((heading) => (
                <th key={heading} className="px-2 py-2 font-medium first:text-left">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {report.preview.map((bar) => (
              <tr key={bar.timestamp} className="border-t border-zinc-200 dark:border-zinc-800">
                {(["timestamp", "open", "high", "low", "close", "volume"] as const).map((field) => (
                  <td key={field} className="px-2 py-2 first:text-left">
                    {bar[field]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function Provenance({ version, report }: Schemas["DatasetDetail"]) {
  const input = version.declaration;
  const fields = [
    ["Version ID", version.id],
    ["Source", input.source],
    ["License notes", input.license],
    [
      "Input timestamps",
      `${input.timezone}, ${input.timestamp_convention === "bar_open" ? "bar open" : "bar close"}`,
    ],
    [
      "Source columns",
      Object.entries(input.columns)
        .map(([key, value]) => `${key}: ${value}`)
        .join(", "),
    ],
    ["Transformations", report.transformations.join(" / ")],
    ["Format", `Parquet v${report.format_version}, ${report.writer}, tzdata ${report.tzdata}`],
    [
      input.source_format === "parquet" ? "Source Parquet SHA-256" : "CSV SHA-256",
      version.csv_sha256,
    ],
    ["Normalized SHA-256", version.parquet_sha256],
    ["Report SHA-256", version.report_sha256],
  ] as const;
  return (
    <Section title="Provenance">
      <dl className="space-y-2 text-sm">
        {fields.map(([key, value]) => (
          <div key={key} className="grid gap-x-4 sm:grid-cols-[9rem_1fr]">
            <dt className="text-zinc-500">{key}</dt>
            <dd className={`wrap-anywhere ${key.endsWith("SHA-256") ? "font-mono text-xs" : ""}`}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

export function DatasetsPage() {
  const { projectId = "" } = useParams();
  const [importing, setImporting] = useState<"csv" | "parquet" | null>(null);
  const [selection, setSelection] = useState("");
  const versions = useDatasets(projectId);
  const items = versions.data?.items ?? [];
  const selected = items.find((item) => item.id === selection) ?? items[0];
  const detail = useDataset(projectId, selected?.id ?? "");

  return (
    <>
      <PageHeader
        title="Datasets"
        description="Local market data, stored as immutable Parquet versions."
        actions={
          !importing && (
            <>
              <Button onClick={() => setImporting("csv")}>
                <FileUp aria-hidden className="size-4" /> Import CSV
              </Button>
              <Button variant="primary" onClick={() => setImporting("parquet")}>
                <FileUp aria-hidden className="size-4" /> Import Parquet
              </Button>
            </>
          )
        }
      />
      {importing ? (
        <DatasetForm
          key={projectId}
          projectId={projectId}
          format={importing}
          onClose={() => setImporting(null)}
          onImported={(id) => {
            setSelection(id);
            setImporting(null);
          }}
        />
      ) : versions.isPending ? (
        <LoadingState label="Loading datasets..." />
      ) : versions.isError ? (
        <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />
      ) : !selected ? (
        <EmptyState title="No datasets yet">
          Import a CSV or Parquet file with timestamps, open, high, low, close and volume.
        </EmptyState>
      ) : (
        <div className="space-y-4">
          <Field label="Dataset version">
            {(id) => (
              <Select
                id={id}
                value={selected.id}
                onChange={(event) => setSelection(event.target.value)}
              >
                {items.map(({ id, declaration, created_at }) => (
                  <option key={id} value={id}>
                    {declaration.symbol} / {declaration.venue} / {declaration.timeframe} /{" "}
                    {formatDateTime(created_at)} / {id.slice(0, 8)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {detail.isPending ? (
            <LoadingState label="Loading report..." />
          ) : detail.isError ? (
            <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />
          ) : (
            <>
              <Coverage key={selected.id} report={detail.data.report} />
              <Provenance {...detail.data} />
            </>
          )}
        </div>
      )}
    </>
  );
}
