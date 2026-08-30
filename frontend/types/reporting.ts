export interface ReportProjectSummary {
  id: string;
  name: string;
  description: string | null;
  status: string;
  knowledge_base_version: number;
  created_at: string;
  updated_at: string;
}

export interface ReportDocumentCoverage {
  active_documents: number;
  processed_documents: number;
  failed_documents: number;
  safe_documents: number;
  warning_documents: number;
  total_chunks: number;
  processing_coverage_pct: number | null;
}

export interface ReportQualityScore {
  key: string;
  label: string;
  score: number | null;
  status: "good" | "watch" | "critical" | "not_assessed";
  evidence_count: number;
  explanation: string;
}

export interface ReportFinding {
  id: string;
  category: string;
  severity: string;
  title: string;
  description: string;
  observed_fact: string | null;
  impact: string | null;
  confidence: number | null;
  evidence_count: number;
  evidence_sources: string[];
}

export interface ReportAction {
  id: string;
  title: string;
  priority: string;
  status: string;
  owner: string | null;
  due_date: string | null;
  overdue: boolean;
  expected_result: string | null;
  closure_evidence_count: number;
}

export interface ReportActionSummary {
  total: number;
  active: number;
  to_validate: number;
  in_progress: number;
  blocked: number;
  overdue: number;
  completed: number;
  verified: number;
  p1_active: number;
  completion_rate_pct: number;
  agent_proposals_total: number;
  agent_proposals_pending: number;
}

export interface ReportBenchmarkStrategy {
  strategy: string;
  label: string;
  available: boolean;
  recommended: boolean;
  case_count: number;
  precision_at_5: number | null;
  recall_at_10: number | null;
  mrr: number | null;
  ndcg_at_10: number | null;
  hit_rate_at_10: number | null;
  avg_latency_ms: number | null;
  benchmark_score: number | null;
}

export interface ReportBenchmark {
  run_id: string | null;
  suite_name: string | null;
  suite_source: string | null;
  case_count: number;
  recommended_strategy: string | null;
  strategies: ReportBenchmarkStrategy[];
  grounded_rate_pct: number | null;
  citation_coverage_pct: number | null;
  citation_integrity_pct: number | null;
  hallucination_proxy_pct: number | null;
  llm_calls: number;
}

export interface ReportGovernance {
  security_score: number;
  active_controls: number;
  warning_controls: number;
  external_llm_enabled: boolean;
  external_embedding_enabled: boolean;
  audit_events_24h: number;
  failed_requests_24h: number;
}

export interface ProfessionalReportPreview {
  report_version: string;
  generated_at: string;
  generated_by: string;
  project: ReportProjectSummary;
  executive_summary: string;
  decision_readiness_score: number | null;
  technical_score: number | null;
  documentary_score: number | null;
  business_score: number | null;
  quality_dimensions: ReportQualityScore[];
  document_coverage: ReportDocumentCoverage;
  latest_agent_run_id: string | null;
  agent_summary: string | null;
  findings: ReportFinding[];
  action_summary: ReportActionSummary;
  priority_actions: ReportAction[];
  benchmark: ReportBenchmark;
  governance: ReportGovernance;
  limitations: string[];
  methodology: string[];
}
