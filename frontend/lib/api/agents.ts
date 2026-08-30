import { apiRequest, queryString, type ResponseEnvelope, apiVoid } from "@/lib/api/client";
import type {
  AgentActionProposal,
  AgentActionStatus,
  AgentRun,
  AgentActionExecution,
  AgentAnalysisDepth,
  AgentExecutionPreparation,
  AgentMissionType,
  AgentRunDetail,
} from "@/types/domain";

export interface AgentRunRequestPayload {
  objective: string;
  mission_type: AgentMissionType;
  analysis_depth: AgentAnalysisDepth;
  period_start_year?: number | null;
  period_end_year?: number | null;
  document_ids?: string[];
}

export function runQualityAgent(
  projectId: string,
  payload: AgentRunRequestPayload,
): Promise<ResponseEnvelope<AgentRunDetail>> {
  return apiRequest<AgentRunDetail>(`/projects/${projectId}/agents/runs`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}


export function deleteAgentRun(
  projectId: string,
  runId: string,
): Promise<void> {
  return apiVoid(
    `/projects/${projectId}/agents/runs/${runId}`,
    {
      method: "DELETE",
    },
  );
}

export function cancelAgentRun(
  projectId: string,
  runId: string,
  reason?: string,
): Promise<ResponseEnvelope<AgentRun>> {
  return apiRequest<AgentRun>(`/projects/${projectId}/agents/runs/${runId}/cancel`, {
    method: "POST",
    body: JSON.stringify({ reason: reason?.trim() || null }),
  });
}

export function retryAgentRun(
  projectId: string,
  runId: string,
): Promise<ResponseEnvelope<AgentRunDetail>> {
  return apiRequest<AgentRunDetail>(`/projects/${projectId}/agents/runs/${runId}/retry`, {
    method: "POST",
  });
}

export function listAgentRuns(
  projectId: string,
  page = 1,
  pageSize = 20,
): Promise<ResponseEnvelope<AgentRun[]>> {
  return apiRequest<AgentRun[]>(
    `/projects/${projectId}/agents/runs${queryString({ page, page_size: pageSize })}`,
  );
}

export function getAgentRun(
  projectId: string,
  runId: string,
): Promise<ResponseEnvelope<AgentRunDetail>> {
  return apiRequest<AgentRunDetail>(`/projects/${projectId}/agents/runs/${runId}`);
}

export function decideAgentAction(
  projectId: string,
  runId: string,
  actionId: string,
  decision: Exclude<AgentActionStatus, "pending">,
  comment?: string,
): Promise<ResponseEnvelope<AgentActionProposal>> {
  return apiRequest<AgentActionProposal>(
    `/projects/${projectId}/agents/runs/${runId}/actions/${actionId}/decision`,
    {
      method: "PATCH",
      body: JSON.stringify({ decision, comment: comment || null }),
    },
  );
}


export function prepareAgentActionExecution(
  projectId: string,
  runId: string,
  actionId: string,
) {
  return apiRequest<AgentExecutionPreparation>(
    `/projects/${projectId}/agents/runs/${runId}/actions/${actionId}/execution/prepare`,
    { method: "POST" },
  );
}

export function confirmAgentActionExecution(
  projectId: string,
  runId: string,
  actionId: string,
  payload: { confirmation_token: string; confirmation_phrase: string; comment?: string },
) {
  return apiRequest<AgentActionExecution>(
    `/projects/${projectId}/agents/runs/${runId}/actions/${actionId}/execution/confirm`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function rollbackAgentActionExecution(
  projectId: string,
  runId: string,
  actionId: string,
  comment: string,
) {
  return apiRequest<AgentActionExecution>(
    `/projects/${projectId}/agents/runs/${runId}/actions/${actionId}/execution/rollback`,
    { method: "POST", body: JSON.stringify({ comment }) },
  );
}
