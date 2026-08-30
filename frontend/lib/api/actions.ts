import { apiRequest, apiVoid, queryString, type ResponseEnvelope } from "@/lib/api/client";
import type {
  CorrectiveAction,
  CorrectiveActionDashboard,
  CorrectiveActionEvent,
  CorrectiveActionImportResult,
  CorrectiveActionPriority,
  CorrectiveActionStatus,
} from "@/types/domain";

export interface CorrectiveActionListParams {
  page?: number;
  pageSize?: number;
  status?: CorrectiveActionStatus | "";
  priority?: CorrectiveActionPriority | "";
  overdue?: boolean | null;
  search?: string;
}

export interface CorrectiveActionCreatePayload {
  title: string;
  description: string;
  priority?: CorrectiveActionPriority;
  owner_id?: string | null;
  owner_label?: string | null;
  due_date?: string | null;
  expected_result?: string | null;
  closure_requirements?: string | null;
  dependencies?: string[];
  risk_if_not_done?: string | null;
  source_finding_id?: string | null;
}

export interface CorrectiveActionUpdatePayload {
  title?: string;
  description?: string;
  priority?: CorrectiveActionPriority;
  owner_id?: string | null;
  owner_label?: string | null;
  due_date?: string | null;
  expected_result?: string | null;
  closure_requirements?: string | null;
  dependencies?: string[];
  risk_if_not_done?: string | null;
}

export function listCorrectiveActions(
  projectId: string,
  params: CorrectiveActionListParams = {},
): Promise<ResponseEnvelope<CorrectiveAction[]>> {
  return apiRequest<CorrectiveAction[]>(
    `/projects/${projectId}/actions${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 100,
      status: params.status,
      priority: params.priority,
      overdue: params.overdue,
      search: params.search,
    })}`,
  );
}

export function getCorrectiveActionDashboard(
  projectId: string,
): Promise<ResponseEnvelope<CorrectiveActionDashboard>> {
  return apiRequest<CorrectiveActionDashboard>(`/projects/${projectId}/actions/dashboard`);
}

export function createCorrectiveAction(
  projectId: string,
  payload: CorrectiveActionCreatePayload,
): Promise<ResponseEnvelope<CorrectiveAction>> {
  return apiRequest<CorrectiveAction>(`/projects/${projectId}/actions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteCorrectiveAction(
  projectId: string,
  actionId: string,
): Promise<void> {
  return apiVoid(`/projects/${projectId}/actions/${actionId}`, {
    method: "DELETE",
  });
}

export function updateCorrectiveAction(
  projectId: string,
  actionId: string,
  payload: CorrectiveActionUpdatePayload,
): Promise<ResponseEnvelope<CorrectiveAction>> {
  return apiRequest<CorrectiveAction>(`/projects/${projectId}/actions/${actionId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function importAgentCorrectiveActions(
  projectId: string,
  runId?: string | null,
): Promise<ResponseEnvelope<CorrectiveActionImportResult>> {
  return apiRequest<CorrectiveActionImportResult>(`/projects/${projectId}/actions/import-agent`, {
    method: "POST",
    body: JSON.stringify({ run_id: runId ?? null }),
  });
}

export function transitionCorrectiveAction(
  projectId: string,
  actionId: string,
  status: CorrectiveActionStatus,
  comment?: string,
): Promise<ResponseEnvelope<CorrectiveAction>> {
  return apiRequest<CorrectiveAction>(`/projects/${projectId}/actions/${actionId}/transition`, {
    method: "POST",
    body: JSON.stringify({ status, comment: comment?.trim() || null }),
  });
}

export function addCorrectiveActionEvidence(
  projectId: string,
  actionId: string,
  payload: { kind?: "note" | "url" | "document" | "artifact"; label: string; reference?: string; note?: string },
): Promise<ResponseEnvelope<CorrectiveAction>> {
  return apiRequest<CorrectiveAction>(`/projects/${projectId}/actions/${actionId}/evidence`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listCorrectiveActionEvents(
  projectId: string,
  actionId: string,
): Promise<ResponseEnvelope<CorrectiveActionEvent[]>> {
  return apiRequest<CorrectiveActionEvent[]>(`/projects/${projectId}/actions/${actionId}/events`);
}
