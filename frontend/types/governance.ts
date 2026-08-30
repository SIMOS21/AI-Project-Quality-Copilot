export type GovernanceControlStatus = "active" | "warning" | "disabled";

export interface SecurityControl {
  key: string;
  label: string;
  status: GovernanceControlStatus;
  detail: string;
}

export interface RoleCapability {
  role: string;
  label: string;
  read_project: boolean;
  modify_project: boolean;
  run_ai: boolean;
  manage_actions: boolean;
  administer_users: boolean;
}

export interface GovernancePosture {
  project_id: string;
  actor_role: string;
  access_scope: string;
  security_score: number;
  active_controls: number;
  warning_controls: number;
  controls: SecurityControl[];
  role_matrix: RoleCapability[];
  external_llm_enabled: boolean;
  external_embedding_enabled: boolean;
  audit_events_24h: number;
  failed_requests_24h: number;
  generated_at: string;
}

export interface SecurityAuditEvent {
  id: string;
  request_id: string;
  actor_id: string | null;
  project_id: string | null;
  event_type: string;
  method: string;
  path: string;
  status_code: number;
  outcome: string;
  created_at: string;
}
