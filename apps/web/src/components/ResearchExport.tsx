import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { apiFetch, type Schemas } from "../api/client";
import { runsPath, type RunPlan } from "../api/runs";
import { ErrorState } from "./states";
import { Button } from "./ui";

interface Props {
  plan: RunPlan;
  manifest: Schemas["RunManifest"];
}

export function ResearchExport({ plan, manifest }: Props) {
  const parquet = plan.dataset.source_format === "parquet";
  const [include, setInclude] = useState(false);
  const [rights, setRights] = useState(false);
  const filename = `research-${manifest.run_id}.zip`;
  const download = useMutation({
    mutationFn: async (options: Schemas["ExportOptions"]) => {
      const path = `${runsPath(plan.project_id)}/${encodeURIComponent(manifest.run_id)}/export`;
      const response = await apiFetch(path, { method: "POST", json: options });
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      return response.headers.get("X-Package-Sha256");
    },
    onSuccess: () => {
      setInclude(false);
      setRights(false);
    },
  });
  return (
    <details className="mt-3 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800">
      <summary className="cursor-pointer font-medium">Export research package</summary>
      <div className="mt-3 space-y-3">
        <p>
          Includes the strategy source, specification with cited excerpts, notes, data provenance,
          engine results,{" "}
          {manifest.validation ? "validation report" : "validation status (not run)"} and checksums
          for this attempt. No PDF, original market data or agent history. Derived portfolios and
          fills can reveal prices. Review your right to share all contents.
        </p>
        <p className="break-words">
          Dataset license: {plan.dataset.license}.{" "}
          {parquet
            ? "Keep the original Parquet separately for replay. It is not included in the ZIP."
            : "Only public domain, CC0 and the bundled MIT example can include bars."}
        </p>
        {!parquet && (
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={include}
              disabled={download.isPending}
              onChange={(event) => {
                setInclude(event.target.checked);
                setRights(false);
                download.reset();
              }}
            />
            Include all normalized OHLCV bars
          </label>
        )}
        {include && (
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={rights}
              disabled={download.isPending}
              onChange={(event) => setRights(event.target.checked)}
            />
            I have permission to redistribute this dataset
          </label>
        )}
        <Button
          disabled={download.isPending || (include && !rights)}
          onClick={() =>
            download.mutate({
              results_sha256: manifest.results_sha256,
              include_dataset: include,
              redistribution_confirmed: include && rights,
            })
          }
        >
          {download.isPending ? "Verifying and packaging..." : "Download research ZIP"}
        </Button>
        {download.error && <ErrorState error={download.error} />}
        {download.isSuccess && (
          <div role="status" className="space-y-1 break-all text-xs">
            <p>
              ZIP SHA-256: <code>{download.data}</code>
            </p>
            <p>
              Check with <code>uv run quantcompile verify {filename}</code>
            </p>
            <p>
              {plan.runtime === "builtin_sma"
                ? `Add --replay${download.variables.include_dataset ? "" : parquet ? " --parquet PATH (original Parquet)" : " --csv PATH (original CSV)"} to recompute.`
                : "Custom code requires review and isolation in the application. ZIP verification does not run it."}
            </p>
          </div>
        )}
      </div>
    </details>
  );
}
