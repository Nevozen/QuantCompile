import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiRequest, type Schemas } from "./client";
import { queryKeys } from "./queries";

const path = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/datasets`;
const listKey = (projectId: string) => ["datasets", projectId] as const;
const detailKey = (projectId: string, id: string) => ["dataset", projectId, id] as const;

export function useDatasets(projectId: string) {
  return useQuery({
    queryKey: listKey(projectId),
    queryFn: ({ signal }) => apiRequest<Schemas["DatasetList"]>(path(projectId), { signal }),
  });
}

export function useDataset(projectId: string, id: string) {
  return useQuery({
    queryKey: detailKey(projectId, id),
    queryFn: ({ signal }) =>
      apiRequest<Schemas["DatasetDetail"]>(`${path(projectId)}/${encodeURIComponent(id)}`, {
        signal,
      }),
    enabled: !!id,
    // A version is immutable; the import response already includes its verified report.
    staleTime: Infinity,
  });
}

export function useImportDataset(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, declaration }: { file: File; declaration: Schemas["DatasetImport"] }) => {
      const body = new FormData();
      body.append("file", file);
      body.append("declaration", JSON.stringify(declaration));
      return apiRequest<Schemas["DatasetDetail"]>(path(projectId), { method: "POST", body });
    },
    onSuccess: async (detail) => {
      client.setQueryData(detailKey(projectId, detail.version.id), detail);
      await Promise.all([
        client.invalidateQueries({ queryKey: listKey(projectId) }),
        client.invalidateQueries({ queryKey: queryKeys.project(projectId) }),
        client.invalidateQueries({ queryKey: ["projects"] }),
      ]);
    },
  });
}
