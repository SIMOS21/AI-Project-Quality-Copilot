export type AcceptanceCheckStatus = "passed" | "warning" | "failed" | "not_applicable";
export type AcceptanceReadinessStatus = "ready" | "ready_with_warnings" | "blocked";
export type AcceptanceCategory = "platform" | "data" | "ai" | "governance" | "operations";

export interface AcceptanceCheck {
  key: string;
  category: AcceptanceCategory;
  label: string;
  status: AcceptanceCheckStatus;
  blocking: boolean;
  detail: string;
  observed?: string | null;
  expected?: string | null;
}

export interface AcceptanceEvidenceSummary {
  active_documents: number;
  processed_documents: number;
  chunks: number;
  embeddings: number;
  embedding_coverage_pct: number;
  completed_quality_runs: number;
  completed_evaluation_runs: number;
  completed_agent_runs: number;
  corrective_actions: number;
  verified_actions: number;
  agent_action_proposals: number;
  pending_agent_action_proposals: number;
}

export interface AcceptanceReadiness {
  project_id: string;
  release: string;
  environment: string;
  status: AcceptanceReadinessStatus;
  readiness_score: number;
  blocking_failures: number;
  warnings: number;
  checks: AcceptanceCheck[];
  evidence: AcceptanceEvidenceSummary;
  generated_at: string;
}
