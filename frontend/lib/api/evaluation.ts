import { apiDownload, apiRequest, apiVoid, type ResponseEnvelope } from "@/lib/api/client";
import type { EvaluationRun, EvaluationRunRequest, QualityIntelligence } from "@/types/domain";

export function createEvaluationRun(
  projectId: string,
  input: EvaluationRunRequest = {},
): Promise<ResponseEnvelope<EvaluationRun>> {
  return apiRequest<EvaluationRun>(`/projects/${projectId}/evaluation/runs`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getLatestEvaluationRun(projectId: string): Promise<ResponseEnvelope<EvaluationRun>> {
  return apiRequest<EvaluationRun>(`/projects/${projectId}/evaluation/runs/latest`);
}

export function listEvaluationRuns(projectId: string): Promise<ResponseEnvelope<EvaluationRun[]>> {
  return apiRequest<EvaluationRun[]>(`/projects/${projectId}/evaluation/runs?page=1&page_size=20`);
}

export function deleteEvaluationRun(
  projectId: string,
  runId: string,
): Promise<void> {
  return apiVoid(
    `/projects/${projectId}/evaluation/runs/${runId}`,
    {
      method: "DELETE",
    },
  );
}

export function getQualityIntelligence(projectId: string): Promise<ResponseEnvelope<QualityIntelligence>> {
  return apiRequest<QualityIntelligence>(`/projects/${projectId}/evaluation/quality-intelligence`);
}

export function downloadEvaluationReport(
  projectId: string,
  runId: string,
): Promise<{ blob: Blob; filename: string }> {
  return apiDownload(
    `/projects/${projectId}/evaluation/runs/${runId}/report`,
    `evaluation-${runId}.json`,
  );
}
