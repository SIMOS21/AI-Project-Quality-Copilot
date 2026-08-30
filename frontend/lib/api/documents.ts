import {
  apiDownload,
  apiRequest,
  apiVoid,
  queryString,
  type ResponseEnvelope,
} from "@/lib/api/client";
import type {
  DocumentType,
  DocumentVersion,
  ProcessingResult,
  ProcessingStatus,
  ProjectDocument,
  UploadResult,
} from "@/types/domain";

export interface DocumentListParams {
  page?: number;
  pageSize?: number;
  documentType?: DocumentType | "";
  processingStatus?: ProcessingStatus | "";
  isActive?: boolean;
  search?: string;
}

export function listDocuments(
  projectId: string,
  params: DocumentListParams = {},
): Promise<ResponseEnvelope<ProjectDocument[]>> {
  return apiRequest<ProjectDocument[]>(
    `/projects/${projectId}/documents${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 20,
      document_type: params.documentType,
      processing_status: params.processingStatus,
      is_active: params.isActive ?? true,
      search: params.search,
    })}`,
  );
}

export function getDocument(
  projectId: string,
  documentId: string,
): Promise<ResponseEnvelope<ProjectDocument>> {
  return apiRequest<ProjectDocument>(`/projects/${projectId}/documents/${documentId}`);
}

export function getDocumentVersions(
  projectId: string,
  documentId: string,
): Promise<ResponseEnvelope<DocumentVersion[]>> {
  return apiRequest<DocumentVersion[]>(
    `/projects/${projectId}/documents/${documentId}/versions`,
  );
}

export function updateDocument(
  projectId: string,
  documentId: string,
  input: { documentType: DocumentType },
): Promise<ResponseEnvelope<ProjectDocument>> {
  return apiRequest<ProjectDocument>(`/projects/${projectId}/documents/${documentId}`, {
    method: "PATCH",
    body: JSON.stringify({ document_type: input.documentType }),
  });
}

export function uploadDocument(input: {
  projectId: string;
  file: File;
  documentType: DocumentType;
  replaceDocumentId?: string;
}): Promise<ResponseEnvelope<UploadResult>> {
  const form = new FormData();
  form.append("file", input.file);
  form.append("document_type", input.documentType);
  if (input.replaceDocumentId) form.append("replace_document_id", input.replaceDocumentId);

  return apiRequest<UploadResult>(`/projects/${input.projectId}/documents`, {
    method: "POST",
    body: form,
  });
}

export function processDocumentVersion(
  projectId: string,
  documentId: string,
  versionNumber: number,
): Promise<ResponseEnvelope<ProcessingResult>> {
  return apiRequest<ProcessingResult>(
    `/projects/${projectId}/documents/${documentId}/versions/${versionNumber}/process`,
    { method: "POST", body: JSON.stringify({}) },
  );
}

export function reprocessDocument(
  projectId: string,
  documentId: string,
): Promise<ResponseEnvelope<ProcessingResult>> {
  return apiRequest<ProcessingResult>(
    `/projects/${projectId}/documents/${documentId}/reprocess`,
    { method: "POST", body: JSON.stringify({}) },
  );
}

export function archiveDocument(projectId: string, documentId: string): Promise<void> {
  return apiVoid(`/projects/${projectId}/documents/${documentId}`, { method: "DELETE" });
}

export function downloadDocumentVersion(
  projectId: string,
  documentId: string,
  versionNumber: number,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  return apiDownload(
    `/projects/${projectId}/documents/${documentId}/versions/${versionNumber}/download`,
    fallbackFilename,
  );
}
