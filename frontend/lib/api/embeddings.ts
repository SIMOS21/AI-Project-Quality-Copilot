import { apiRequest, queryString, type ResponseEnvelope } from "@/lib/api/client";
import type { EmbeddingIndexStatus, EmbeddingRun } from "@/types/domain";

export function getEmbeddingStatus(
  projectId: string,
): Promise<ResponseEnvelope<EmbeddingIndexStatus>> {
  return apiRequest<EmbeddingIndexStatus>(`/projects/${projectId}/embeddings/status`);
}

export function listEmbeddingRuns(
  projectId: string,
  params: { page?: number; pageSize?: number } = {},
): Promise<ResponseEnvelope<EmbeddingRun[]>> {
  return apiRequest<EmbeddingRun[]>(
    `/projects/${projectId}/embeddings/runs${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 20,
    })}`,
  );
}

export function createEmbeddingRun(
  projectId: string,
  input: { force?: boolean; document_id?: string; version_number?: number } = {},
): Promise<ResponseEnvelope<EmbeddingRun>> {
  return apiRequest<EmbeddingRun>(`/projects/${projectId}/embeddings/runs`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
