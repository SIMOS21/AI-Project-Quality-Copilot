"""Request and response schemas for project-scoped hybrid retrieval."""

from __future__ import annotations

import enum
import uuid
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.document import ChunkSourceKind, DocumentType


class RetrievalMode(enum.StrEnum):
    HYBRID = "hybrid"
    VECTOR = "vector"
    LEXICAL = "lexical"


class HybridSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=20_000)
    mode: RetrievalMode = RetrievalMode.HYBRID
    top_k: int = Field(default=8, ge=1, le=100)
    candidate_k: int | None = Field(default=None, ge=1, le=500)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    document_types: list[DocumentType] = Field(default_factory=list, max_length=20)
    source_kinds: list[ChunkSourceKind] = Field(default_factory=list, max_length=10)
    rerank: bool = False

    @model_validator(mode="after")
    def validate_candidate_count(self) -> Self:
        self.query = self.query.strip()
        if len(self.query) < 2:
            raise ValueError("query must contain at least two non-whitespace characters")
        if self.candidate_k is not None and self.candidate_k < self.top_k:
            raise ValueError("candidate_k must be greater than or equal to top_k")
        return self


class RetrievalCitation(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    filename: str
    document_type: DocumentType
    version_number: int
    chunk_index: int
    source_kind: ChunkSourceKind
    page_number: int | None = None
    sheet_name: str | None = None
    section_title: str | None = None
    document_year: int | None = Field(default=None, ge=1900, le=2100)


class RetrievalScore(BaseModel):
    vector_similarity: float | None = Field(default=None, ge=-1.0, le=1.0)
    lexical_score: float | None = Field(default=None, ge=0.0)
    fusion_score: float = Field(ge=0.0, le=1.0)
    rerank_score: float | None = Field(default=None, ge=0.0, le=1.0)
    business_relevance: float = Field(ge=0.0, le=1.0)
    noise_score: float = Field(ge=0.0, le=1.0)


class RetrievalResultPublic(BaseModel):
    rank: int = Field(ge=1)
    content: str
    evidence_summary: str
    matched_terms: list[str] = Field(default_factory=list)
    evidence_category: str
    evidence_category_label: str
    status_signals: list[str] = Field(default_factory=list)
    status_labels: list[str] = Field(default_factory=list)
    citation: RetrievalCitation
    score: RetrievalScore


class RetrievalTimelineEntry(BaseModel):
    year: int | None = Field(default=None, ge=1900, le=2100)
    document_id: uuid.UUID
    filename: str
    rank: int = Field(ge=1)
    page_number: int | None = None
    section_title: str | None = None
    category: str
    category_label: str
    status_signals: list[str] = Field(default_factory=list)
    status_labels: list[str] = Field(default_factory=list)
    summary: str


class RetrievalMeta(BaseModel):
    mode: RetrievalMode
    top_k: int
    candidate_k: int
    vector_candidates: int
    lexical_candidates: int
    fused_candidates: int
    rerank_requested: bool
    rerank_applied: bool
    rerank_provider: str | None = None
    rerank_model: str | None = None
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_query_strategy: str = "none"
    embedding_query_fallback_applied: bool = False
    query_variants: list[str] = Field(default_factory=list)
    expanded_terms: list[str] = Field(default_factory=list)
    temporal_anchors: list[str] = Field(default_factory=list)
    query_expansion_applied: bool = False
    diversity_applied: bool = False
    duplicates_removed: int = Field(default=0, ge=0)
    low_quality_filtered: int = Field(default=0, ge=0)
    documents_covered: int = Field(default=0, ge=0)
    years_covered: list[int] = Field(default_factory=list)
    period_start: int | None = Field(default=None, ge=1900, le=2100)
    period_end: int | None = Field(default=None, ge=1900, le=2100)
    temporal_evolution_detected: bool = False
    status_distribution: dict[str, int] = Field(default_factory=dict)
    elapsed_ms: float = Field(ge=0.0)


class HybridSearchResponse(BaseModel):
    project_id: uuid.UUID
    results: list[RetrievalResultPublic]
    timeline: list[RetrievalTimelineEntry] = Field(default_factory=list)
    meta: RetrievalMeta
