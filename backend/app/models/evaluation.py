"""Persisted benchmark and decision-intelligence evaluation runs."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class EvaluationRunStatus(enum.StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    DELETED = "deleted"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_evaluation_runs_project_id", "project_id"),
        Index("ix_evaluation_runs_initiated_by", "initiated_by"),
        Index("ix_evaluation_runs_created_at", "created_at"),
        Index("ix_evaluation_runs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_evaluation_runs_project_id_projects"),
        nullable=False,
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_evaluation_runs_initiated_by_users"),
        nullable=False,
    )
    status: Mapped[EvaluationRunStatus] = mapped_column(
        _enum(EvaluationRunStatus, "evaluation_run_status", 20), nullable=False
    )
    suite_name: Mapped[str] = mapped_column(String(200), nullable=False)
    suite_source: Mapped[str] = mapped_column(String(50), nullable=False)
    case_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    retrieval_metrics: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    llm_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    quality_intelligence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
