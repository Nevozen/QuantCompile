import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest, type Job, type Schemas } from "./client";

export type Task = Schemas["AgentRequest"]["task"];
export const pending = (job: Job) => job.state === "queued" || job.state === "running";
const path = (project: string) => `/projects/${encodeURIComponent(project)}/agents`;
const session = (project: string, id: string) => `${path(project)}/${encodeURIComponent(id)}`;

export function useProviders() {
  return useQuery({
    queryKey: ["providers"],
    queryFn: ({ signal }) => apiRequest<Schemas["AgentCapabilities"]>("/providers", { signal }),
  });
}

export function useSessions(project: string, offset: number) {
  return useQuery({
    queryKey: ["sessions", project, offset],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["AgentList"]>(path(project), { query: { offset }, signal }),
    refetchInterval: ({ state }) =>
      state.data?.items.some(({ job }) => pending(job)) ? 750 : false,
  });
}

export function useSession(project: string, id: string) {
  return useQuery({
    queryKey: ["session", project, id],
    queryFn: ({ signal }) => apiRequest<Schemas["AgentDetail"]>(session(project, id), { signal }),
    refetchInterval: ({ state }) => (state.data && pending(state.data.job) ? 600 : false),
    enabled: Boolean(id),
  });
}

export function useActivity(project: string, id: string, live: boolean) {
  return useQuery({
    queryKey: ["activity", project, id, live],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["ActivityList"]>(`${path(project)}/events`, {
        query: { session_id: id },
        signal,
      }),
    refetchInterval: live ? 600 : false,
    enabled: Boolean(id),
  });
}

export function useStartAgent(project: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (json: Schemas["AgentRequest"]) =>
      apiRequest<Schemas["AgentSession"]>(path(project), { method: "POST", json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["sessions", project] }),
  });
}

export function useReviewCandidate(project: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (json: Schemas["Decide"]) =>
      apiRequest<Schemas["Decision"]>(`${session(project, id)}/review`, { method: "POST", json }),
    onSuccess: () =>
      Promise.all(
        [
          ["session", project, id],
          ["activity", project, id],
          ["analyses"],
          ["specifications", project],
          ["strategies", project],
        ].map((queryKey) => client.invalidateQueries({ queryKey })),
      ),
  });
}

export function useCancelAgent(project: string, id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiRequest<Job>(`/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: ["session", project, id] }),
  });
}
