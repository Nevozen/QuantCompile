import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest, type Schemas } from "./client";

export type Strategy = Schemas["StrategyVersion"];
const path = (project: string) => `/projects/${encodeURIComponent(project)}/strategies`;
const key = (project: string) => ["strategies", project] as const;

export function useStrategyEnvironment() {
  return useQuery({
    queryKey: ["strategy-environment"],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["StrategyEnvironment"]>("/strategy-environment", { signal }),
    staleTime: 30000,
  });
}

export function useStrategies(project: string) {
  return useQuery({
    queryKey: key(project),
    queryFn: ({ signal }) => apiRequest<Schemas["StrategyList"]>(path(project), { signal }),
  });
}

export function useStrategy(project: string, strategy: string) {
  return useQuery({
    queryKey: [...key(project), strategy],
    queryFn: ({ signal }) =>
      apiRequest<Schemas["StrategyDetail"]>(`${path(project)}/${encodeURIComponent(strategy)}`, {
        signal,
      }),
    enabled: !!strategy,
  });
}

export function useStageStrategy(project: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (json: Schemas["StrategyCreate"]) =>
      apiRequest<Strategy>(path(project), { method: "POST", json }),
    onSuccess: () => client.invalidateQueries({ queryKey: key(project), exact: true }),
  });
}

export function useReviewStrategy(project: string, strategy: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (json: Schemas["StrategyReview"]) =>
      apiRequest<Strategy>(`${path(project)}/${encodeURIComponent(strategy)}/review`, {
        method: "POST",
        json,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: key(project) }),
  });
}
