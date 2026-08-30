"""Corrective action management persistence models (Task 007L)."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class CorrectiveActionPriority(enum.StrEnum):
    P1 = "p1"
    P2 = "p2"
    P3 = "p3"


class CorrectiveActionStatus(enum.StrEnum):
    TO_VALIDATE = "to_validate"
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    VERIFIED = "verified"
    CANCELLED = "cancelled"
    DELETED = "deleted"


class CorrectiveActionSource(enum.StrEnum):
    MANUAL = "manual"
    AGENT_FINDING = "agent_finding"
    AGENT_PROPOSAL = "agent_proposal"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class CorrectiveAction(Base):
    __tablename__ = "corrective_actions"
    __table_args__ = (
        UniqueConstraint("source_proposal_id", name="uq_corrective_actions_source_proposal_id"),
        Index("ix_corrective_actions_project_id", "project_id"),
        Index("ix_corrective_actions_status", "status"),
        Index("ix_corrective_actions_priority", "priority"),
        Index("ix_corrective_actions_due_date", "due_date"),
        Index("ix_corrective_actions_owner_id", "owner_id"),
        Index("ix_corrective_actions_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_corrective_actions_project_id_projects", ondelete="CASCADE"),
        nullable=False,
    )
    source_type: Mapped[CorrectiveActionSource] = mapped_column(
        _enum(CorrectiveActionSource, "corrective_action_source", 30),
        nullable=False,
        default=CorrectiveActionSource.MANUAL,
    )
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_runs.id", name="fk_corrective_actions_source_run_id_runs", ondelete="SET NULL"),
        nullable=True,
    )
    source_finding_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_findings.id", name="fk_corrective_actions_source_finding_id_findings", ondelete="SET NULL"),
        nullable=True,
    )
    source_proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("agent_action_proposals.id", name="fk_corrective_actions_source_proposal_id_proposals", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[CorrectiveActionPriority] = mapped_column(
        _enum(CorrectiveActionPriority, "corrective_action_priority", 10),
        nullable=False,
        default=CorrectiveActionPriority.P2,
    )
    status: Mapped[CorrectiveActionStatus] = mapped_column(
        _enum(CorrectiveActionStatus, "corrective_action_status", 20),
        nullable=False,
        default=CorrectiveActionStatus.TO_VALIDATE,
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_actions_owner_id_users", ondelete="SET NULL"),
        nullable=True,
    )
    owner_label: Mapped[str | None] = mapped_column(String(180), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expected_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    closure_requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    dependencies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    risk_if_not_done: Mapped[str | None] = mapped_column(Text, nullable=True)
    closure_evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_actions_created_by_users"),
        nullable=False,
    )
    validated_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_actions_validated_by_users"),
        nullable=True,
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_actions_completed_by_users"),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_actions_verified_by_users"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class CorrectiveActionEvent(Base):
    __tablename__ = "corrective_action_events"
    __table_args__ = (
        Index("ix_corrective_action_events_action_id", "action_id"),
        Index("ix_corrective_action_events_project_id", "project_id"),
        Index("ix_corrective_action_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    action_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("corrective_actions.id", name="fk_corrective_action_events_action_id_actions", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_corrective_action_events_project_id_projects", ondelete="CASCADE"),
        nullable=False,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_corrective_action_events_actor_id_users", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    event_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
