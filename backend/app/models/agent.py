"""Controlled read-only quality-agent persistence models."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class AgentRunStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    FAILED = "failed"
    DELETED = "deleted"


class AgentMissionType(enum.StrEnum):
    LONGITUDINAL = "longitudinal"
    RISKS = "risks"
    DELIVERY = "delivery"
    DOCUMENTATION = "documentation"
    CUSTOM = "custom"


class AgentAnalysisDepth(enum.StrEnum):
    CONCISE = "concise"
    STANDARD = "standard"
    DEEP = "deep"


class AgentToolCallStatus(enum.StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AgentSeverity(enum.StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AgentActionStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AgentActionType(enum.StrEnum):
    CREATE_FOLLOW_UP_TASK = "create_follow_up_task"


class AgentExecutionStatus(enum.StrEnum):
    PREPARED = "prepared"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class AgentFollowUpStatus(enum.StrEnum):
    OPEN = "open"
    CANCELLED = "cancelled"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        Index("ix_agent_runs_project_id", "project_id"),
        Index("ix_agent_runs_initiated_by", "initiated_by"),
        Index("ix_agent_runs_status", "status"),
        Index("ix_agent_runs_created_at", "created_at"),
        Index("ix_agent_runs_heartbeat_at", "heartbeat_at"),
        Index(
            "uq_agent_runs_one_active_per_project",
            "project_id",
            unique=True,
            postgresql_where=text("status IN ('queued','running','cancelling')"),
            sqlite_where=text("status IN ('queued','running','cancelling')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_runs_project_id_projects"),
        nullable=False,
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_runs_initiated_by_users"),
        nullable=False,
    )
    status: Mapped[AgentRunStatus] = mapped_column(
        _enum(AgentRunStatus, "agent_run_status", 20),
        nullable=False,
        default=AgentRunStatus.QUEUED,
    )
    mission_type: Mapped[AgentMissionType] = mapped_column(
        _enum(AgentMissionType, "agent_mission_type", 40),
        nullable=False,
        default=AgentMissionType.CUSTOM,
    )
    analysis_depth: Mapped[AgentAnalysisDepth] = mapped_column(
        _enum(AgentAnalysisDepth, "agent_analysis_depth", 20),
        nullable=False,
        default=AgentAnalysisDepth.STANDARD,
    )
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    plan: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    progress_stage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    progress_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_runs_cancelled_by_users"),
        nullable=True,
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentToolCall(Base):
    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        Index("ix_agent_tool_calls_run_id", "run_id"),
        Index("ix_agent_tool_calls_project_id", "project_id"),
        Index("ix_agent_tool_calls_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_agent_tool_calls_run_id_runs", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_tool_calls_project_id_projects"),
        nullable=False,
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[AgentToolCallStatus] = mapped_column(
        _enum(AgentToolCallStatus, "agent_tool_call_status", 20), nullable=False
    )
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    output_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentFinding(Base):
    __tablename__ = "agent_findings"
    __table_args__ = (
        Index("ix_agent_findings_run_id", "run_id"),
        Index("ix_agent_findings_project_id", "project_id"),
        Index("ix_agent_findings_severity", "severity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_agent_findings_run_id_runs", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_findings_project_id_projects"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[AgentSeverity] = mapped_column(
        _enum(AgentSeverity, "agent_finding_severity", 20), nullable=False
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    analysis: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentActionProposal(Base):
    __tablename__ = "agent_action_proposals"
    __table_args__ = (
        Index("ix_agent_actions_run_id", "run_id"),
        Index("ix_agent_actions_project_id", "project_id"),
        Index("ix_agent_actions_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_agent_actions_run_id_runs", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_actions_project_id_projects"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[AgentSeverity] = mapped_column(
        _enum(AgentSeverity, "agent_action_priority", 20), nullable=False
    )
    action_type: Mapped[AgentActionType] = mapped_column(
        _enum(AgentActionType, "agent_action_type", 40),
        nullable=False,
        default=AgentActionType.CREATE_FOLLOW_UP_TASK,
    )
    action_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    status: Mapped[AgentActionStatus] = mapped_column(
        _enum(AgentActionStatus, "agent_action_status", 20),
        nullable=False,
        default=AgentActionStatus.PENDING,
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_actions_decided_by_users"),
        nullable=True,
    )
    decision_comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentAuditEvent(Base):
    __tablename__ = "agent_audit_events"
    __table_args__ = (
        Index("ix_agent_audit_events_run_id", "run_id"),
        Index("ix_agent_audit_events_project_id", "project_id"),
        Index("ix_agent_audit_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_agent_audit_events_run_id_runs", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_audit_events_project_id_projects"),
        nullable=False,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_audit_events_actor_id_users"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentActionExecution(Base):
    __tablename__ = "agent_action_executions"
    __table_args__ = (
        UniqueConstraint("action_id", name="uq_agent_action_executions_action_id"),
        Index("ix_agent_executions_run_id", "run_id"),
        Index("ix_agent_executions_project_id", "project_id"),
        Index("ix_agent_executions_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    action_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "agent_action_proposals.id",
            name="fk_agent_executions_action_id_actions",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_agent_executions_run_id_runs", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_executions_project_id_projects"),
        nullable=False,
    )
    status: Mapped[AgentExecutionStatus] = mapped_column(
        _enum(AgentExecutionStatus, "agent_execution_status", 20),
        nullable=False,
        default=AgentExecutionStatus.PREPARED,
    )
    confirmation_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confirmation_phrase: Mapped[str | None] = mapped_column(String(80), nullable=True)
    confirmation_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    prepared_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_executions_prepared_by_users"),
        nullable=False,
    )
    prepared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_executions_executed_by_users"),
        nullable=True,
    )
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rolled_back_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_executions_rolled_back_by_users"),
        nullable=True,
    )
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rollback_comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentFollowUpTask(Base):
    __tablename__ = "agent_follow_up_tasks"
    __table_args__ = (
        UniqueConstraint("execution_id", name="uq_agent_follow_up_tasks_execution_id"),
        Index("ix_agent_follow_up_tasks_project_id", "project_id"),
        Index("ix_agent_follow_up_tasks_status", "status"),
        Index("ix_agent_follow_up_tasks_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "agent_action_executions.id",
            name="fk_agent_follow_up_tasks_execution_id_executions",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    action_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_action_proposals.id", name="fk_agent_follow_up_tasks_action_id_actions"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "agent_runs.id",
            name="fk_agent_follow_up_tasks_run_id_runs",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_agent_follow_up_tasks_project_id_projects"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[AgentSeverity] = mapped_column(
        _enum(AgentSeverity, "agent_follow_up_priority", 20), nullable=False
    )
    status: Mapped[AgentFollowUpStatus] = mapped_column(
        _enum(AgentFollowUpStatus, "agent_follow_up_status", 20),
        nullable=False,
        default=AgentFollowUpStatus.OPEN,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_follow_up_tasks_created_by_users"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_agent_follow_up_tasks_cancelled_by_users"),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
