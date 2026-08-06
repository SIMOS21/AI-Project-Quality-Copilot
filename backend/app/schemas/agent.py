"""Schemas for controlled quality-agent runs and human decisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.agent import (
    AgentActionStatus,
    AgentActionType,
    AgentExecutionStatus,
    AgentFollowUpStatus,
    AgentRunStatus,
    AgentSeverity,
    AgentToolCallStatus,
)


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: str = Field(
        default="Analyser la qualité du projet, identifier les risques et proposer des actions.",
        min_length=10,
        max_length=2000,
    )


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
    objective: str
    plan: list[dict[str, Any]]
    summary: str | None
    provider: str | None
    model: str | None
    safe_error_message: str | None
    started_at: datetime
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
