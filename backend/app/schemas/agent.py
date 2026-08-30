"""Schemas for controlled quality-agent runs and human decisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.agent import (
    AgentActionStatus,
    AgentActionType,
    AgentAnalysisDepth,
    AgentExecutionStatus,
    AgentFollowUpStatus,
    AgentMissionType,
    AgentRunStatus,
    AgentSeverity,
    AgentToolCallStatus,
)


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: str = Field(
        default="Analyser la qualité du projet, identifier les risques et proposer des actions.",
        min_length=10,
        max_length=4000,
    )
    mission_type: AgentMissionType = AgentMissionType.CUSTOM
    analysis_depth: AgentAnalysisDepth = AgentAnalysisDepth.STANDARD
    period_start_year: int | None = Field(default=None, ge=1900, le=2200)
    period_end_year: int | None = Field(default=None, ge=1900, le=2200)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_period(self) -> "AgentRunRequest":
        if (
            self.period_start_year is not None
            and self.period_end_year is not None
            and self.period_start_year > self.period_end_year
        ):
            raise ValueError("period_start_year must be before or equal to period_end_year")
        return self


class AgentRunCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=500)


class AgentExecutionConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_token: str = Field(min_length=32, max_length=200)
    confirmation_phrase: str = Field(min_length=8, max_length=80)
    comment: str | None = Field(default=None, max_length=500)


class AgentExecutionRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: str = Field(min_length=5, max_length=500)


class AgentActionDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: AgentActionStatus
    comment: str | None = Field(default=None, max_length=500)


class AgentRunPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    initiated_by: uuid.UUID
    status: AgentRunStatus
    mission_type: AgentMissionType
    analysis_depth: AgentAnalysisDepth
    objective: str
    configuration: dict[str, Any]
    plan: list[dict[str, Any]]
    summary: str | None
    provider: str | None
    model: str | None
    safe_error_message: str | None
    progress_stage: str | None
    progress_message: str | None
    progress_pct: int
    attempt_count: int
    queued_at: datetime
    started_at: datetime | None
    heartbeat_at: datetime | None
    cancellation_requested_at: datetime | None
    cancelled_at: datetime | None
    cancelled_by_user_id: uuid.UUID | None
    cancel_reason: str | None
    completed_at: datetime | None
    created_at: datetime


class AgentToolCallPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    tool_name: str
    status: AgentToolCallStatus
    input_data: dict[str, Any]
    output_summary: dict[str, Any] | None
    duration_ms: int
    safe_error_message: str | None
    created_at: datetime


class AgentFindingPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    category: str
    severity: AgentSeverity
    title: str
    description: str
    analysis: dict[str, Any]
    evidence: list[dict[str, Any]]
    created_at: datetime


class AgentActionProposalPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str
    rationale: str
    priority: AgentSeverity
    action_type: AgentActionType
    action_payload: dict[str, Any]
    status: AgentActionStatus
    decided_by: uuid.UUID | None
    decision_comment: str | None
    decided_at: datetime | None
    created_at: datetime


class AgentActionExecutionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    action_id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    status: AgentExecutionStatus
    confirmation_phrase: str | None
    confirmation_expires_at: datetime | None
    prepared_by: uuid.UUID
    prepared_at: datetime
    executed_by: uuid.UUID | None
    executed_at: datetime | None
    result_data: dict[str, Any] | None
    safe_error_message: str | None
    rolled_back_by: uuid.UUID | None
    rolled_back_at: datetime | None
    rollback_comment: str | None
    created_at: datetime


class AgentExecutionPreparation(BaseModel):
    execution: AgentActionExecutionPublic
    confirmation_token: str
    confirmation_phrase: str
    expires_at: datetime
    effect_preview: str


class AgentFollowUpTaskPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    execution_id: uuid.UUID
    action_id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str
    priority: AgentSeverity
    status: AgentFollowUpStatus
    created_by: uuid.UUID
    created_at: datetime
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    cancellation_comment: str | None


class AgentAuditEventPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    actor_id: uuid.UUID | None
    event_type: str
    event_data: dict[str, Any]
    created_at: datetime


class AgentRunDetail(BaseModel):
    run: AgentRunPublic
    tool_calls: list[AgentToolCallPublic]
    findings: list[AgentFindingPublic]
    actions: list[AgentActionProposalPublic]
    executions: list[AgentActionExecutionPublic]
    follow_up_tasks: list[AgentFollowUpTaskPublic]
    audit_events: list[AgentAuditEventPublic]
