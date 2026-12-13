import { type FormEvent, type ReactNode, useState } from "react";

import { ApiError } from "../api/client";
import { Dialog } from "./Dialog";
import { Button, Field, TextInput } from "./ui";

const REVIEWER_KEY = "quantcompile.reviewer";

interface ApprovalDialogProps {
  title: string;
  reject?: boolean;
  contentSha256: string;
  pending: boolean;
  error: unknown;
  onApprove: (approvedBy: string) => void;
  onClose: () => void;
  children?: ReactNode;
}

/** Confirms an approval of one exact, hashed revision and records who approved it. */
export function ApprovalDialog({
  title,
  reject = false,
  contentSha256,
  pending,
  error,
  onApprove,
  onClose,
  children,
}: ApprovalDialogProps) {
  const [reviewer, setReviewer] = useState(() => localStorage.getItem(REVIEWER_KEY) ?? "");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const name = reviewer.trim();
    localStorage.setItem(REVIEWER_KEY, name);
    onApprove(name);
  };
  return (
    <Dialog title={title} open onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {children}
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          This decision applies only to this exact content. Later edits need a new approval.
        </p>
        <p className="font-mono text-xs break-all text-zinc-500">SHA-256 {contentSha256}</p>
        <Field label={reject ? "Rejected by" : "Approved by"} hint="Stored with the review record.">
          {(id, describedBy) => (
            <TextInput
              id={id}
              aria-describedby={describedBy}
              value={reviewer}
              maxLength={200}
              onChange={(event) => setReviewer(event.target.value)}
            />
          )}
        </Field>
        {error ? (
          <div role="alert" className="text-sm text-red-700 dark:text-red-400">
            <p>{error instanceof ApiError ? error.message : "Approval failed."}</p>
            {error instanceof ApiError && Array.isArray(error.details["issues"]) ? (
              <ul className="mt-1 list-disc pl-5 text-xs">
                {(error.details["issues"] as { path: string; message: string }[]).map(
                  (issue, index) => (
                    <li key={index}>
                      <code>{issue.path}</code>: {issue.message}
                    </li>
                  ),
                )}
              </ul>
            ) : null}
          </div>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button
            type="submit"
            variant={reject ? "danger" : "primary"}
            disabled={!reviewer.trim() || pending}
          >
            {reject ? "Reject" : "Approve"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
