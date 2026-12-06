import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { Analysis, Paper } from "../api/client";
import {
  useAnalyses,
  useAnalysis,
  useAnalysisTemplate,
  useApproveAnalysis,
  useSaveAnalysis,
} from "../api/research";
import {
  type AnalysisDocument,
  type Confidence,
  type Evidence,
  type Finding,
  type FindingKey,
  type FindingStatus,
  findingKeys,
  findingLabels,
  type FlagKind,
  flagLabels,
  statusLabels,
} from "../lib/analysis";
import { formatDateTime } from "../lib/format";
import { ApprovalDialog } from "./ApprovalDialog";
import { IssueList, RevisionStatus } from "./IssueList";
import { ErrorState, LoadingState } from "./states";
import { Button, Section, TextArea, TextInput } from "./ui";

const selectClass =
  "rounded-md border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-900";

function EvidenceRow({
  evidence,
  onChange,
  onRemove,
  label,
}: {
  evidence: Evidence;
  onChange: (evidence: Evidence) => void;
  onRemove: () => void;
  label: string;
}) {
  return (
    <fieldset className="grid gap-2 rounded-md border border-zinc-200 p-2 sm:grid-cols-[5rem_6rem_1fr_7rem_auto] dark:border-zinc-800">
      <legend className="sr-only">{label}</legend>
      <TextInput
        aria-label={`${label}: PDF page`}
        type="number"
        min={1}
        value={evidence.page}
        onChange={(event) => onChange({ ...evidence, page: Number(event.target.value) })}
      />
      <TextInput
        aria-label={`${label}: printed page label`}
        placeholder="label"
        value={evidence.page_label ?? ""}
        onChange={(event) => {
          const { page_label: _unused, ...rest } = evidence;
          onChange(event.target.value ? { ...rest, page_label: event.target.value } : rest);
        }}
      />
      <TextInput
        aria-label={`${label}: excerpt`}
        placeholder="Verbatim excerpt from the page"
        value={evidence.excerpt}
        maxLength={500}
        onChange={(event) => onChange({ ...evidence, excerpt: event.target.value })}
      />
      <select
        aria-label={`${label}: confidence`}
        className={selectClass}
        value={evidence.confidence}
        onChange={(event) =>
          onChange({ ...evidence, confidence: event.target.value as Confidence })
        }
      >
        <option value="high">High</option>
        <option value="medium">Medium</option>
        <option value="low">Low</option>
      </select>
      <Button variant="ghost" aria-label={`Remove ${label}`} onClick={onRemove}>
        <Trash2 aria-hidden className="size-4" />
      </Button>
    </fieldset>
  );
}

function FindingEditor({
  name,
  finding,
  onChange,
}: {
  name: FindingKey;
  finding: Finding;
  onChange: (finding: Finding) => void;
}) {
  const label = findingLabels[name];
  const setEvidence = (evidence: Evidence[]) => onChange({ ...finding, evidence });
  return (
    <div className="space-y-2 border-t border-zinc-200 pt-3 first:border-t-0 first:pt-0 dark:border-zinc-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">{label}</h3>
        <select
          aria-label={`${label}: status`}
          className={selectClass}
          value={finding.status}
          onChange={(event) => {
            const status = event.target.value as FindingStatus;
            onChange({
              ...finding,
              status,
              evidence: status === "unknown" ? [] : finding.evidence,
            });
          }}
        >
          {(Object.keys(statusLabels) as FindingStatus[]).map((status) => (
            <option key={status} value={status}>
              {statusLabels[status]}
            </option>
          ))}
        </select>
      </div>
      <TextArea
        aria-label={`${label}: text`}
        value={finding.text}
        maxLength={4000}
        placeholder={finding.status === "unknown" ? "Optional note on why it is unknown" : ""}
        onChange={(event) => onChange({ ...finding, text: event.target.value })}
      />
      {finding.evidence.map((item, index) => (
        <EvidenceRow
          key={index}
          label={`${label} evidence ${index + 1}`}
          evidence={item}
          onChange={(changed) =>
            setEvidence(finding.evidence.map((old, i) => (i === index ? changed : old)))
          }
          onRemove={() => setEvidence(finding.evidence.filter((_, i) => i !== index))}
        />
      ))}
      {finding.status !== "unknown" ? (
        <Button
          variant="ghost"
          onClick={() =>
            setEvidence([...finding.evidence, { page: 1, excerpt: "", confidence: "high" }])
          }
        >
          <Plus aria-hidden className="size-4" />
          Add evidence for {label.toLowerCase()}
        </Button>
      ) : null}
    </div>
  );
}

