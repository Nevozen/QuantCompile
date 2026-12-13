import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import {
  pending,
  type Task,
  useActivity,
  useCancelAgent,
  useProviders,
  useReviewCandidate,
  useSession,
  useSessions,
  useStartAgent,
} from "../api/agents";
import type { Schemas } from "../api/client";
import { usePapers } from "../api/papers";
import { useSpecifications } from "../api/research";
import { useRuns } from "../api/runs";
import { AgentConnections } from "../components/AgentConnections";
import { ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, Select, TextInput } from "../components/ui";
import { formatDateTime } from "../lib/format";

const tasks: Record<Task, string> = {
  analysis: "Analyze sample paper",
  specification: "Draft sample specification",
  code: "Propose SMA code",
  diagnosis: "Diagnose an attempt",
  explanation: "Explain the comparison",
};

function OfflineTask({ project, select }: { project: string; select: (id: string) => void }) {
  const providers = useProviders();
  const papers = usePapers(project);
  const specs = useSpecifications(project);
  const runs = useRuns(project);
  const start = useStartAgent(project);
  const [task, setTask] = useState<Task>("analysis");
  const [selected, setSelected] = useState("");
  const examples =
    papers.data?.items.filter((p) => p.sha256 === providers.data?.example_sha256) ?? [];
  const options =
    task === "diagnosis" || task === "explanation"
      ? (runs.data?.items ?? [])
          .filter(
            ({ job }) =>
              job.state === "succeeded" || (task === "diagnosis" && job.state === "failed"),
          )
          .map(({ plan, job }) => ({
            id: job.id,
            name: `${plan.dataset.symbol} / ${job.state} / ${job.id.slice(0, 8)}`,
          }))
      : task === "code"
        ? (specs.data?.items ?? []).flatMap((spec) =>
            examples.some((paper) => paper.id === spec.paper_id)
              ? spec.revisions
                  .filter((rev) => rev.status === "approved")
                  .map((rev) => ({
                    id: rev.id,
                    name: `${spec.name} / r${rev.revision} / ${rev.id.slice(0, 8)}`,
                  }))
              : [],
          )
        : examples.map((paper) => ({ id: paper.id, name: paper.title }));
  const target = options.find((item) => item.id === selected) ?? options[0];
  const error = providers.error || papers.error || specs.error || runs.error;
  if (error) return <ErrorState error={error} />;
  if (providers.isPending || papers.isPending || specs.isPending || runs.isPending)
    return <LoadingState />;
  return (
    <Section title="Offline example">
      <div className="space-y-3">
        <p className="text-sm">
          A deterministic fixture, not a model. It knows the bundled SMA paper and can explain
          recorded attempts. No data leaves this device.
        </p>
        <Field label="Task">
          {(id) => (
            <Select
              id={id}
              value={task}
              onChange={(e) => {
                setTask(e.target.value as Task);
                setSelected("");
                start.reset();
              }}
            >
              {providers.data?.fixture_tasks.map((key) => (
                <option key={key} value={key}>
                  {tasks[key]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {target ? (
          <Field label="Source">
            {(id) => (
              <Select id={id} value={target.id} onChange={(e) => setSelected(e.target.value)}>
                {options.map(({ id, name }) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : (
          <p className="text-sm text-zinc-600 dark:text-zinc-400">
            {task === "code"
              ? "Approve the sample specification first."
              : task === "analysis" || task === "specification"
                ? "Open the example project to try this task."
                : "No matching attempt in the 25 most recent runs."}
          </p>
        )}
        {start.error && <ErrorState error={start.error} />}
        {!providers.data?.fixture_runtime_found && (
          <p role="status">Install Node.js 24 for this demo. Manual mode remains available.</p>
        )}
        <Button
          variant="primary"
          disabled={!target || start.isPending || !providers.data?.fixture_runtime_found}
          onClick={() =>
            target &&
            start.mutate({ task, target_id: target.id }, { onSuccess: ({ job }) => select(job.id) })
          }
        >
          Start offline task
        </Button>
      </div>
    </Section>
  );
}

function Candidate({ project, detail }: { project: string; detail: Schemas["AgentDetail"] }) {
  const { job, binding, candidate, review, content_sha256 } = detail;
  const [reviewer, setReviewer] = useState("");
  const decide = useReviewCandidate(project, job.id);
  const task = binding.task;
  const root = `/projects/${encodeURIComponent(project)}`;
  const attempt = task === "diagnosis" || task === "explanation";
  const source = attempt
    ? `backtests?run=${binding.target_id}`
    : task === "code"
      ? `strategies?revision=${binding.target_id}`
      : `papers/${binding.target_id}`;
  const editor =
    task === "specification"
      ? `specifications/${review?.artifact_id}`
      : task === "code"
        ? `${source}&strategy=${review?.artifact_id}`
        : `${source}?tab=analysis`;
  if (!candidate || !content_sha256) return null;
  const disabled = !reviewer.trim() || decide.isPending;
  function submit(decision: "stage" | "dismiss") {
    if (content_sha256) decide.mutate({ decision, reviewer: reviewer.trim(), content_sha256 });
  }
  return (
    <Section title={attempt ? "Interpretation, not engine output" : "Proposed draft"}>
      <div className="min-w-0 space-y-3 text-sm">
        <Link className="underline" to={`${root}/${source}`}>
          {attempt ? "Inspect engine evidence" : "Check source"}
        </Link>
        <p className="font-mono text-xs break-all text-zinc-500">
          Source SHA-256: {binding.target_sha256 ?? "No successful result"}
        </p>
        {candidate.blockers.length > 0 && (
          <p className="text-amber-800 dark:text-amber-300">
            Requires review:{" "}
            {[...new Set(candidate.blockers)].map((code) => code.replaceAll("_", " ")).join(", ")}.
          </p>
        )}
        {attempt ? (
          <p>{candidate.text}</p>
        ) : (
          <>
            <pre
              tabIndex={0}
              className="max-h-[46vh] overflow-auto rounded bg-zinc-100 p-3 text-xs dark:bg-zinc-800"
            >
              {candidate.text}
            </pre>
            <p className="font-mono text-xs break-all text-zinc-500">
              Proposal SHA-256: {content_sha256}
            </p>
            {review ? (
              <p role="status">
                {review.decision === "stage" ? (
                  <>
                    Staged by {review.actor}.{" "}
                    <Link className="underline" to={`${root}/${editor}`}>
                      Review saved draft
                    </Link>
                  </>
                ) : (
                  `Dismissed by ${review.actor}.`
                )}
              </p>
            ) : (
              <>
                <p>
                  Staging saves a new draft. It does not approve assumptions, approve code or run
                  Python.
                </p>
                <Field label="Reviewed by">
                  {(id) => (
                    <TextInput
                      id={id}
                      value={reviewer}
                      maxLength={200}
                      onChange={(e) => setReviewer(e.target.value)}
                    />
                  )}
                </Field>
                {decide.error && <ErrorState error={decide.error} />}
                <div className="flex flex-wrap gap-2">
                  <Button disabled={disabled} variant="primary" onClick={() => submit("stage")}>
                    Stage draft
                  </Button>
                  <Button disabled={disabled} onClick={() => submit("dismiss")}>
                    Dismiss
                  </Button>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </Section>
  );
}

function SessionView({ project, id }: { project: string; id: string }) {
  const detail = useSession(project, id);
  const cancel = useCancelAgent(project, id);
  const active = !!detail.data && pending(detail.data.job);
  const events = useActivity(project, id, active);
  if (detail.isPending) return <LoadingState />;
  if (detail.isError) return <ErrorState error={detail.error} />;
  const { job, binding } = detail.data;
  return (
    <div className="min-w-0 space-y-4">
      <Section title={`Session ${id.slice(0, 8)} / ${binding.provider} / ${job.state}`}>
        <ol aria-live="polite" className="space-y-1 text-sm">
          {events.data?.items.map((event) => (
            <li key={event.cursor}>
              <span className="mr-2 font-mono text-xs text-zinc-500">
                {event.created_at.slice(11, 19)} UTC
              </span>
              {event.message}
            </li>
          ))}
        </ol>
        {events.error && <ErrorState error={events.error} />}
        {active && (
          <Button
            className="mt-2"
            disabled={job.cancel_requested || cancel.isPending}
            onClick={() => cancel.mutate()}
          >
            Cancel task
          </Button>
        )}
        {cancel.error && <ErrorState error={cancel.error} />}
        {job.error_message && (
          <p role="alert" className="text-sm">
            {job.error_code}: {job.error_message}
          </p>
        )}
      </Section>
      <Candidate project={project} detail={detail.data} />
    </div>
  );
}

export function AgentsPage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const [offset, setOffset] = useState(0);
  const [connections, setConnections] = useState(false);
  const sessions = useSessions(projectId, offset);
  const items = sessions.data?.items ?? [];
  const current = params.get("session") ?? items[0]?.job.id;
  return (
    <>
      <PageHeader
        title="Agent review"
        description="Check proposals against the source before creating a revision."
        actions={
          <Button aria-expanded={connections} onClick={() => setConnections(!connections)}>
            {connections ? "Hide connections" : "External connections"}
          </Button>
        }
      />
      {connections && (
        <div className="mb-4">
          <AgentConnections key={projectId} project={projectId} />
        </div>
      )}
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
        {current ? (
          <SessionView key={current} project={projectId} id={current} />
        ) : (
          <Section title="Proposal inbox">
            <p className="text-sm">
              Start a task to see its activity and candidate here. Existing research stays
              unchanged.
            </p>
          </Section>
        )}
        <aside className="min-w-0 space-y-4">
          <OfflineTask
            key={projectId}
            project={projectId}
            select={(session) => {
              setOffset(0);
              setParams({ session });
            }}
          />
          <Section title="Session history">
            {sessions.isPending ? (
              <LoadingState />
            ) : sessions.error ? (
              <ErrorState error={sessions.error} />
            ) : (
              <nav aria-label="Session history" className="max-h-72 overflow-auto">
                {items.map(({ job, binding }) => (
                  <button
                    key={job.id}
                    type="button"
                    onClick={() => setParams({ session: job.id })}
                    aria-current={job.id === current ? "page" : undefined}
                    className="block w-full rounded-md p-2 text-left text-sm hover:bg-zinc-100 aria-[current=page]:bg-zinc-200 dark:hover:bg-zinc-800 dark:aria-[current=page]:bg-zinc-800"
                  >
                    {binding.provider} / {binding.task} / {job.state}
                    <span className="block text-xs text-zinc-500">
                      {formatDateTime(job.created_at)} / {job.id.slice(0, 8)}
                    </span>
                  </button>
                ))}
              </nav>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              <Button onClick={() => void sessions.refetch()}>Refresh</Button>
              {offset > 0 && <Button onClick={() => setOffset(offset - 25)}>Newer</Button>}
              {items.length === 25 && <Button onClick={() => setOffset(offset + 25)}>Older</Button>}
            </div>
          </Section>
        </aside>
      </div>
    </>
  );
}
