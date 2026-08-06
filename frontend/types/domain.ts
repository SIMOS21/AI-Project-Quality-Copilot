export type UserRole =
  | "administrator"
  | "project_manager"
  | "quality_manager"
  | "project_member";

export interface AuthenticatedUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
}

export interface UserPublic extends AuthenticatedUser {
  created_at: string;
  updated_at: string;
}

export interface LoginData {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthenticatedUser;
}

export type ProjectStatus = "draft" | "active" | "archived";

export interface Project {
  id: string;
  name: string;
  description: string | null;
  status: ProjectStatus;
  owner_id: string;
  knowledge_base_version: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreateInput {
  name: string;
  description?: string | null;
  status?: Exclude<ProjectStatus, "archived">;
}

export interface ProjectUpdateInput {
  name?: string;
  description?: string | null;
  status?: Exclude<ProjectStatus, "archived">;
}

export type DocumentType =
  | "kickoff_report"
  | "audit_report"
  | "quality_checklist"
  | "action_plan"
  | "skill_matrix"
  | "activity_report"
  | "other";

export type ProcessingStatus = "uploaded" | "processing" | "processed" | "failed";
export type DocumentOrigin = "project_upload" | "chat_attachment";
export type FileSecurityStatus = "legacy" | "safe" | "warning";

export interface DocumentVersion {
  id: string;
  version_number: number;
  stored_filename: string;
  mime_type: string;
  file_extension: string;
  file_size_bytes: number;
  checksum_sha256: string;
  security_status: FileSecurityStatus;
  security_report?: Record<string, unknown> | null;
  security_scanned_at?: string | null;
  processing_status: ProcessingStatus;
  processing_error: string | null;
  extractor_version?: string | null;
  content_sha256?: string | null;
  chunk_count: number;
  extraction_started_at?: string | null;
  extraction_completed_at?: string | null;
  created_at: string;
}

export interface ProjectDocument {
  id: string;
  project_id: string;
  uploaded_by: string;
  original_filename: string;
  document_type: DocumentType;
  origin: DocumentOrigin;
  current_version: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  version: DocumentVersion;
}

export interface UploadResult {
  document_id: string;
  document_version_id: string;
  project_id: string;
  original_filename: string;
  document_type: DocumentType;
  version_number: number;
  mime_type: string;
  file_size_bytes: number;
  checksum_sha256: string;
  security_status: FileSecurityStatus;
  security_report?: Record<string, unknown> | null;
  security_scanned_at?: string | null;
  processing_status: ProcessingStatus;
  reused_existing: boolean;
  knowledge_base_version: number;
  created_at: string;
}

export interface ProcessingResult {
  document_id: string;
  document_version_id: string;
  version_number: number;
  processing_status: ProcessingStatus;
  extractor_version: string;
  content_sha256: string;
  character_count: number;
  chunk_count: number;
  extraction_metadata: Record<string, unknown>;
  knowledge_base_version: number;
  extraction_started_at: string | null;
  extraction_completed_at: string | null;
}

export interface HealthData {
  status: string;
  service: string;
  release: string;
  database: string;
  redis: string;
}

export type DataQualityRunStatus = "running" | "completed" | "failed";
export type DataQualityFindingStatus = "passed" | "warning" | "failed";
export type DataQualitySeverity = "info" | "low" | "medium" | "high" | "critical";
export type DataQualityDimension =
  | "completeness"
  | "uniqueness"
  | "freshness"
  | "validity"
  | "reliability";
export type DataQualityAlertStatus = "open" | "acknowledged" | "resolved";

export interface DataQualityRun {
  id: string;
  project_id: string;
  initiated_by: string;
  status: DataQualityRunStatus;
  technical_score: number | null;
  total_checks: number;
  passed_checks: number;
  warning_checks: number;
  failed_checks: number;
  metrics: Record<string, unknown> | null;
  thresholds: Record<string, unknown>;
  safe_error_message: string | null;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface DataQualityFinding {
  id: string;
  run_id: string;
  project_id: string;
  document_id: string | null;
  document_version_id: string | null;
  rule_code: string;
  dimension: DataQualityDimension;
  status: DataQualityFindingStatus;
  severity: DataQualitySeverity;
  message: string;
  measured_value: Record<string, unknown> | null;
  threshold: Record<string, unknown> | null;
  finding_metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface DataQualityAlert {
  id: string;
  run_id: string;
  finding_id: string;
  project_id: string;
  status: DataQualityAlertStatus;
  severity: DataQualitySeverity;
  title: string;
  message: string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface DataQualityDashboard {
  latest_run: DataQualityRun;
  open_alerts_count: number;
  metrics: Record<string, unknown>;
}

export interface DataQualityRunRequest {
  freshness_days?: number;
  event_window_days?: number;
  max_ingestion_error_rate_pct?: number;
  max_processing_failure_rate_pct?: number;
}

export interface DataQualityReport {
  report_type: string;
  generated_at: string;
  project: {
    id: string;
    name: string;
    status: string;
    knowledge_base_version: number;
  };
  run: DataQualityRun;
  metrics: Record<string, unknown>;
  findings: DataQualityFinding[];
  alerts: DataQualityAlert[];
}

export type RetrievalMode = "hybrid" | "vector" | "lexical";
export type ChunkSourceKind = "page" | "paragraph" | "table" | "sheet" | "text";

export interface HybridSearchInput {
  query: string;
  mode?: RetrievalMode;
  top_k?: number;
  candidate_k?: number | null;
  document_ids?: string[];
  attachment_ids?: string[];
  document_types?: DocumentType[];
  source_kinds?: ChunkSourceKind[];
  rerank?: boolean;
}

export interface RetrievalCitation {
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  filename: string;
  document_type: DocumentType;
  version_number: number;
  chunk_index: number;
  source_kind: ChunkSourceKind;
  page_number?: number | null;
  sheet_name?: string | null;
  section_title?: string | null;
  document_year?: number | null;
}

export interface RetrievalScore {
  vector_similarity?: number | null;
  lexical_score?: number | null;
  fusion_score: number;
  rerank_score?: number | null;
  business_relevance: number;
  noise_score: number;
}

export interface RetrievalResult {
  rank: number;
  content: string;
  evidence_summary: string;
  matched_terms: string[];
  evidence_category: string;
  evidence_category_label: string;
  status_signals: string[];
  status_labels: string[];
  citation: RetrievalCitation;
  score: RetrievalScore;
}

export interface RetrievalTimelineEntry {
  year?: number | null;
  document_id: string;
  filename: string;
  rank: number;
  page_number?: number | null;
  section_title?: string | null;
  category: string;
  category_label: string;
  status_signals: string[];
  status_labels: string[];
  summary: string;
}

export interface RetrievalMeta {
  mode: RetrievalMode;
  top_k: number;
  candidate_k: number;
  vector_candidates: number;
  lexical_candidates: number;
  fused_candidates: number;
  rerank_requested: boolean;
  rerank_applied: boolean;
  rerank_provider?: string | null;
  rerank_model?: string | null;
  embedding_provider?: string | null;
  embedding_model?: string | null;
  query_variants: string[];
  expanded_terms: string[];
  temporal_anchors: string[];
  query_expansion_applied: boolean;
  diversity_applied: boolean;
  duplicates_removed: number;
  low_quality_filtered: number;
  documents_covered: number;
  years_covered: number[];
  period_start?: number | null;
  period_end?: number | null;
  temporal_evolution_detected: boolean;
  status_distribution: Record<string, number>;
  elapsed_ms: number;
}

export interface HybridSearchResponse {
  project_id: string;
  results: RetrievalResult[];
  timeline: RetrievalTimelineEntry[];
  meta: RetrievalMeta;
}

export type ChatAnswerMode = "direct" | "analysis" | "comparison" | "decision";
export type ChatConversationStatus = "active" | "archived";
export type ChatMessageRole = "user" | "assistant";
export type ChatAttachmentStatus = "ready" | "failed" | "removed";

export interface ChatCitation {
  id: string;
  source_rank: number;
  chunk_id: string | null;
  document_id: string;
  document_version_id: string;
  filename: string;
  version_number: number;
  chunk_index: number;
  source_kind: string;
  page_number?: number | null;
  sheet_name?: string | null;
  section_title?: string | null;
  quote: string;
  score: number;
}


export interface ChatAttachment {
  id: string;
  conversation_id: string;
  project_id: string;
  document_id: string;
  document_version_id: string;
  uploaded_by: string;
  status: ChatAttachmentStatus;
  filename: string;
  mime_type: string;
  file_size_bytes: number;
  checksum_sha256: string;
  security_status: FileSecurityStatus;
  security_report: Record<string, unknown>;
  reused_existing: boolean;
  safe_error_message?: string | null;
  created_at: string;
  removed_at?: string | null;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  project_id: string;
  created_by?: string | null;
  role: ChatMessageRole;
  content: string;
  grounded?: boolean | null;
  provider?: string | null;
  model?: string | null;
  retrieval_metadata?: Record<string, unknown> | null;
  usage_metadata?: Record<string, unknown> | null;
  created_at: string;
  citations: ChatCitation[];
  attachments: ChatAttachment[];
}

export interface ChatConversation {
  id: string;
  project_id: string;
  created_by: string;
  title: string;
  status: ChatConversationStatus;
  provider: string;
  model: string;
  knowledge_base_version: number;
  created_at: string;
  updated_at: string;
}

export interface ChatConversationDetail extends ChatConversation {
  messages: ChatMessage[];
  attachments: ChatAttachment[];
}

export interface ChatMessageInput {
  question: string;
  mode?: RetrievalMode;
  answer_mode?: ChatAnswerMode;
  top_k?: number;
  candidate_k?: number | null;
  document_ids?: string[];
  attachment_ids?: string[];
  document_types?: DocumentType[];
  source_kinds?: ChunkSourceKind[];
  rerank?: boolean;
}

export interface ChatMessagePairResponse {
  conversation: ChatConversation;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export type EmbeddingRunStatus = "running" | "completed" | "failed";

export interface EmbeddingRun {
  id: string;
  project_id: string;
  initiated_by: string;
  provider: string;
  model: string;
  dimensions: number;
  status: EmbeddingRunStatus;
  force_reindex: boolean;
  scoped_document_id?: string | null;
  scoped_version_number?: number | null;
  total_chunks: number;
  embedded_chunks: number;
  skipped_chunks: number;
  failed_chunks: number;
  safe_error_message?: string | null;
  started_at: string;
  completed_at?: string | null;
  created_at: string;
}

export interface EmbeddingIndexStatus {
  project_id: string;
  provider: string;
  model: string;
  dimensions: number;
  provider_configured: boolean;
  eligible_chunks: number;
  indexed_chunks: number;
  pending_chunks: number;
  coverage_pct: number;
  last_completed_run?: EmbeddingRun | null;
}

export interface ProviderTelemetry {
  provider: string;
  model: string;
  requests: number;
  failures: number;
  cache_hits: number;
  fallback_uses: number;
  citation_repairs: number;
  prompt_tokens: number;
  completion_tokens: number;
  average_latency_ms?: number | null;
}

export interface LLMChatTelemetry {
  period_days: number;
  total_requests: number;
  completed_requests: number;
  failed_requests: number;
  cache_hits: number;
  cache_hit_rate_pct: number;
  fallback_uses: number;
  citation_repairs: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  average_latency_ms?: number | null;
  providers: ProviderTelemetry[];
}

export type ChatStreamStatusStage = "retrieval" | "generation";

export interface ChatStreamCallbacks {
  onStatus?: (stage: ChatStreamStatusStage, message: string) => void;
  onDelta?: (text: string) => void;
}


export type AgentRunStatus = "running" | "completed" | "failed";
export type AgentToolCallStatus = "succeeded" | "failed";
export type AgentSeverity = "info" | "low" | "medium" | "high" | "critical";
export type AgentActionStatus = "pending" | "approved" | "rejected";
export type AgentActionType = "create_follow_up_task";
export type AgentExecutionStatus = "prepared" | "succeeded" | "failed" | "rolled_back";
export type AgentFollowUpStatus = "open" | "cancelled";

export interface AgentRun {
  id: string;
  project_id: string;
  initiated_by: string;
  status: AgentRunStatus;
  objective: string;
  plan: Array<{ step?: number; tool?: string; purpose?: string; [key: string]: unknown }>;
  summary: string | null;
  provider: string | null;
  model: string | null;
  safe_error_message: string | null;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface AgentToolCall {
  id: string;
  run_id: string;
  project_id: string;
  tool_name: string;
  status: AgentToolCallStatus;
  input_data: Record<string, unknown>;
  output_summary: Record<string, unknown> | null;
  duration_ms: number;
  safe_error_message: string | null;
  created_at: string;
}

export interface AgentFinding {
  id: string;
  run_id: string;
  project_id: string;
  category: string;
  severity: AgentSeverity;
  title: string;
  description: string;
  evidence: Array<Record<string, unknown>>;
  created_at: string;
}

export interface AgentActionProposal {
  id: string;
  run_id: string;
  project_id: string;
  title: string;
  description: string;
  rationale: string;
  priority: AgentSeverity;
  action_type: AgentActionType;
  action_payload: Record<string, unknown>;
  status: AgentActionStatus;
  decided_by: string | null;
  decision_comment: string | null;
  decided_at: string | null;
  created_at: string;
}


export interface AgentActionExecution {
  id: string;
  action_id: string;
  run_id: string;
  project_id: string;
  status: AgentExecutionStatus;
  confirmation_phrase?: string | null;
  confirmation_expires_at?: string | null;
  prepared_by: string;
  prepared_at: string;
  executed_by?: string | null;
  executed_at?: string | null;
  result_data?: Record<string, unknown> | null;
  safe_error_message?: string | null;
  rolled_back_by?: string | null;
  rolled_back_at?: string | null;
  rollback_comment?: string | null;
  created_at: string;
}

export interface AgentExecutionPreparation {
  execution: AgentActionExecution;
  confirmation_token: string;
  confirmation_phrase: string;
  expires_at: string;
  effect_preview: string;
}

export interface AgentFollowUpTask {
  id: string;
  execution_id: string;
  action_id: string;
  run_id: string;
  project_id: string;
  title: string;
  description: string;
  priority: AgentSeverity;
  status: AgentFollowUpStatus;
  created_by: string;
  created_at: string;
  cancelled_by?: string | null;
  cancelled_at?: string | null;
  cancellation_comment?: string | null;
}

export interface AgentAuditEvent {
  id: string;
  run_id: string;
  project_id: string;
  actor_id: string | null;
  event_type: string;
  event_data: Record<string, unknown>;
  created_at: string;
}

export interface AgentRunDetail {
  run: AgentRun;
  tool_calls: AgentToolCall[];
  findings: AgentFinding[];
  actions: AgentActionProposal[];
  executions: AgentActionExecution[];
  follow_up_tasks: AgentFollowUpTask[];
  audit_events: AgentAuditEvent[];
}
