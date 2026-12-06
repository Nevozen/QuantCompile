import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { AnalysisDocument } from "../lib/analysis";
import {
  apiRequest,
  type Analysis,
  type Schemas,
  type Specification,
  type SpecificationRevision,
  type ValidationResult,
} from "./client";

const id = encodeURIComponent;

export const researchKeys = {
  analyses: (paperId: string) => ["analyses", paperId] as const,
  analysis: (analysisId: string) => ["analysis", analysisId] as const,
  template: (paperId: string) => ["analysis-template", paperId] as const,
  specifications: (projectId: string) => ["specifications", projectId] as const,
  specification: (specId: string) => ["specification", specId] as const,
  revision: (specId: string, revision: number) => ["specification", specId, revision] as const,
};

export function useAnalyses(paperId: string) {
  return useQuery({
    queryKey: researchKeys.analyses(paperId),
    queryFn: ({ signal }) =>
      apiRequest<Schemas["AnalysisList"]>(`/papers/${id(paperId)}/analyses`, { signal }),
  });
}

export function useAnalysis(analysisId: string | null) {
  return useQuery({
    queryKey: researchKeys.analysis(analysisId ?? ""),
    queryFn: ({ signal }) => apiRequest<Analysis>(`/analyses/${id(analysisId ?? "")}`, { signal }),
    enabled: analysisId !== null,
  });
}

export function useAnalysisTemplate(paperId: string, enabled: boolean) {
  return useQuery({
    queryKey: researchKeys.template(paperId),
    queryFn: ({ signal }) =>
      apiRequest<{ content: AnalysisDocument }>(`/papers/${id(paperId)}/analyses/template`, {
        signal,
      }),
    enabled,
    staleTime: Infinity,
  });
}

export function useSaveAnalysis(paperId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { content: AnalysisDocument; base_revision: number | null }) =>
      apiRequest<Analysis>(`/papers/${id(paperId)}/analyses`, { method: "POST", json: input }),
    onSuccess: async (analysis) => {
      client.setQueryData(researchKeys.analysis(analysis.id), analysis);
      await client.invalidateQueries({ queryKey: researchKeys.analyses(paperId) });
    },
  });
}

export function useApproveAnalysis(paperId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { analysisId: string; content_sha256: string; approved_by: string }) =>
      apiRequest<Analysis>(`/analyses/${id(input.analysisId)}/approve`, {
        method: "POST",
        json: { content_sha256: input.content_sha256, approved_by: input.approved_by },
      }),
    onSuccess: async (analysis) => {
      client.setQueryData(researchKeys.analysis(analysis.id), analysis);
      await client.invalidateQueries({ queryKey: ["analysis"] });
      await client.invalidateQueries({ queryKey: researchKeys.analyses(paperId) });
    },
  });
}

export function useSpecifications(projectId: string) {
  return useQuery({
    queryKey: researchKeys.specifications(projectId),
    queryFn: ({ signal }) =>
      apiRequest<Schemas["SpecificationList"]>(`/projects/${id(projectId)}/specifications`, {
        signal,
      }),
  });
}

export function useSpecification(specId: string) {
  return useQuery({
    queryKey: researchKeys.specification(specId),
    queryFn: ({ signal }) => apiRequest<Specification>(`/specifications/${id(specId)}`, { signal }),
  });
}

export function useRevision(specId: string, revision: number | null) {
  return useQuery({
    queryKey: researchKeys.revision(specId, revision ?? 0),
    queryFn: ({ signal }) =>
      apiRequest<SpecificationRevision>(
        `/specifications/${id(specId)}/revisions/${revision ?? 0}`,
        { signal },
      ),
    enabled: revision !== null,
  });
}

export function useCreateSpecification(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; paper_id: string; content_text?: string }) =>
      apiRequest<Specification>(`/projects/${id(projectId)}/specifications`, {
        method: "POST",
        json: input,
      }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: researchKeys.specifications(projectId) });
    },
  });
}

function useInvalidateSpecification(specId: string) {
  const client = useQueryClient();
  return async (revision: SpecificationRevision) => {
    client.setQueryData(researchKeys.revision(specId, revision.revision), revision);
    await client.invalidateQueries({ queryKey: researchKeys.specification(specId), exact: true });
    await client.invalidateQueries({ queryKey: ["specifications"] });
  };
}

export function useSaveRevision(specId: string) {
  const invalidate = useInvalidateSpecification(specId);
  return useMutation({
    mutationFn: (input: { content_text: string; base_revision: number }) =>
      apiRequest<SpecificationRevision>(`/specifications/${id(specId)}/revisions`, {
        method: "POST",
        json: input,
      }),
    onSuccess: invalidate,
  });
}

export function useApproveRevision(specId: string) {
  const client = useQueryClient();
  const invalidate = useInvalidateSpecification(specId);
  return useMutation({
    mutationFn: (input: { revision: number; content_sha256: string; approved_by: string }) =>
      apiRequest<SpecificationRevision>(
        `/specifications/${id(specId)}/revisions/${input.revision}/approve`,
        {
          method: "POST",
          json: { content_sha256: input.content_sha256, approved_by: input.approved_by },
        },
      ),
    onSuccess: async (revision) => {
      await client.invalidateQueries({ queryKey: ["specification", specId] });
      await invalidate(revision);
    },
  });
}

export function useValidateSpecification(specId: string, text: string, enabled: boolean) {
  return useQuery({
    queryKey: ["specification-validation", specId, text],
    queryFn: ({ signal }) =>
      apiRequest<ValidationResult>("/specifications/validate", {
        method: "POST",
        json: { content_text: text, specification_id: specId },
        signal,
      }),
    enabled,
    retry: false,
    staleTime: Infinity,
  });
}
