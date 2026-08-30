"""Schemas for Task 007L corrective action management."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.corrective_action import (
    CorrectiveActionPriority,
    CorrectiveActionSource,
    CorrectiveActionStatus,
)


class CorrectiveActionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=250)
    description: str = Field(min_length=3, max_length=6000)
    priority: CorrectiveActionPriority = CorrectiveActionPriority.P2
    owner_id: uuid.UUID | None = None
    owner_label: str | None = Field(default=None, max_length=180)
    due_date: date | None = None
    expected_result: str | None = Field(default=None, max_length=5000)
    closure_requirements: str | None = Field(default=None, max_length=5000)
    dependencies: list[str] = Field(default_factory=list, max_length=20)
    risk_if_not_done: str | None = Field(default=None, max_length=5000)
    source_finding_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def clean_dependencies(self) -> "CorrectiveActionCreate":
        self.dependencies = [value.strip() for value in self.dependencies if value.strip()][:20]
        return self


class CorrectiveActionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=3, max_length=250)
    description: str | None = Field(default=None, min_length=3, max_length=6000)
    priority: CorrectiveActionPriority | None = None
    owner_id: uuid.UUID | None = None
    owner_label: str | None = Field(default=None, max_length=180)
    due_date: date | None = None
    expected_result: str | None = Field(default=None, max_length=5000)
    closure_requirements: str | None = Field(default=None, max_length=5000)
    dependencies: list[str] | None = Field(default=None, max_length=20)
    risk_if_not_done: str | None = Field(default=None, max_length=5000)


class CorrectiveActionTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: CorrectiveActionStatus
    comment: str | None = Field(default=None, max_length=1000)


class CorrectiveActionEvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["note", "url", "document", "artifact"] = "note"
    label: str = Field(min_length=2, max_length=250)
    reference: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=3000)


class CorrectiveActionImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID | None = None


class CorrectiveActionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    source_type: CorrectiveActionSource
    source_run_id: uuid.UUID | None
    source_finding_id: uuid.UUID | None
    source_proposal_id: uuid.UUID | None
    title: str
    description: str
    priority: CorrectiveActionPriority
    status: CorrectiveActionStatus
    owner_id: uuid.UUID | None
    owner_label: str | None
    due_date: date | None
    expected_result: str | None
    closure_requirements: str | None
    dependencies: list[str]
    risk_if_not_done: str | None
    closure_evidence: list[dict[str, object]]
    created_by: uuid.UUID
    validated_by: uuid.UUID | None
    validated_at: datetime | None
    completed_by: uuid.UUID | None
    completed_at: datetime | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_overdue: bool = False


class CorrectiveActionEventPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    action_id: uuid.UUID
    project_id: uuid.UUID
    actor_id: uuid.UUID | None
    event_type: str
    event_data: dict[str, object]
    created_at: datetime


class CorrectiveActionDashboard(BaseModel):
    total: int
    to_validate: int
    open: int
    in_progress: int
    blocked: int
    completed: int
    verified: int
    cancelled: int
    overdue: int
    p1_active: int
    completion_rate_pct: float


class CorrectiveActionImportResult(BaseModel):
    run_id: uuid.UUID
    created: int
    skipped_existing: int
    skipped_rejected: int
    actions: list[CorrectiveActionPublic]
