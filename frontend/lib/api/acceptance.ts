import { apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { AcceptanceReadiness } from "@/types/acceptance";

export function getAcceptanceReadiness(
  projectId: string,
): Promise<ResponseEnvelope<AcceptanceReadiness>> {
  return apiRequest<AcceptanceReadiness>(`/projects/${projectId}/acceptance/readiness`);
}
