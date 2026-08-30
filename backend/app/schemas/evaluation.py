"""Schemas for reproducible RAG/LLM evaluation and business quality intelligence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvaluationCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    query: str = Field(min_length=3, max_length=2_000)
    relevant_document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    relevant_chunk_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    source_label: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    answerable: bool = True
    expected_filenames: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_relevance_anchor(self) -> "EvaluationCaseRequest":
        if self.answerable and not self.relevant_document_ids and not self.relevant_chunk_ids:
            raise ValueError("Each answerable evaluation case requires at least one relevant document or chunk.")
        return self


class EvaluationRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite_name: str = Field(default="Evidence-anchored regression suite", min_length=3, max_length=200)
    cases: list[EvaluationCaseRequest] = Field(default_factory=list, max_length=60)
    bootstrap_from_latest_agent: bool = True
    suite_kind: Literal["auto", "smoke", "regression", "gold"] = "auto"
    gold_suite_id: str = Field(default="pacc-p149995-gold-v1", min_length=3, max_length=100)
    top_k: int = Field(default=10, ge=5, le=20)
    candidate_k: int = Field(default=50, ge=10, le=200)
    include_rerank: bool = True
    llm_window_days: int = Field(default=30, ge=1, le=365)


class RetrievalBenchmarkMetric(BaseModel):
    strategy: Literal["lexical", "vector", "hybrid", "hybrid_rerank"]
    label: str
    available: bool = True
    note: str | None = None
    case_count: int = 0
    precision_at_5: float | None = None
    recall_at_5: float | None = None
    recall_at_10: float | None = None
    mrr: float | None = None
    ndcg_at_10: float | None = None
    hit_rate_at_10: float | None = None
    avg_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    avg_documents_covered: float | None = None
    rerank_provider: str | None = None
    rerank_model: str | None = None
    benchmark_score: float | None = None
    recommended: bool = False
    recommendation_reasons: list[str] = Field(default_factory=list)


class LLMQualityMetrics(BaseModel):
    window_days: int
    assistant_messages: int
    messages_with_citations: int
    grounded_messages: int
    ungrounded_messages: int
    grounded_rate_pct: float | None
    citation_coverage_pct: float | None
    citation_integrity_pct: float | None
    hallucination_proxy_pct: float | None
    llm_calls: int
    successful_calls: int
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    total_tokens: int
    avg_tokens_per_call: float | None
    cache_hit_rate_pct: float | None
    fallback_rate_pct: float | None
    citation_repair_rate_pct: float | None
    provider_models: list[str]
    estimated_cost_usd: float | None
    cost_methodology: str
    methodology_note: str


class QualityDimensionScore(BaseModel):
    key: str
    label: str
    score: float | None
    status: Literal["good", "watch", "critical", "not_assessed"]
    evidence_count: int
    explanation: str
    drivers: list[str] = Field(default_factory=list)


class QualityIntelligencePublic(BaseModel):
    technical_score: float | None
    documentary_score: float | None
    business_score: float | None
    decision_readiness_score: float | None
    latest_quality_run_id: uuid.UUID | None
    latest_agent_run_id: uuid.UUID | None
    assessed_at: datetime
    dimensions: list[QualityDimensionScore]
    methodology: list[str]


class EvaluationRunPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    initiated_by: uuid.UUID
    status: str
    suite_name: str
    suite_source: str
    case_count: int
    configuration: dict[str, Any]
    cases: list[dict[str, Any]]
    retrieval_metrics: list[RetrievalBenchmarkMetric]
    llm_metrics: LLMQualityMetrics
    quality_intelligence: QualityIntelligencePublic
    safe_error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime
