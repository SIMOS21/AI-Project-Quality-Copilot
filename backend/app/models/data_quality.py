"""Technical data-quality persistence models for ingestion and processing."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class DataQualityRunStatus(enum.StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class DataQualityDimension(enum.StrEnum):
    COMPLETENESS = "completeness"
    UNIQUENESS = "uniqueness"
    FRESHNESS = "freshness"
    VALIDITY = "validity"
    RELIABILITY = "reliability"


class DataQualityFindingStatus(enum.StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


class DataQualitySeverity(enum.StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DataQualityAlertStatus(enum.StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class DataQualityRun(Base):
    """Immutable snapshot of one deterministic technical quality evaluation."""

    __tablename__ = "data_quality_runs"
    __table_args__ = (
        CheckConstraint("total_checks >= 0", name="ck_dq_runs_total_checks_nonnegative"),
        CheckConstraint("passed_checks >= 0", name="ck_dq_runs_passed_checks_nonnegative"),
        CheckConstraint("warning_checks >= 0", name="ck_dq_runs_warning_checks_nonnegative"),
        CheckConstraint("failed_checks >= 0", name="ck_dq_runs_failed_checks_nonnegative"),
        CheckConstraint(
            "technical_score IS NULL OR (technical_score >= 0 AND technical_score <= 100)",
            name="ck_dq_runs_score_range",
        ),
        Index("ix_dq_runs_project_id", "project_id"),
        Index("ix_dq_runs_status", "status"),
        Index("ix_dq_runs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_dq_runs_project_id_projects"),
        nullable=False,
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_dq_runs_initiated_by_users"),
        nullable=False,
    )
    status: Mapped[DataQualityRunStatus] = mapped_column(
        _enum(DataQualityRunStatus, "data_quality_run_status", 20),
        nullable=False,
        default=DataQualityRunStatus.RUNNING,
    )
    technical_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    total_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warning_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_checks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    thresholds: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DataQualityFinding(Base):
    """Rule-level result carrying safe evidence and measured values."""

    __tablename__ = "data_quality_findings"
    __table_args__ = (
        Index("ix_dq_findings_run_id", "run_id"),
        Index("ix_dq_findings_project_id", "project_id"),
        Index("ix_dq_findings_document_id", "document_id"),
        Index("ix_dq_findings_status", "status"),
        Index("ix_dq_findings_severity", "severity"),
        Index("ix_dq_findings_rule_code", "rule_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("data_quality_runs.id", name="fk_dq_findings_run_id_runs"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_dq_findings_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_dq_findings_document_id_documents"),
        nullable=True,
    )
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id", name="fk_dq_findings_version_id_document_versions"
        ),
        nullable=True,
    )
    rule_code: Mapped[str] = mapped_column(String(100), nullable=False)
    dimension: Mapped[DataQualityDimension] = mapped_column(
        _enum(DataQualityDimension, "data_quality_dimension", 30), nullable=False
    )
    status: Mapped[DataQualityFindingStatus] = mapped_column(
        _enum(DataQualityFindingStatus, "data_quality_finding_status", 20),
        nullable=False,
    )
    severity: Mapped[DataQualitySeverity] = mapped_column(
        _enum(DataQualitySeverity, "data_quality_severity", 20), nullable=False
    )
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    measured_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    threshold: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    finding_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DataQualityAlert(Base):
    """Internal anomaly notification generated from high-severity failed findings."""

    __tablename__ = "data_quality_alerts"
    __table_args__ = (
        UniqueConstraint("finding_id", name="uq_dq_alerts_finding_id"),
        Index("ix_dq_alerts_project_id", "project_id"),
        Index("ix_dq_alerts_status", "status"),
        Index("ix_dq_alerts_severity", "severity"),
        Index("ix_dq_alerts_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("data_quality_runs.id", name="fk_dq_alerts_run_id_runs"),
        nullable=False,
    )
    finding_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("data_quality_findings.id", name="fk_dq_alerts_finding_id_findings"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_dq_alerts_project_id_projects"),
        nullable=False,
    )
    status: Mapped[DataQualityAlertStatus] = mapped_column(
        _enum(DataQualityAlertStatus, "data_quality_alert_status", 20),
        nullable=False,
        default=DataQualityAlertStatus.OPEN,
    )
    severity: Mapped[DataQualitySeverity] = mapped_column(
        _enum(DataQualitySeverity, "data_quality_alert_severity", 20), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_dq_alerts_acknowledged_by_users"),
        nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
