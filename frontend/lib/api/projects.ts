import { apiRequest, apiVoid, queryString, type ResponseEnvelope } from "@/lib/api/client";
import type {
  Project,
  ProjectCreateInput,
  ProjectStatus,
  ProjectUpdateInput,
} from "@/types/domain";

export interface ProjectListParams {
  page?: number;
  pageSize?: number;
  status?: ProjectStatus | "";
  search?: string;
}

export function listProjects(params: ProjectListParams = {}): Promise<ResponseEnvelope<Project[]>> {
  return apiRequest<Project[]>(
    `/projects${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 20,
      status: params.status,
      search: params.search,
    })}`,
  );
}

export function getProject(projectId: string): Promise<ResponseEnvelope<Project>> {
  return apiRequest<Project>(`/projects/${projectId}`);
}

export function createProject(input: ProjectCreateInput): Promise<ResponseEnvelope<Project>> {
  return apiRequest<Project>("/projects", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updateProject(
  projectId: string,
  input: ProjectUpdateInput,
): Promise<ResponseEnvelope<Project>> {
  return apiRequest<Project>(`/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function archiveProject(projectId: string): Promise<void> {
  return apiVoid(`/projects/${projectId}`, { method: "DELETE" });
}
