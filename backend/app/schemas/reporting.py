"""Professional project reporting schemas (Task 007N)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ReportProjectSummary(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    knowledge_base_version: int
    created_at: datetime
    updated_at: datetime


class ReportDocumentCoverage(BaseModel):
    active_documents: int
    processed_documents: int
    failed_documents: int
    safe_documents: int
    warning_documents: int
    total_chunks: int
    processing_coverage_pct: float | None


class ReportQualityScore(BaseModel):
    key: str
    label: str
    score: float | None
    status: Literal["good", "watch", "critical", "not_assessed"]
    evidence_count: int
    explanation: str


class ReportFinding(BaseModel):
    id: uuid.UUID
    category: str
    severity: str
    title: str
    description: str
    observed_fact: str | None = None
    impact: str | None = None
    confidence: float | None = None
    evidence_count: int = 0
    evidence_sources: list[str] = Field(default_factory=list)


class ReportAction(BaseModel):
    id: uuid.UUID
    title: str
    priority: str
    status: str
    owner: str | None
    due_date: date | None
    overdue: bool
    expected_result: str | None
    closure_evidence_count: int


class ReportActionSummary(BaseModel):
    total: int
    active: int
    to_validate: int
    in_progress: int
    blocked: int
    overdue: int
    completed: int
    verified: int
    p1_active: int
    completion_rate_pct: float
    agent_proposals_total: int = 0
    agent_proposals_pending: int = 0


class ReportBenchmarkStrategy(BaseModel):
    strategy: str
    label: str
    available: bool
    recommended: bool
    case_count: int
    precision_at_5: float | None = None
    recall_at_10: float | None = None
    mrr: float | None = None
    ndcg_at_10: float | None = None
    hit_rate_at_10: float | None = None
    avg_latency_ms: float | None = None
    benchmark_score: float | None = None


class ReportBenchmark(BaseModel):
    run_id: uuid.UUID | None
    suite_name: str | None
    suite_source: str | None
    case_count: int
    recommended_strategy: str | None
    strategies: list[ReportBenchmarkStrategy] = Field(default_factory=list)
    grounded_rate_pct: float | None = None
    citation_coverage_pct: float | None = None
    citation_integrity_pct: float | None = None
    hallucination_proxy_pct: float | None = None
    llm_calls: int = 0


class ReportGovernance(BaseModel):
    security_score: int
    active_controls: int
    warning_controls: int
    external_llm_enabled: bool
    external_embedding_enabled: bool
    audit_events_24h: int
    failed_requests_24h: int


class ProfessionalReportPreview(BaseModel):
    report_version: str = "007N-v1"
    generated_at: datetime
    generated_by: uuid.UUID
    project: ReportProjectSummary
    executive_summary: str
    decision_readiness_score: float | None
    technical_score: float | None
    documentary_score: float | None
    business_score: float | None
    quality_dimensions: list[ReportQualityScore]
    document_coverage: ReportDocumentCoverage
    latest_agent_run_id: uuid.UUID | None
    agent_summary: str | None
    findings: list[ReportFinding]
    action_summary: ReportActionSummary
    priority_actions: list[ReportAction]
    benchmark: ReportBenchmark
    governance: ReportGovernance
    limitations: list[str]
    methodology: list[str]
