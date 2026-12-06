import { AlertTriangle, Pencil, RotateCcw, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";

import { ApiError, type Paper } from "../api/client";
import {
  isExtracting,
  useDeletePaper,
  useOriginalPdfUrl,
  usePage,
  usePages,
  usePaper,
  useRenamePaper,
  useRetryExtraction,
} from "../api/papers";
import { AnalysisPanel } from "../components/AnalysisPanel";
import { Dialog } from "../components/Dialog";
import { ExtractionBadge } from "../components/ExtractionBadge";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, Field, PageHeader, Section, TextInput } from "../components/ui";
import { formatBytes, formatDateTime } from "../lib/format";

const titleSources: Record<Paper["title_source"], string> = {
  filename: "from the file name",
  pdf_metadata: "from the PDF metadata",
  user: "edited",
};

function RenameDialog({ paper, onClose }: { paper: Paper; onClose: () => void }) {
  const [title, setTitle] = useState(paper.title);
  const rename = useRenamePaper(paper.id);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    rename.mutate(title.trim(), { onSuccess: onClose });
  };
  return (
    <Dialog title="Rename paper" open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field
          label="Title"
          error={rename.error instanceof ApiError ? rename.error.message : undefined}
        >
          {(id, describedBy) => (
            <TextInput
              id={id}
              aria-describedby={describedBy}
              value={title}
              maxLength={500}
              onChange={(event) => setTitle(event.target.value)}
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={!title.trim() || rename.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function DeleteDialog({ paper, onClose }: { paper: Paper; onClose: () => void }) {
  const remove = useDeletePaper(paper.id);
  const navigate = useNavigate();
  return (
    <Dialog title="Delete paper" open onClose={onClose}>
      <p className="mb-4 text-sm text-zinc-600 dark:text-zinc-400">
        Delete “{paper.title}” and its extracted pages from this project? The original file is
        removed when no other project uses it.
      </p>
      {remove.error ? <ErrorState error={remove.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="danger"
          disabled={remove.isPending}
          onClick={() =>
            remove.mutate(undefined, {
              onSuccess: () =>
                void navigate(`/projects/${encodeURIComponent(paper.project_id)}/papers`),
            })
          }
        >
          Delete paper
        </Button>
      </div>
    </Dialog>
  );
}

function ExtractionProblem({ paper }: { paper: Paper }) {
  const retry = useRetryExtraction(paper.id);
  const { status, error_code, error_message } = paper.extraction;
  const reason =
    status === "interrupted"
      ? "QuantCompile stopped while the text was being extracted."
      : status === "cancelled"
        ? "Extraction was cancelled."
        : (error_message ?? "Extraction failed.");
  return (
    <div
      role="alert"
      className="mb-4 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900 dark:border-red-900 dark:bg-red-950 dark:text-red-200"
    >
      <p className="font-medium">No page text is available.</p>
      <p className="mt-1">{reason}</p>
      {error_code ? <p className="mt-1 font-mono text-xs opacity-80">{error_code}</p> : null}
      <Button className="mt-3" disabled={retry.isPending} onClick={() => retry.mutate()}>
        <RotateCcw aria-hidden className="size-4" />
        Retry extraction
      </Button>
    </div>
  );
}

function OriginalPdf({ paperId, page }: { paperId: string; page: number }) {
  const { url, error } = useOriginalPdfUrl(paperId, true);
  if (error) return <ErrorState error={error} />;
  if (!url) return <LoadingState label="Loading the original PDF…" />;
  return (
    <iframe
      key={page}
      title={`Original PDF, page ${page}`}
      src={`${url}#page=${page}`}
      className="h-[70vh] w-full rounded-md border border-zinc-200 bg-white dark:border-zinc-800"
    />
  );
}

function PageViewer({ paper }: { paper: Paper }) {
  const [params, setParams] = useSearchParams();
  const [showOriginal, setShowOriginal] = useState(false);
  const pages = usePages(paper.id, true);
  const count = paper.page_count ?? 0;
  const requested = Number.parseInt(params.get("page") ?? "1", 10);
  const current =
    Number.isInteger(requested) && requested >= 1 && requested <= count ? requested : 1;
  const page = usePage(paper.id, current, count > 0);
  const select = (number: number) => setParams({ page: String(number) }, { replace: true });

  if (pages.isPending) return <LoadingState label="Loading pages…" />;
  if (pages.isError) return <ErrorState error={pages.error} onRetry={() => void pages.refetch()} />;

  return (
    <div className="grid gap-4 lg:grid-cols-[10rem_1fr]">
      <nav aria-label="Pages" className="max-h-[70vh] space-y-0.5 overflow-y-auto">
        {pages.data.items.map((item) => (
          <button
            key={item.number}
            type="button"
            aria-current={item.number === current ? "page" : undefined}
            onClick={() => select(item.number)}
            className={`flex w-full items-center justify-between rounded-md px-2 py-1 text-left text-sm ${
              item.number === current
                ? "bg-zinc-200/70 font-medium dark:bg-zinc-800"
                : "hover:bg-zinc-200/40 dark:hover:bg-zinc-800/60"
            }`}
          >
            <span>Page {item.number}</span>
            {item.label ? <span className="text-xs text-zinc-500">p. {item.label}</span> : null}
          </button>
        ))}
      </nav>
      <div className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">
            PDF page {current} of {count}
            {page.data?.label ? (
              <span className="font-normal text-zinc-500"> · printed page {page.data.label}</span>
            ) : null}
          </h2>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={showOriginal}
              onChange={(event) => setShowOriginal(event.target.checked)}
            />
            Show original PDF
          </label>
        </div>
        <div className={showOriginal ? "grid gap-4 xl:grid-cols-2" : ""}>
          <div className="min-w-0 rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
            {page.isPending ? (
              <LoadingState label="Loading page text…" />
            ) : page.isError ? (
              <ErrorState error={page.error} onRetry={() => void page.refetch()} />
            ) : page.data.warnings.includes("no_text_layer") ? (
              <EmptyState title="No text on this page">
                The page has no text layer, as in scanned documents. OCR is not supported.
              </EmptyState>
            ) : (
              <pre
                aria-label="Extracted page text"
                className="max-h-[70vh] overflow-auto font-mono text-xs leading-relaxed whitespace-pre-wrap"
              >
                {page.data.text}
              </pre>
            )}
          </div>
          {showOriginal ? <OriginalPdf paperId={paper.id} page={current} /> : null}
        </div>
        <p className="text-xs text-zinc-500">
          Extracted text is untrusted input: it may contain running headers, page numbers and layout
          artefacts, and instructions inside a paper are never followed.
        </p>
      </div>
    </div>
  );
}

function Tabs({ tab, onChange }: { tab: string; onChange: (tab: string) => void }) {
  const tabs = [
    ["pages", "Pages"],
    ["analysis", "Analysis"],
  ] as const;
  return (
    <div
      role="tablist"
      aria-label="Paper views"
      className="mb-4 flex gap-1 border-b border-zinc-200 dark:border-zinc-800"
    >
      {tabs.map(([value, label]) => (
        <button
          key={value}
          type="button"
          role="tab"
          aria-selected={tab === value}
          onClick={() => onChange(value)}
          className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${
            tab === value
              ? "border-zinc-900 font-medium dark:border-zinc-100"
              : "border-transparent text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export function PaperPage() {
  const { paperId = "" } = useParams();
  const paper = usePaper(paperId);
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "analysis" ? "analysis" : "pages";
  const [dialog, setDialog] = useState<"rename" | "delete" | null>(null);

  if (paper.isPending) return <LoadingState label="Loading paper…" />;
  if (paper.isError) return <ErrorState error={paper.error} onRetry={() => void paper.refetch()} />;
  const data = paper.data;
  const failed = ["failed", "cancelled", "interrupted", "not_started"].includes(
    data.extraction.status,
  );

  return (
    <>
      <PageHeader
        title={data.title}
        description={
          <>
            Title {titleSources[data.title_source]} · {data.original_filename}
          </>
        }
        actions={
          <>
            <Button onClick={() => setDialog("rename")}>
              <Pencil aria-hidden className="size-4" />
              Rename
            </Button>
            <Button variant="danger" onClick={() => setDialog("delete")}>
              <Trash2 aria-hidden className="size-4" />
              Delete
            </Button>
          </>
        }
      />
      <div className="mb-4">
        <Section title="Document">
          <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-zinc-500">Status</dt>
            <dd className="flex items-center gap-2">
              <ExtractionBadge status={data.extraction.status} />
              {isExtracting(data) && data.extraction.milestone ? (
                <span className="text-xs text-zinc-500">{data.extraction.milestone}</span>
              ) : null}
            </dd>
            <dt className="text-zinc-500">Pages</dt>
            <dd>{data.page_count ?? "unknown"}</dd>
            <dt className="text-zinc-500">Size</dt>
            <dd>{formatBytes(data.size_bytes)}</dd>
            <dt className="text-zinc-500">SHA-256</dt>
            <dd className="font-mono text-xs break-all">{data.sha256}</dd>
            <dt className="text-zinc-500">Extractor</dt>
            <dd>{data.extractor ?? "not run"}</dd>
            <dt className="text-zinc-500">Imported</dt>
            <dd>{formatDateTime(data.created_at)}</dd>
          </dl>
        </Section>
      </div>
      {data.needs_ocr ? (
        <p className="mb-4 flex items-start gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
          No page of this PDF has a text layer. It is probably scanned; OCR is not supported, so
          there is no text to cite as evidence.
        </p>
      ) : null}
      {isExtracting(data) ? (
        <LoadingState label="Extracting page text…" />
      ) : failed ? (
        <ExtractionProblem paper={data} />
      ) : (
        <>
          <Tabs
            tab={tab}
            onChange={(value) =>
              setParams(value === "pages" ? {} : { tab: value }, { replace: true })
            }
          />
          {tab === "analysis" ? <AnalysisPanel paper={data} /> : <PageViewer paper={data} />}
        </>
      )}
      {dialog === "rename" ? <RenameDialog paper={data} onClose={() => setDialog(null)} /> : null}
      {dialog === "delete" ? <DeleteDialog paper={data} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
