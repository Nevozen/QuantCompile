import { KeyRound } from "lucide-react";
import { Link, useRouteError } from "react-router";

import { EmptyState, ErrorState } from "../components/states";

export function MissingTokenPage() {
  return (
    <div className="mx-auto mt-[15vh] max-w-lg rounded-lg border border-zinc-200 bg-white p-6 text-sm dark:border-zinc-800 dark:bg-zinc-900">
      <div className="mb-3 flex items-center gap-2">
        <KeyRound aria-hidden className="size-5" />
        <h1 className="text-base font-semibold">Open QuantCompile from its start-up link</h1>
      </div>
      <p className="text-zinc-600 dark:text-zinc-400">
        For your security, the local API only answers this browser tab when it was opened from the
        link that <code className="font-mono">quantcompile serve</code> prints at start-up. Start
        QuantCompile again, or copy that link into the address bar.
      </p>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <EmptyState title="Page not found" action={<Link to="/">Back to projects</Link>}>
      The page you opened does not exist.
    </EmptyState>
  );
}

/** Shown when a page fails to render; the rest of the application keeps working. */
export function RouteErrorPage() {
  const error = useRouteError();
  console.error(error);
  return (
    <div className="space-y-4">
      <ErrorState error={error} />
      <Link className="text-sm underline" to="/">
        Back to projects
      </Link>
    </div>
  );
}
