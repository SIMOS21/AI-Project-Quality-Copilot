import {
  apiDownload,
  apiRequest,
  queryString,
  type ResponseEnvelope,
} from "@/lib/api/client";
import type {
  DataQualityAlert,
  DataQualityAlertStatus,
  DataQualityDashboard,
  DataQualityDimension,
  DataQualityFinding,
  DataQualityFindingStatus,
  DataQualityRun,
  DataQualityRunRequest,
  DataQualitySeverity,
} from "@/types/domain";

export function createQualityRun(
  projectId: string,
  input: DataQualityRunRequest = {},
): Promise<ResponseEnvelope<DataQualityRun>> {
  return apiRequest<DataQualityRun>(`/projects/${projectId}/data-quality/runs`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listQualityRuns(
  projectId: string,
  page = 1,
  pageSize = 20,
): Promise<ResponseEnvelope<DataQualityRun[]>> {
  return apiRequest<DataQualityRun[]>(
    `/projects/${projectId}/data-quality/runs${queryString({ page, page_size: pageSize })}`,
  );
}

export function getLatestQualityDashboard(
  projectId: string,
): Promise<ResponseEnvelope<DataQualityDashboard>> {
  return apiRequest<DataQualityDashboard>(
    `/projects/${projectId}/data-quality/dashboard/latest`,
  );
}

export function listFindings(
  projectId: string,
  runId: string,
  params: {
    page?: number;
    pageSize?: number;
    status?: DataQualityFindingStatus | "";
    severity?: DataQualitySeverity | "";
    dimension?: DataQualityDimension | "";
  } = {},
): Promise<ResponseEnvelope<DataQualityFinding[]>> {
  return apiRequest<DataQualityFinding[]>(
    `/projects/${projectId}/data-quality/runs/${runId}/findings${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 50,
      status: params.status,
      severity: params.severity,
      dimension: params.dimension,
    })}`,
  );
}

export function listAlerts(
  projectId: string,
  params: {
    page?: number;
    pageSize?: number;
    status?: DataQualityAlertStatus | "";
    severity?: DataQualitySeverity | "";
  } = {},
): Promise<ResponseEnvelope<DataQualityAlert[]>> {
  return apiRequest<DataQualityAlert[]>(
    `/projects/${projectId}/data-quality/alerts${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 50,
      status: params.status,
      severity: params.severity,
    })}`,
  );
}

export function acknowledgeAlert(
  projectId: string,
  alertId: string,
): Promise<ResponseEnvelope<DataQualityAlert>> {
  return apiRequest<DataQualityAlert>(
    `/projects/${projectId}/data-quality/alerts/${alertId}/acknowledge`,
    { method: "PATCH", body: JSON.stringify({}) },
  );
}

export function downloadQualityReport(
  projectId: string,
  runId: string,
): Promise<{ blob: Blob; filename: string }> {
  return apiDownload(
    `/projects/${projectId}/data-quality/runs/${runId}/report`,
    `technical-data-quality-${runId}.json`,
  );
}
