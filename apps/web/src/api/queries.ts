import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest, type Project, type ProjectList, type SystemSettings } from "./client";

export const queryKeys = {
  projects: (includeArchived: boolean) => ["projects", { includeArchived }] as const,
  project: (id: string) => ["project", id] as const,
  settings: ["settings"] as const,
};

export function useProjects(includeArchived = false) {
  return useQuery({
    queryKey: queryKeys.projects(includeArchived),
    queryFn: ({ signal }) =>
      apiRequest<ProjectList>("/projects", {
        query: { include_archived: includeArchived, limit: 200 },
        signal,
      }),
  });
}

export function useProject(id: string) {
  return useQuery({
    queryKey: queryKeys.project(id),
    queryFn: ({ signal }) => apiRequest<Project>(`/projects/${encodeURIComponent(id)}`, { signal }),
  });
}

export function useSettings() {
  return useQuery({
    queryKey: queryKeys.settings,
    queryFn: ({ signal }) => apiRequest<SystemSettings>("/settings", { signal }),
  });
}

export interface ProjectInput {
  name: string;
  description: string;
}

export function useCreateProject() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: ProjectInput) =>
      apiRequest<Project>("/projects", { method: "POST", json: input }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useUpdateProject(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (changes: Partial<ProjectInput> & { archived?: boolean }) =>
      apiRequest<Project>(`/projects/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: changes,
      }),
    onSuccess: async (project) => {
      client.setQueryData(queryKeys.project(id), project);
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useDeleteProject(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (confirmName: string) =>
      apiRequest<void>(`/projects/${encodeURIComponent(id)}`, {
        method: "DELETE",
        query: { confirm_name: confirmName },
      }),
    onSuccess: async () => {
      client.removeQueries({ queryKey: queryKeys.project(id) });
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useCreateSampleProject() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiRequest<Project>("/projects/sample", { method: "POST" }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}
