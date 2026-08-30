import { apiDownload, apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { ProfessionalReportPreview } from "@/types/reporting";

export type ProfessionalReportFormat = "pdf" | "docx" | "json";

export function getProfessionalReportPreview(
  projectId: string,
): Promise<ResponseEnvelope<ProfessionalReportPreview>> {
  return apiRequest<ProfessionalReportPreview>(`/projects/${projectId}/reports/preview`);
}

export function downloadProfessionalReport(
  projectId: string,
  format: ProfessionalReportFormat,
): Promise<{ blob: Blob; filename: string }> {
  return apiDownload(
    `/projects/${projectId}/reports/export/${format}`,
    `quality-copilot-report.${format}`,
  );
}
