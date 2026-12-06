import { CheckCircle2, CircleAlert } from "lucide-react";

import type { Issue } from "../api/client";

export function IssueList({
  issues,
  title,
  emptyText,
}: {
  issues: Issue[];
  title: string;
  emptyText: string;
}) {
  if (issues.length === 0) {
    return (
      <p className="flex items-center gap-2 text-sm text-zinc-600 dark:text-zinc-400">
        <CheckCircle2 aria-hidden className="size-4" />
        {emptyText}
      </p>
    );
  }
  return (
    <div>
      <p className="mb-1 flex items-center gap-2 text-sm font-medium">
        <CircleAlert aria-hidden className="size-4 text-amber-600" />
        {title} ({issues.length})
      </p>
      <ul aria-label={title} className="space-y-1 text-sm">
        {issues.map((issue, index) => (
          <li key={`${issue.path}-${issue.code}-${index}`} className="leading-snug">
            <code className="rounded bg-zinc-100 px-1 font-mono text-xs dark:bg-zinc-800">
              {issue.path}
            </code>{" "}
            <span className="text-zinc-700 dark:text-zinc-300">{issue.message}</span>{" "}
            <span className="font-mono text-xs text-zinc-500">{issue.code}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RevisionStatus({ status }: { status: "draft" | "approved" | "superseded" }) {
  const style =
    status === "approved"
      ? "bg-indigo-100 text-indigo-900 dark:bg-indigo-950 dark:text-indigo-200"
      : status === "superseded"
        ? "bg-zinc-200 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400"
        : "bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200";
  const label =
    status === "approved" ? "Approved" : status === "superseded" ? "Superseded" : "Draft";
  return <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${style}`}>{label}</span>;
}