function Editor({
  paper,
  initial,
  saved,
  latestRevision,
}: {
  paper: Paper;
  initial: AnalysisDocument;
  saved: Analysis | null;
  latestRevision: number | null;
}) {
  const [doc, setDoc] = useState<AnalysisDocument>(initial);
  const [dirty, setDirty] = useState(false);
  const [approving, setApproving] = useState(false);
  const save = useSaveAnalysis(paper.id);
  const approve = useApproveAnalysis(paper.id);

  const update = (next: AnalysisDocument) => {
    setDoc(next);
    setDirty(true);
  };
  const setBibliography = (changes: Partial<AnalysisDocument["bibliography"]>) =>
    update({ ...doc, bibliography: { ...doc.bibliography, ...changes } });

  const canApprove =
    saved !== null && !dirty && saved.status === "draft" && saved.issues.length === 0;

  return (
    <div className="space-y-4">
      <Section title="Bibliography">
        <div className="grid gap-3 sm:grid-cols-2">
          <TextInput
            aria-label="Title"
            value={doc.bibliography.title}
            onChange={(event) => setBibliography({ title: event.target.value })}
          />
          <TextInput
            aria-label="Authors"
            placeholder="Authors, separated by semicolons"
            value={doc.bibliography.authors.join("; ")}
            onChange={(event) =>
              setBibliography({
                authors: event.target.value
                  .split(";")
                  .map((author) => author.trim())
                  .filter(Boolean),
              })
            }
          />
          <TextInput
            aria-label="Year"
            type="number"
            placeholder="Year"
            value={doc.bibliography.year ?? ""}
            onChange={(event) =>
              setBibliography({ year: event.target.value ? Number(event.target.value) : null })
            }
          />
          <TextInput
            aria-label="Venue"
            placeholder="Journal, conference or working-paper series"
            value={doc.bibliography.venue}
            onChange={(event) => setBibliography({ venue: event.target.value })}
          />
          <TextInput
            aria-label="Identifier"
            placeholder="DOI, arXiv ID or URL"
            value={doc.bibliography.identifier}
            onChange={(event) => setBibliography({ identifier: event.target.value })}
          />
        </div>
      </Section>
      <Section title="Findings">
        <p className="mb-3 text-xs text-zinc-500">
          Mark each finding as stated in the paper (cite page evidence), inferred, a user assumption
          or unknown. Never fill a gap with an invented value: leave it unknown.
        </p>
        <div className="space-y-3">
          {findingKeys.map((key) => (
            <FindingEditor
              key={key}
              name={key}
              finding={doc.findings[key]}
              onChange={(finding) =>
                update({ ...doc, findings: { ...doc.findings, [key]: finding } })
              }
            />
          ))}
        </div>
      </Section>
      <Section title="Flags and open questions">
        <div className="space-y-2">
          {doc.flags.map((flag, index) => (
            <div key={index} className="flex gap-2">
              <select
                aria-label={`Flag ${index + 1}: kind`}
                className={selectClass}
                value={flag.kind}
                onChange={(event) =>
                  update({
                    ...doc,
                    flags: doc.flags.map((old, i) =>
                      i === index ? { ...old, kind: event.target.value as FlagKind } : old,
                    ),
                  })
                }
              >
                {(Object.keys(flagLabels) as FlagKind[]).map((kind) => (
                  <option key={kind} value={kind}>
                    {flagLabels[kind]}
                  </option>
                ))}
              </select>
              <TextInput
                aria-label={`Flag ${index + 1}: description`}
                value={flag.description}
                onChange={(event) =>
                  update({
                    ...doc,
                    flags: doc.flags.map((old, i) =>
                      i === index ? { ...old, description: event.target.value } : old,
                    ),
                  })
                }
              />
              <Button
                variant="ghost"
                aria-label={`Remove flag ${index + 1}`}
                onClick={() => update({ ...doc, flags: doc.flags.filter((_, i) => i !== index) })}
              >
                <Trash2 aria-hidden className="size-4" />
              </Button>
            </div>
          ))}
          <Button
            variant="ghost"
            onClick={() =>
              update({
                ...doc,
                flags: [...doc.flags, { kind: "missing_input", description: "", evidence: [] }],
              })
            }
          >
            <Plus aria-hidden className="size-4" />
            Add flag
          </Button>
          <TextArea
            aria-label="Open questions"
            placeholder="One open question per line"
            value={doc.open_questions.join("\n")}
            onChange={(event) =>
              update({
                ...doc,
                open_questions: event.target.value
                  .split("\n")
                  .map((line) => line.trim())
                  .filter(Boolean),
              })
            }
          />
        </div>
      </Section>
      <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-zinc-200 bg-zinc-50/95 py-3 dark:border-zinc-800 dark:bg-zinc-950/95">
        <Button
          variant="primary"
          disabled={save.isPending || (!dirty && saved !== null)}
          onClick={() =>
            save.mutate(
              { content: doc, base_revision: latestRevision },
              { onSuccess: () => setDirty(false) },
            )
          }
        >
          {save.isPending ? "Saving…" : `Save as revision ${(latestRevision ?? 0) + 1}`}
        </Button>
        <Button disabled={!canApprove} onClick={() => setApproving(true)}>
          Approve revision {saved?.revision ?? ""}
        </Button>
        {dirty ? <span className="text-xs text-zinc-500">Unsaved changes</span> : null}
        {save.error ? <ErrorState error={save.error} /> : null}
      </div>
      {approving && saved ? (
        <ApprovalDialog
          title={`Approve analysis revision ${saved.revision}`}
          contentSha256={saved.content_sha256}
          pending={approve.isPending}
          error={approve.error}
          onClose={() => setApproving(false)}
          onApprove={(approvedBy) =>
            approve.mutate(
              {
                analysisId: saved.id,
                content_sha256: saved.content_sha256,
                approved_by: approvedBy,
              },
              { onSuccess: () => setApproving(false) },
            )
          }
        />
      ) : null}
    </div>
  );
}

