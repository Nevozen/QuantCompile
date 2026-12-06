import { FileUp } from "lucide-react";
import { type ChangeEvent, useRef } from "react";
import { Link, useParams } from "react-router";

import { ApiError } from "../api/client";
import { usePapers, useUploadPaper } from "../api/papers";
import { ExtractionBadge } from "../components/ExtractionBadge";
import { EmptyState, ErrorState, LoadingState } from "../components/states";
import { Button, PageHeader } from "../components/ui";
import { formatBytes, formatDateTime } from "../lib/format";

function UploadError({ error, projectId }: { error: unknown; projectId: string }) {
  const apiError = error instanceof ApiError ? error : null;
  const existing = apiError?.code === "duplicate_paper" ? apiError.details["paper_id"] : null;
  return (
    <p
      role="alert"
      className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-900 dark:bg-red-950 dark:text-red-200"
    >
      {apiError?.message ?? "The PDF could not be imported."}
      {typeof existing === "string" ? (
        <>
          {" "}
          <Link
            className="underline"
            to={`/projects/${encodeURIComponent(projectId)}/papers/${encodeURIComponent(existing)}`}
          >
            Open the existing paper
          </Link>
        </>
      ) : null}
    </p>
  );
}

export function PapersPage() {
  const { projectId = "" } = useParams();
  const papers = usePapers(projectId);
  const upload = useUploadPaper(projectId);
  const input = useRef<HTMLInputElement>(null);

  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) upload.mutate(file);
  };

  const importButton = (
    <Button variant="primary" disabled={upload.isPending} onClick={() => input.current?.click()}>
      <FileUp aria-hidden className="size-4" />
      {upload.isPending ? "Importing…" : "Import PDF"}
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Papers"
        description="Text-based PDFs, stored locally with their SHA-256 and extracted page by page."
        actions={importButton}
      />
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        aria-label="PDF file"
        data-testid="pdf-input"
        onChange={onFile}
      />
      {upload.isError ? <UploadError error={upload.error} projectId={projectId} /> : null}
      {papers.isPending ? (
        <LoadingState label="Loading papers…" />
      ) : papers.isError ? (
        <ErrorState error={papers.error} onRetry={() => void papers.refetch()} />
      ) : papers.data.items.length === 0 ? (
        <EmptyState title="No papers yet" action={importButton}>
          Import a research paper as a text-based PDF. Scanned documents are detected but OCR is not
          supported.
        </EmptyState>
      ) : (
        <ul className="divide-y divide-zinc-200 overflow-hidden rounded-lg border border-zinc-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
          {papers.data.items.map((paper) => (
            <li key={paper.id}>
              <Link
                to={`/projects/${encodeURIComponent(projectId)}/papers/${encodeURIComponent(paper.id)}`}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 hover:bg-zinc-50 dark:hover:bg-zinc-800/60"
              >
                <div className="min-w-0 flex-1 basis-60">
                  <p className="truncate font-medium">{paper.title}</p>
                  <p className="truncate text-xs text-zinc-500">
                    {paper.original_filename} · {formatBytes(paper.size_bytes)}
                    {paper.page_count !== null ? ` · ${paper.page_count} pages` : ""} · imported{" "}
                    {formatDateTime(paper.created_at)}
                  </p>
                </div>
                <ExtractionBadge status={paper.extraction.status} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
