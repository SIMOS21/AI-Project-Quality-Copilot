import { apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { GovernancePosture, SecurityAuditEvent } from "@/types/governance";

export function getGovernancePosture(projectId: string): Promise<ResponseEnvelope<GovernancePosture>> {
  return apiRequest<GovernancePosture>(`/projects/${projectId}/governance`);
}

export function listSecurityAuditEvents(projectId: string): Promise<ResponseEnvelope<SecurityAuditEvent[]>> {
  return apiRequest<SecurityAuditEvent[]>(`/projects/${projectId}/governance/audit?page=1&page_size=100`);
}
