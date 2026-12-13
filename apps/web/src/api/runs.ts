import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest, type Job, type Schemas } from "./client";

export type Run = Schemas["Backtest"];
export type RunRequest = Schemas["RunRequest"];
export type RunPlan = Schemas["RunPlan"];
export type Protocol = Schemas["Protocol"];
export type Scenario = Schemas["Outcome"]["scenario"];
export const runsPath = (project: string) => `/projects/${encodeURIComponent(project)}/runs`;
const active = (job: Job) => job.state === "queued" || job.state === "running";

export function useRuns(project: string, offset = 0, watching?: string) {
  return useQuery({
    queryKey: ["runs", project, offset],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["Backtests"]>(runsPath(project), { query: { offset }, signal }),
    refetchInterval: (query) =>
      query.state.data?.items.some(({ job }) => active(job) && job.id !== watching) ? 1000 : false,
  });
}

export function useRun(project: string, id: string) {
  const client = useQueryClient();
  const key = ["run", project, id];
  return useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => {
      const current = client.getQueryData<Run>(key);
      // The reviewed plan is immutable. Poll just the job until a manifest can exist.
      if (current && active(current.job)) {
        const job = await apiRequest<Job>(`/jobs/${encodeURIComponent(id)}`, { signal });
        if (active(job)) return { ...current, job };
      }
      return apiRequest<Run>(`${runsPath(project)}/${encodeURIComponent(id)}`, { signal });
    },
    enabled: !!id,
    refetchInterval: ({ state }) => (state.data && active(state.data.job) ? 700 : false),
  });
}

export function useValidation(project: string, id: string) {
  return useQuery({
    queryKey: ["validation", project, id],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["ValidationReport"]>(
        `${runsPath(project)}/${encodeURIComponent(id)}/validation`,
        { signal },
      ),
    enabled: !!id,
  });
}

export function useResults(project: string, id: string, scenario?: Scenario, indexed = false) {
  const resource = scenario ? `validation/${scenario}` : indexed ? "overview" : "results";
  return useQuery({
    queryKey: ["results", project, id, resource],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["Results"] | Schemas["Overview"]>(
        `${runsPath(project)}/${encodeURIComponent(id)}/${resource}`,
        { signal },
      ),
    enabled: !!id,
    staleTime: Infinity,
    gcTime: 0,
    structuralSharing: false,
  });
}

export function useRunPoint(project: string, id: string, bar: number | null) {
  return useQuery({
    queryKey: ["point", project, id, bar],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["PointPair"]>(
        `${runsPath(project)}/${encodeURIComponent(id)}/points/${bar}`,
        { signal },
      ),
    enabled: bar !== null,
    gcTime: 0,
    staleTime: Infinity,
  });
}

export function useLedger(
  project: string,
  id: string,
  side: "strategy" | "benchmark",
  table: Schemas["Ledger"],
  offset: number,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["ledger", project, id, side, table, offset],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["LogPage"]>(`${runsPath(project)}/${encodeURIComponent(id)}/ledger`, {
        query: { side, table, offset },
        signal,
      }),
    enabled,
    gcTime: 0,
    staleTime: Infinity,
  });
}

export function usePreviewRun(project: string) {
  return useMutation({
    mutationFn: (json: RunRequest) =>
      apiRequest<Schemas["RunPreview"]>(`${runsPath(project)}/preview`, { method: "POST", json }),
  });
}

export function useQueueRun(project: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (json: Schemas["RunApproval"]) =>
      apiRequest<Run>(runsPath(project), { method: "POST", json }),
    onSuccess: (run) => {
      client.setQueryData(["run", project, run.job.id], run);
      return client.invalidateQueries({ queryKey: ["runs", project] });
    },
  });
}

export function useCancelRun(project: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiRequest<Job>(`/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["runs", project] }),
        client.invalidateQueries({ queryKey: ["run", project] }),
      ]);
    },
  });
}
