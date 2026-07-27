"""Public schemas for embedding indexing."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.embedding import EmbeddingRunStatus


class EmbeddingIndexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False
    document_id: uuid.UUID | None = None
    version_number: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_scope(self) -> "EmbeddingIndexRequest":
        if self.version_number is not None and self.document_id is None:
            raise ValueError("document_id is required when version_number is provided")
        return self


class EmbeddingRunPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    initiated_by: uuid.UUID
    provider: str
    model: str
    dimensions: int
    status: EmbeddingRunStatus
    force_reindex: bool
    scoped_document_id: uuid.UUID | None
    scoped_version_number: int | None
    total_chunks: int
    embedded_chunks: int
    skipped_chunks: int
    failed_chunks: int
    safe_error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime


class EmbeddingIndexStatusPublic(BaseModel):
    project_id: uuid.UUID
    provider: str
    model: str
    dimensions: int
    provider_configured: bool
    eligible_chunks: int
    indexed_chunks: int
    pending_chunks: int
    coverage_pct: float
    last_completed_run: EmbeddingRunPublic | None
