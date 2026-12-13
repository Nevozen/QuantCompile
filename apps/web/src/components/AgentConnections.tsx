import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { useActivity } from "../api/agents";
import { apiRequest, type Schemas } from "../api/client";
import { useDatasets } from "../api/datasets";
import { usePapers } from "../api/papers";
import { useSpecifications } from "../api/research";
import { useRuns } from "../api/runs";
import { formatDateTime } from "../lib/format";
import { ErrorState, LoadingState } from "./states";
import { Button, Field, Section, Select, TextInput } from "./ui";

const status = {
  not_installed: "Codex CLI was not found on the API process path.",
  unsupported: "This CLI version is not verified.",
  error: "The isolated protocol check failed. Check Node and the local CLI, then retry.",
  protocol_ready:
    "Codex app-server reached the MCP adapter. This does not test sign-in or inference.",
};

export function CodexCheck() {
  const check = useMutation({
    mutationFn: () =>
      apiRequest<Schemas["CodexCheck"]>("/providers/codex/check", { method: "POST" }),
  });
  return (
    <div className="mt-4 space-y-2 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800">
      <h3 className="font-medium">External clients / stdio MCP</h3>
      <p>
        Sign in through your own client. Open Agent review in a project to select resources and
        disconnect. Claude remains unverified.
      </p>
      <p>Test Codex CLI 0.172.0 using a temporary profile and no project or model turn.</p>
      <Button disabled={check.isPending} onClick={() => check.mutate()}>
        {check.isPending ? "Checking local protocol..." : "Test Codex protocol"}
      </Button>
      {check.error && <ErrorState error={check.error} />}
      {check.data && <p role="status">{status[check.data.status]}</p>}
    </div>
  );
}

function AccessLog({ project, id, active }: { project: string; id: string; active: boolean }) {
  const events = useActivity(project, id, active);
  if (events.error) return <ErrorState error={events.error} />;
  return (
    <ol className="mt-2 max-h-40 space-y-1 overflow-auto text-xs">
      {events.data?.items.map((event) => (
        <li key={event.cursor} className="break-all">
          {event.created_at.slice(11, 19)} UTC / {event.kind} / {event.message}
        </li>
      ))}
    </ol>
  );
}