export function AnalysisPanel({ paper }: { paper: Paper }) {
  const analyses = useAnalyses(paper.id);
  const latest = analyses.data?.items[0] ?? null;
  const current = useAnalysis(latest?.id ?? null);
  const template = useAnalysisTemplate(paper.id, analyses.isSuccess && latest === null);

  if (analyses.isPending || (latest && current.isPending) || (!latest && template.isPending)) {
    return <LoadingState label="Loading analysis…" />;
  }
  const error = analyses.error ?? current.error ?? template.error;
  if (error) return <ErrorState error={error} />;
  const saved = latest ? (current.data ?? null) : null;
  const initial = (saved?.content ?? template.data?.content) as AnalysisDocument;

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_18rem]">
      <Editor
        key={saved?.id ?? "template"}
        paper={paper}
        initial={initial}
        saved={saved}
        latestRevision={latest?.revision ?? null}
      />
      <aside className="space-y-4">
        <Section title="Review">
          {saved ? (
            <div className="space-y-3">
              <p className="flex items-center gap-2 text-sm">
                Revision {saved.revision} <RevisionStatus status={saved.status} />
              </p>
              <IssueList
                issues={saved.issues}
                title="Issues"
                emptyText="Valid, and every excerpt was found on its page."
              />
            </div>
          ) : (
            <p className="text-sm text-zinc-600 dark:text-zinc-400">
              Not saved yet. Every finding starts as unknown.
            </p>
          )}
        </Section>
        {(analyses.data?.items ?? []).length > 0 ? (
          <Section title="Revisions">
            <ol className="space-y-1 text-sm">
              {(analyses.data?.items ?? []).map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-2">
                  <span>
                    {item.revision} · {formatDateTime(item.created_at)}
                  </span>
                  <RevisionStatus status={item.status} />
                </li>
              ))}
            </ol>
          </Section>
        ) : null}
      </aside>
    </div>
  );
}
