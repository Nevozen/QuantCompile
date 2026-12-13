import { type FormEvent, useState } from "react";

import type { Schemas } from "../api/client";
import { useImportDataset } from "../api/datasets";
import { ErrorState } from "./states";
import { Button, Field, Section, Select, TextInput } from "./ui";

type Declaration = Schemas["DatasetImport"];
const intervals: Declaration["timeframe"][] = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"];
const columns = ["timestamp", "open", "high", "low", "close", "volume"] as const;

export function DatasetForm({
  projectId,
  format,
  onClose,
  onImported,
}: {
  projectId: string;
  format: "csv" | "parquet";
  onClose: () => void;
  onImported: (id: string) => void;
}) {
  const upload = useImportDataset(projectId);
  const [file, setFile] = useState<File>();
  const [symbol, setSymbol] = useState<string>();
  const [timeframe, setTimeframe] = useState<string>();
  const parquet = format === "parquet";
  const label = parquet ? "Parquet" : "CSV";
  const limit = parquet ? 128 : 10;
  const tooLarge = !!file && file.size > limit * 1024 * 1024;
  const hints = parquet ? file?.name.replace(/\.parquet$/i, "").split("_") : undefined;
  const interval = intervals.find((value) => hints?.includes(value));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || tooLarge || upload.isPending) return;
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim();
    const declaration: Declaration = {
      ...(parquet && { source_format: format }),
      symbol: text("symbol"),
      venue: text("venue"),
      timezone: text("timezone"),
      timeframe: text("timeframe") as Declaration["timeframe"],
      timestamp_convention: text("convention") as Declaration["timestamp_convention"],
      source: text("source"),
      license: text("license"),
      columns: {
        timestamp: text("timestamp"),
        open: text("open"),
        high: text("high"),
        low: text("low"),
        close: text("close"),
        volume: text("volume"),
      },
    };
    upload.mutate({ file, declaration }, { onSuccess: ({ version }) => onImported(version.id) });
  }

  return (
    <Section title="Import OHLCV bars">
      <form onSubmit={submit}>
        <fieldset className="min-w-0 space-y-5" disabled={upload.isPending}>
          <Field
            label={`${label} file`}
            hint={
              parquet
                ? "Sorted UTC timestamps and numeric OHLCV. Up to 128 MiB and 3,000,000 bars."
                : "UTF-8, comma-separated. Up to 10 MiB and 100,000 bars."
            }
            error={tooLarge ? `Choose a ${label} file no larger than ${limit} MiB.` : undefined}
          >
            {(id, hint) => (
              <TextInput
                id={id}
                aria-describedby={hint}
                type="file"
                accept={parquet ? ".parquet,application/vnd.apache.parquet" : ".csv,text/csv"}
                aria-required
                onChange={(event) => setFile(event.target.files?.[0])}
              />
            )}
          </Field>
          {interval && (
            <p className="text-xs text-zinc-500">
              Check the symbol and timeframe suggested by the filename. Enter the actual trading
              venue and source.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Symbol">
              {(id) => (
                <TextInput
                  id={id}
                  name="symbol"
                  placeholder={parquet ? "BTCUSDT" : "SYN/USD"}
                  value={symbol ?? (interval && hints?.[0]) ?? ""}
                  onChange={(event) => setSymbol(event.target.value)}
                  maxLength={128}
                  required
                />
              )}
            </Field>
            <Field label="Venue">
              {(id) => (
                <TextInput id={id} name="venue" placeholder="synthetic" maxLength={128} required />
              )}
            </Field>
            <Field label="Timeframe">
              {(id) => (
                <Select
                  id={id}
                  name="timeframe"
                  value={timeframe ?? interval ?? "1d"}
                  onChange={(event) => setTimeframe(event.target.value)}
                >
                  {intervals.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </Select>
              )}
            </Field>
            <Field
              label="Time zone"
              hint={parquet ? "Parquet timestamps must be UTC." : "IANA name, e.g. Asia/Jakarta"}
            >
              {(id, hint) => (
                <TextInput
                  id={id}
                  aria-describedby={hint}
                  name="timezone"
                  readOnly={parquet}
                  defaultValue="UTC"
                  maxLength={128}
                  required
                />
              )}
            </Field>
            <Field
              label="Timestamps"
              hint={
                parquet
                  ? "A close is the exclusive end."
                  : "ISO 8601. A close is the exclusive end."
              }
            >
              {(id, hint) => (
                <Select id={id} aria-describedby={hint} name="convention">
                  <option value="bar_open">Bar open</option>
                  <option value="bar_close">Bar close</option>
                </Select>
              )}
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Source">
              {(id) => (
                <TextInput
                  id={id}
                  name="source"
                  placeholder="Provider or generator"
                  maxLength={500}
                  required
                />
              )}
            </Field>
            <Field label="License notes">
              {(id) => (
                <TextInput
                  id={id}
                  name="license"
                  placeholder="Terms or restrictions"
                  maxLength={500}
                  required
                />
              )}
            </Field>
          </div>
          <fieldset>
            <legend className="text-sm font-semibold">Column mapping</legend>
            <p className="my-2 text-sm text-zinc-500">
              Enter the exact column name for each field. Other columns are ignored.
            </p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
              {columns.map((key) => (
                <Field key={key} label={key[0]!.toUpperCase() + key.slice(1)}>
                  {(id) => (
                    <TextInput
                      id={id}
                      name={key}
                      defaultValue={parquet && key === "timestamp" ? "time" : key}
                      maxLength={128}
                      required
                    />
                  )}
                </Field>
              ))}
            </div>
          </fieldset>
          <p className="text-sm text-zinc-600 dark:text-zinc-400">
            Each import saves a new version and the original {label} locally.{" "}
            {parquet
              ? "Use ascending timestamps. Floating-point values are read as round-trip decimals."
              : "Bars are sorted by UTC open time."}{" "}
            Missing bars are reported, never filled.
          </p>
          {upload.error && <ErrorState error={upload.error} />}
          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Cancel</Button>
            <Button
              variant="primary"
              type="submit"
              disabled={!file || tooLarge || upload.isPending}
            >
              {upload.isPending ? `Validating ${label}...` : "Import dataset"}
            </Button>
          </div>
        </fieldset>
      </form>
    </Section>
  );
}
