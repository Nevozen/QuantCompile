import type { ReactNode } from "react";

import { useProviders } from "../api/agents";
import { useSettings } from "../api/queries";
import { useStrategyEnvironment } from "../api/strategies";
import { CodexCheck } from "../components/AgentConnections";
import { ErrorState, LoadingState } from "../components/states";
import { Button, PageHeader, Section } from "../components/ui";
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
  const runtime = useStrategyEnvironment();
  const providers = useProviders();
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
            <div className="space-y-2 text-sm">
              <p>
                Telemetry is {settings.data.telemetry}. Local files are not encrypted by
                QuantCompile. Protect your workspace, backups and private start-up link.
              </p>
              <p>
                Pairing an external client shares only the resources you select, but its provider
                may receive that material. Exported studies contain code, excerpts and derived
                prices even when you omit the dataset.
              </p>
              {import.meta.env.PROD && (
                <a
                  href="/third-party-notices.txt"
                  className="underline"
                  target="_blank"
                  rel="noreferrer"
                >
                  Third-party notices for this interface
                </a>
              )}
            </div>
          </Section>
          <Section title="Strategy isolation">
            <div className="space-y-2 text-sm">
              <p>
                Only the unchanged SMA example works without Docker. Custom Python requires Linux
                containers.
              </p>
              {runtime.isPending ? (
                <LoadingState label="Checking Docker..." />
              ) : runtime.isError ? (
                <ErrorState error={runtime.error} />
              ) : (
                <>
                  <p>{runtime.data.message}</p>
                  <code className="block break-all text-xs">docker pull {runtime.data.image}</code>
                </>
              )}
              <Button disabled={runtime.isFetching} onClick={() => void runtime.refetch()}>
                Check Docker
              </Button>
            </div>
          </Section>
          <Section title="AI providers">
            <p className="text-sm">
              The research workflow works in manual mode. Agent review includes a local fixture, not
              model inference. Embedded Codex and Claude authentication is unavailable.
            </p>
            {providers.data && (
              <p className="mt-2 text-sm">
                {providers.data.fixture_runtime_found
                  ? "Node runtime found. Try the offline tasks in the example project."
                  : "Install Node.js 24 for the offline adapter."}
              </p>
            )}
            {providers.error && <ErrorState error={providers.error} />}
            <Button
              className="mt-2"
              disabled={providers.isFetching}
              onClick={() => void providers.refetch()}
            >
              Check runtime
            </Button>
            <CodexCheck />
          </Section>
          <Section title="Import limits">
            <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
              <Row label="Largest PDF">{formatBytes(settings.data.limits.max_pdf_bytes)}</Row>
              <Row label="Most PDF pages">{settings.data.limits.max_pdf_pages}</Row>
              <Row label="Largest CSV">{formatBytes(settings.data.limits.max_csv_bytes)}</Row>
              <Row label="Most CSV bars">{settings.data.limits.max_csv_rows.toLocaleString()}</Row>
              <Row label="Largest Parquet">
                {formatBytes(settings.data.limits.max_parquet_bytes)}
              </Row>
              <Row label="Most Parquet bars">
                {settings.data.limits.max_parquet_rows.toLocaleString()}
              </Row>
            </dl>
          </Section>
        </div>
      )}
    </>
  );
}
