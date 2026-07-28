import { apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { HybridSearchInput, HybridSearchResponse } from "@/types/domain";

export function searchProject(
  projectId: string,
  input: HybridSearchInput,
  signal?: AbortSignal,
): Promise<ResponseEnvelope<HybridSearchResponse>> {
  return apiRequest<HybridSearchResponse>(`/projects/${projectId}/search`, {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}
