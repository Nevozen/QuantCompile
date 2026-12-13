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
  onClose,
  onImported,
}: {
  projectId: string;
  onClose: () => void;
  onImported: (id: string) => void;
}) {
  const upload = useImportDataset(projectId);
  const [file, setFile] = useState<File>();
  const tooLarge = !!file && file.size > 10 * 1024 * 1024;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || tooLarge || upload.isPending) return;
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim();
    const declaration: Declaration = {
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
            label="CSV file"
            hint="UTF-8, comma-separated. Up to 10 MiB and 100,000 bars."
            error={tooLarge ? "Choose a CSV no larger than 10 MiB." : undefined}
          >
            {(id, hint) => (
              <TextInput
                id={id}
                aria-describedby={hint}
                type="file"
                accept=".csv,text/csv"
                aria-required
                onChange={(event) => setFile(event.target.files?.[0])}
              />
            )}
          </Field>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Symbol">
              {(id) => (
                <TextInput id={id} name="symbol" placeholder="SYN/USD" maxLength={128} required />
              )}
            </Field>
            <Field label="Venue">
              {(id) => (
                <TextInput id={id} name="venue" placeholder="synthetic" maxLength={128} required />
              )}
            </Field>
            <Field label="Timeframe">
              {(id) => (
                <Select id={id} name="timeframe" defaultValue="1d">
                  {intervals.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Time zone" hint="IANA name, e.g. Asia/Jakarta">
              {(id, hint) => (
                <TextInput
                  id={id}
                  aria-describedby={hint}
                  name="timezone"
                  defaultValue="UTC"
                  maxLength={128}
                  required
                />
              )}
            </Field>
            <Field label="Timestamps" hint="ISO 8601. A close is the exclusive end.">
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
              Enter the exact CSV header for each field. Other columns are ignored.
            </p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
              {columns.map((key) => (
                <Field key={key} label={key[0]!.toUpperCase() + key.slice(1)}>
                  {(id) => (
                    <TextInput id={id} name={key} defaultValue={key} maxLength={128} required />
                  )}
                </Field>
              ))}
            </div>
          </fieldset>
          <p className="text-sm text-zinc-600 dark:text-zinc-400">
            Each import saves a new version and the original CSV locally. Bars are sorted by UTC
            open time. Missing bars are reported, never filled.
          </p>
          {upload.error && <ErrorState error={upload.error} />}
          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Cancel</Button>
            <Button
              variant="primary"
              type="submit"
              disabled={!file || tooLarge || upload.isPending}
            >
              {upload.isPending ? "Validating CSV..." : "Import dataset"}
            </Button>
          </div>
        </fieldset>
      </form>
    </Section>
  );
}