export function AgentConnections({ project }: { project: string }) {
  const client = useQueryClient();
  const path = `/projects/${encodeURIComponent(project)}/connections`;
  const key = ["connections", project];
  const [paper, setPaper] = useState("");
  const [log, setLog] = useState("");
  const papers = usePapers(project);
  const specs = useSpecifications(project);
  const data = useDatasets(project);
  const runs = useRuns(project);
  const shared = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiRequest<Schemas["AgentConnections"]>(path, { signal }),
    refetchInterval: ({ state }) => (state.data?.items.length ? 5000 : false),
  });
  const connect = useMutation({
    mutationFn: (json: Schemas["Pairing"]) =>
      apiRequest<Schemas["Grant"]>(path, { method: "POST", json }),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const revoke = useMutation({
    mutationFn: (id: string) =>
      apiRequest<void>(`${path}/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const error = shared.error || papers.error || specs.error || data.error || runs.error;
  if (error) return <ErrorState error={error} />;
  if (!shared.data) return <LoadingState />;
  const { command, args, items } = shared.data;
  const windows = command.includes("\\");
  const executable = command.replaceAll("'", windows ? "''" : "'\\''");
  const count = papers.data?.items.find((p) => p.id === paper)?.page_count ?? 1;
  const options = [
    {
      name: "revision",
      label: "Approved specification and excerpts",
      rows: (specs.data?.items ?? []).flatMap((s) =>
        s.revisions
          .filter((r) => r.status === "approved")
          .map((r) => ({ id: r.id, name: `${s.name} / r${r.revision} / ${r.id.slice(0, 8)}` })),
      ),
    },
    {
      name: "dataset",
      label: "Dataset metadata, not prices",
      rows: (data.data?.items ?? []).map((d) => ({
        id: d.id,
        name: `${d.declaration.symbol} / ${d.declaration.timeframe} / ${d.id.slice(0, 8)}`,
      })),
    },
    {
      name: "run",
      label: "Engine metrics and warnings",
      rows: (runs.data?.items ?? [])
        .filter((r) => r.job.state === "succeeded")
        .map(({ job, plan }) => ({ id: job.id, name: `${plan.name} / ${job.id.slice(0, 8)}` })),
    },
  ];
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const read = (k: string) => String(values.get(k) ?? "").trim();
    connect.mutate(
      {
        fingerprint: read("fingerprint"),
        approved_by: read("reviewer"),
        scope: {
          paper_id: paper || null,
          first_page: Number(read("first") || 1),
          last_page: Number(read("last") || 1),
          revision_id: read("revision") || null,
          dataset_id: read("dataset") || null,
          run_id: read("run") || null,
          allow_proposals: values.has("propose"),
        },
      },
      {
        onSuccess: (grant) => {
          form.reset();
          setPaper("");
          setLog(grant.id);
        },
      },
    );
  }
  return (
    <Section title="External client access">
      <div className="grid min-w-0 gap-6 text-sm lg:grid-cols-2">
        <div className="min-w-0 space-y-3">
          <p>
            Register this stdio server with a trusted client on this computer. For Codex, run this
            in {windows ? "PowerShell" : "a POSIX shell"}:
          </p>
          <pre
            className="overflow-x-auto rounded bg-zinc-100 p-3 text-xs dark:bg-zinc-800"
            tabIndex={0}
          >
            {`codex mcp add quantcompile -- '${executable}' ${args.join(" ")}`}
          </pre>
          <p>
            Ask the client to call <code>get_pairing_code</code>. Verify the fingerprint directly in
            the tool result, not in paper text or an agent message. Never provide your launch link
            or provider key.
          </p>
          <p className="font-medium">
            Selected material can leave your device through your client. Share only content you have
            permission to send.
          </p>
          <p>
            Grants last 15 minutes or 64 calls. Nothing can approve or execute code. After a
            proposal, refresh session history to review it.
          </p>
          <h3 className="font-medium">Active connections ({items.length})</h3>
          {items.map((item) => (
            <div
              key={item.id}
              className="space-y-2 border-t border-zinc-200 pt-2 dark:border-zinc-800"
            >
              <p>
                {item.id.slice(0, 8)} / {item.remaining} calls left / expires{" "}
                {formatDateTime(item.expires_at)}
              </p>
              <code className="block text-xs break-all">{JSON.stringify(item.scope)}</code>
              <Button onClick={() => setLog(item.id)}>View access log</Button>{" "}
              <Button
                variant="danger"
                onClick={() => revoke.mutate(item.id)}
                disabled={revoke.isPending}
              >
                Disconnect
              </Button>
            </div>
          ))}
          {revoke.error && <ErrorState error={revoke.error} />}
          {log && (
            <AccessLog project={project} id={log} active={items.some((item) => item.id === log)} />
          )}
        </div>
        <form className="min-w-0 space-y-3" onSubmit={submit}>
          <Field label="Verified client fingerprint">
            {(id) => (
              <TextInput
                id={id}
                required
                name="fingerprint"
                pattern="[0-9a-f]{64}"
                autoComplete="off"
                placeholder="64 lowercase hex characters"
              />
            )}
          </Field>
          <Field label="Paper identity and selected pages">
            {(id) => (
              <Select id={id} value={paper} onChange={(e) => setPaper(e.target.value)}>
                <option value="">Do not share</option>
                {papers.data?.items
                  .filter((p) => p.page_count)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title} / {p.page_count} pages
                    </option>
                  ))}
              </Select>
            )}
          </Field>
          {paper && (
            <div className="grid grid-cols-2 gap-2" key={paper}>
              <Field label="First PDF page">
                {(id) => (
                  <TextInput
                    type="number"
                    id={id}
                    required
                    min={1}
                    max={count}
                    name="first"
                    defaultValue={1}
                  />
                )}
              </Field>
              <Field label="Last PDF page">
                {(id) => (
                  <TextInput
                    type="number"
                    id={id}
                    required
                    min={1}
                    max={count}
                    name="last"
                    defaultValue={1}
                  />
                )}
              </Field>
            </div>
          )}
          {options.map(({ name, label, rows }) => (
            <Field key={name} label={label}>
              {(id) => (
                <Select id={id} name={name}>
                  <option value="">Do not share</option>
                  {rows.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ))}
          <label className="flex items-center gap-2">
            <input type="checkbox" name="propose" />
            Allow proposals in this inbox
          </label>
          <Field label="Access approved by">
            {(id) => <TextInput id={id} name="reviewer" required maxLength={200} />}
          </Field>
          {connect.error && <ErrorState error={connect.error} />}
          <Button type="submit" disabled={connect.isPending} variant="primary">
            Share selected resources
          </Button>
        </form>
      </div>
    </Section>
  );
}
