import type { ReactNode } from "react";

import { useSettings } from "../api/queries";
import { ErrorState, LoadingState } from "../components/states";
import { PageHeader, Section } from "../components/ui";
import { formatBytes } from "../lib/format";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-zinc-500">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </>
  );
}

export function SettingsPage() {
  const settings = useSettings();
  return (
    <>
      <PageHeader title="Settings" description="Local storage, privacy and capabilities." />
      {settings.isPending ? (
        <LoadingState />
      ) : settings.isError ? (
        <ErrorState error={settings.error} onRetry={() => void settings.refetch()} />
      ) : (
        <div className="grid max-w-3xl gap-4">
          <Section title="Storage">
            <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
              <Row label="Data directory">
                <code className="font-mono text-xs">{settings.data.data_dir}</code>
              </Row>
              <Row label="Database">
                <code className="font-mono text-xs">{settings.data.database_path}</code>
              </Row>
              <Row label="Schema revision">{settings.data.schema_revision ?? "none"}</Row>
              <Row label="Version">{settings.data.version}</Row>
            </dl>
          </Section>
          <Section title="Privacy">
            <p className="text-sm">
              Telemetry is {settings.data.telemetry}. Papers, specifications and other project data
              stay in the data directory on this computer.
            </p>
          </Section>
          <Section title="AI providers">
            <p className="text-sm">
              No AI provider connections are available in this version. Every feature works in
              manual mode.
            </p>
          </Section>
          <Section title="Import limits">
            <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
              <Row label="Largest PDF">{formatBytes(settings.data.limits.max_pdf_bytes)}</Row>
              <Row label="Most PDF pages">{settings.data.limits.max_pdf_pages}</Row>
              <Row label="Largest CSV">{formatBytes(settings.data.limits.max_csv_bytes)}</Row>
              <Row label="Most CSV bars">{settings.data.limits.max_csv_rows.toLocaleString()}</Row>
            </dl>
          </Section>
        </div>
      )}
    </>
  );
}
