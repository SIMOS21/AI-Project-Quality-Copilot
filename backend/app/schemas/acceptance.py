"""Acceptance/readiness schemas for Task 007O."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AcceptanceCheckStatus = Literal["passed", "warning", "failed", "not_applicable"]
AcceptanceReadinessStatus = Literal["ready", "ready_with_warnings", "blocked"]


class AcceptanceCheckPublic(BaseModel):
    """One non-destructive readiness check."""

    key: str
    category: Literal["platform", "data", "ai", "governance", "operations"]
    label: str
    status: AcceptanceCheckStatus
    blocking: bool = False
    detail: str
    observed: str | None = None
    expected: str | None = None


class AcceptanceEvidenceSummary(BaseModel):
    """Compact project coverage signals used by the readiness dashboard."""

    active_documents: int = 0
    processed_documents: int = 0
    chunks: int = 0
    embeddings: int = 0
    embedding_coverage_pct: float = 0.0
    completed_quality_runs: int = 0
    completed_evaluation_runs: int = 0
    completed_agent_runs: int = 0
    corrective_actions: int = 0
    verified_actions: int = 0
    agent_action_proposals: int = 0
    pending_agent_action_proposals: int = 0


class AcceptanceReadinessPublic(BaseModel):
    """Current project/platform readiness snapshot."""

    project_id: uuid.UUID
    release: str
    environment: str
    status: AcceptanceReadinessStatus
    readiness_score: int = Field(ge=0, le=100)
    blocking_failures: int = Field(ge=0)
    warnings: int = Field(ge=0)
    checks: list[AcceptanceCheckPublic]
    evidence: AcceptanceEvidenceSummary
    generated_at: datetime
