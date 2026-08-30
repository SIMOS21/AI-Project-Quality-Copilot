"""Task 007M security and governance schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SecurityControlPublic(BaseModel):
    key: str
    label: str
    status: Literal["active", "warning", "disabled"]
    detail: str


class RoleCapabilityPublic(BaseModel):
    role: str
    label: str
    read_project: bool
    modify_project: bool
    run_ai: bool
    manage_actions: bool
    administer_users: bool


class GovernancePosturePublic(BaseModel):
    project_id: uuid.UUID
    actor_role: str
    access_scope: str
    security_score: int = Field(ge=0, le=100)
    active_controls: int
    warning_controls: int
    controls: list[SecurityControlPublic]
    role_matrix: list[RoleCapabilityPublic]
    external_llm_enabled: bool
    external_embedding_enabled: bool
    audit_events_24h: int
    failed_requests_24h: int
    generated_at: datetime


class SecurityAuditEventPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    request_id: str
    actor_id: uuid.UUID | None
    project_id: uuid.UUID | None
    event_type: str
    method: str
    path: str
    status_code: int
    outcome: str
    created_at: datetime
