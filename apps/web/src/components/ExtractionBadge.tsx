import type { ExtractionStatus } from "../api/client";

const styles: Record<ExtractionStatus, [string, string]> = {
  not_started: ["Not extracted", "bg-zinc-200 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"],
  queued: ["Queued", "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200"],
  running: ["Extracting", "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200"],
  succeeded: ["Text extracted", "bg-zinc-200 text-zinc-800 dark:bg-zinc-800 dark:text-zinc-200"],
  failed: ["Extraction failed", "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200"],
  cancelled: ["Cancelled", "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"],
  interrupted: ["Interrupted", "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"],
};

export function ExtractionBadge({ status }: { status: ExtractionStatus }) {
  const [label, style] = styles[status];
  return (
    <span className={`inline-flex rounded px-1.5 py-0.5 text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}
