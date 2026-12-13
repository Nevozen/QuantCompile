import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import {
  apiFetch,
  apiRequest,
  type ExtractionStatus,
  type Page,
  type PageList,
  type Paper,
  type PaperList,
} from "./client";

const ACTIVE: ReadonlySet<ExtractionStatus> = new Set(["queued", "running"]);
const POLL_MS = 1000;

export const isExtracting = (paper: Paper) => ACTIVE.has(paper.extraction.status);

export const paperKeys = {
  list: (projectId: string) => ["papers", projectId] as const,
  paper: (paperId: string) => ["paper", paperId] as const,
  pages: (paperId: string) => ["paper", paperId, "pages"] as const,
  page: (paperId: string, page: number) => ["paper", paperId, "page", page] as const,
};

const id = encodeURIComponent;

export function usePapers(projectId: string) {
  return useQuery({
    queryKey: paperKeys.list(projectId),
    queryFn: ({ signal }) => apiRequest<PaperList>(`/projects/${id(projectId)}/papers`, { signal }),
    refetchInterval: (query) => (query.state.data?.items.some(isExtracting) ? POLL_MS : false),
  });
}

export function usePaper(paperId: string) {
  return useQuery({
    queryKey: paperKeys.paper(paperId),
    queryFn: ({ signal }) => apiRequest<Paper>(`/papers/${id(paperId)}`, { signal }),
    refetchInterval: (query) =>
      query.state.data && isExtracting(query.state.data) ? POLL_MS : false,
  });
}

export function usePages(paperId: string, enabled: boolean) {
  return useQuery({
    queryKey: paperKeys.pages(paperId),
    queryFn: ({ signal }) => apiRequest<PageList>(`/papers/${id(paperId)}/pages`, { signal }),
    enabled,
    staleTime: Infinity,
  });
}

export function usePage(paperId: string, page: number, enabled: boolean) {
  return useQuery({
    queryKey: paperKeys.page(paperId, page),
    queryFn: ({ signal }) => apiRequest<Page>(`/papers/${id(paperId)}/pages/${page}`, { signal }),
    enabled,
    staleTime: Infinity,
  });
}

function useInvalidatePapers() {
  const client = useQueryClient();
  return async (paper?: Paper) => {
    if (paper) client.setQueryData(paperKeys.paper(paper.id), paper);
    await client.invalidateQueries({ queryKey: ["papers"] });
  };
}

export function useUploadPaper(projectId: string) {
  const invalidate = useInvalidatePapers();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiRequest<Paper>(`/projects/${id(projectId)}/papers`, { method: "POST", body: form });
    },
    onSuccess: invalidate,
  });
}

export function useRenamePaper(paperId: string) {
  const invalidate = useInvalidatePapers();
  return useMutation({
    mutationFn: (title: string) =>
      apiRequest<Paper>(`/papers/${id(paperId)}`, { method: "PATCH", json: { title } }),
    onSuccess: invalidate,
  });
}

export function useRetryExtraction(paperId: string) {
  const client = useQueryClient();
  const invalidate = useInvalidatePapers();
  return useMutation({
    mutationFn: () => apiRequest<Paper>(`/papers/${id(paperId)}/extraction`, { method: "POST" }),
    onSuccess: async (paper) => {
      client.removeQueries({ queryKey: paperKeys.pages(paperId) });
      await invalidate(paper);
    },
  });
}

export function useDeletePaper(paperId: string) {
  const client = useQueryClient();
  const invalidate = useInvalidatePapers();
  return useMutation({
    mutationFn: () => apiRequest<void>(`/papers/${id(paperId)}`, { method: "DELETE" }),
    onSuccess: async () => {
      client.removeQueries({ queryKey: paperKeys.paper(paperId) });
      await invalidate();
    },
  });
}

/** Fetches the original PDF with the launch token and exposes it as a temporary blob URL. */
export function useOriginalPdfUrl(paperId: string, enabled: boolean) {
  const [state, setState] = useState<{ url: string | null; error: unknown }>({
    url: null,
    error: null,
  });
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let url: string | null = null;
    apiFetch(`/papers/${id(paperId)}/file`, { signal: controller.signal })
      .then((response) => response.blob())
      .then((blob) => {
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setState({ url, error: null });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setState({ url: null, error });
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [paperId, enabled]);
  return state;
}
