"""Data access for deterministic technical quality assessment."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from app.models.data_quality import (
    DataQualityAlert,
    DataQualityAlertStatus,
    DataQualityDimension,
    DataQualityFinding,
    DataQualityFindingStatus,
    DataQualityRun,
    DataQualityRunStatus,
    DataQualitySeverity,
)
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentVersion,
    IngestionEvent,
    IngestionEventStatus,
    ProcessingEvent,
    ProcessingEventType,
)


class DataQualityRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def acquire_project_lock(self, project_id: uuid.UUID) -> None:
        """Serialize quality runs for one project on PostgreSQL."""
        if self.db.get_bind().dialect.name == "postgresql":
            raw = int.from_bytes(project_id.bytes[:8], "big", signed=True)
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": raw ^ 0x4451_5255_4E},
            )

    def create_run(
        self,
        *,
        project_id: uuid.UUID,
        initiated_by: uuid.UUID,
        thresholds: dict[str, object],
    ) -> DataQualityRun:
        run = DataQualityRun(
            project_id=project_id,
            initiated_by=initiated_by,
            status=DataQualityRunStatus.RUNNING,
            thresholds=thresholds,
        )
        self.db.add(run)
        self.db.flush()
        return run

    def get_run(self, project_id: uuid.UUID, run_id: uuid.UUID) -> DataQualityRun | None:
        return self.db.execute(
            select(DataQualityRun).where(
                DataQualityRun.id == run_id,
                DataQualityRun.project_id == project_id,
            )
        ).scalar_one_or_none()

    def latest_run(self, project_id: uuid.UUID) -> DataQualityRun | None:
        return self.db.execute(
            select(DataQualityRun)
            .where(DataQualityRun.project_id == project_id)
            .order_by(DataQualityRun.created_at.desc(), DataQualityRun.id.desc())
            .limit(1)
        ).scalar_one_or_none()

    def list_runs(
        self, *, project_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[DataQualityRun], int]:
        total = self.db.execute(
            select(func.count())
            .select_from(DataQualityRun)
            .where(DataQualityRun.project_id == project_id)
        ).scalar_one()
        items = list(
            self.db.execute(
                select(DataQualityRun)
                .where(DataQualityRun.project_id == project_id)
                .order_by(DataQualityRun.created_at.desc(), DataQualityRun.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def current_documents(
        self, project_id: uuid.UUID
    ) -> list[tuple[Document, DocumentVersion | None]]:
        current_join = and_(
            DocumentVersion.document_id == Document.id,
            DocumentVersion.version_number == Document.current_version,
        )
        return list(
            self.db.execute(
                select(Document, DocumentVersion)
                .outerjoin(DocumentVersion, current_join)
                .where(Document.project_id == project_id, Document.is_active.is_(True))
                .order_by(Document.created_at.asc(), Document.id.asc())
            ).all()
        )

    def project_document_counts(self, project_id: uuid.UUID) -> dict[str, int]:
        total = self.db.execute(
            select(func.count()).select_from(Document).where(Document.project_id == project_id)
        ).scalar_one()
        active = self.db.execute(
            select(func.count())
            .select_from(Document)
            .where(Document.project_id == project_id, Document.is_active.is_(True))
        ).scalar_one()
        versions = self.db.execute(
            select(func.count())
            .select_from(DocumentVersion)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(Document.project_id == project_id)
        ).scalar_one()
        return {"total_documents": total, "active_documents": active, "total_versions": versions}

    def chunk_aggregates(
        self, version_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[int, int]]:
        if not version_ids:
            return {}
        rows = self.db.execute(
            select(
                DocumentChunk.document_version_id,
                func.count(DocumentChunk.id),
                func.coalesce(func.sum(DocumentChunk.character_count), 0),
            )
            .where(DocumentChunk.document_version_id.in_(version_ids))
            .group_by(DocumentChunk.document_version_id)
        ).all()
        return {row[0]: (int(row[1]), int(row[2])) for row in rows}

    def duplicate_groups(
        self, project_id: uuid.UUID, *, field: str
    ) -> list[tuple[str, int]]:
        column = (
            DocumentVersion.checksum_sha256
            if field == "checksum_sha256"
            else DocumentVersion.content_sha256
        )
        current_join = and_(
            DocumentVersion.document_id == Document.id,
            DocumentVersion.version_number == Document.current_version,
        )
        stmt = (
            select(column, func.count(DocumentVersion.id))
            .select_from(Document)
            .join(DocumentVersion, current_join)
            .where(Document.project_id == project_id, Document.is_active.is_(True))
        )
        if field == "content_sha256":
            stmt = stmt.where(DocumentVersion.content_sha256.is_not(None))
        rows = self.db.execute(
            stmt.group_by(column).having(func.count(DocumentVersion.id) > 1)
        ).all()
        return [(str(value), int(count)) for value, count in rows]

    def ingestion_event_counts(self, project_id: uuid.UUID, since: datetime) -> dict[str, int]:
        rows = self.db.execute(
            select(IngestionEvent.status, func.count(IngestionEvent.id))
            .where(IngestionEvent.project_id == project_id, IngestionEvent.created_at >= since)
            .group_by(IngestionEvent.status)
        ).all()
        counts = {status.value: int(count) for status, count in rows}
        return {
            "succeeded": counts.get(IngestionEventStatus.SUCCEEDED.value, 0),
            "rejected": counts.get(IngestionEventStatus.REJECTED.value, 0),
            "failed": counts.get(IngestionEventStatus.FAILED.value, 0),
        }

    def processing_event_counts(self, project_id: uuid.UUID, since: datetime) -> dict[str, int]:
        rows = self.db.execute(
            select(ProcessingEvent.event_type, func.count(ProcessingEvent.id))
            .where(ProcessingEvent.project_id == project_id, ProcessingEvent.created_at >= since)
            .group_by(ProcessingEvent.event_type)
        ).all()
        counts = {event_type.value: int(count) for event_type, count in rows}
        return {
            "started": counts.get(ProcessingEventType.STARTED.value, 0),
            "succeeded": counts.get(ProcessingEventType.SUCCEEDED.value, 0),
            "failed": counts.get(ProcessingEventType.FAILED.value, 0),
        }

    def create_finding(
        self,
        *,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        rule_code: str,
        dimension: DataQualityDimension,
        status: DataQualityFindingStatus,
        severity: DataQualitySeverity,
        message: str,
        document_id: uuid.UUID | None = None,
        document_version_id: uuid.UUID | None = None,
        measured_value: dict[str, object] | None = None,
        threshold: dict[str, object] | None = None,
        metadata: dict[str, object] | None = None,
    ) -> DataQualityFinding:
        finding = DataQualityFinding(
            run_id=run_id,
            project_id=project_id,
            document_id=document_id,
            document_version_id=document_version_id,
            rule_code=rule_code,
            dimension=dimension,
            status=status,
            severity=severity,
            message=message,
            measured_value=measured_value,
            threshold=threshold,
            finding_metadata=metadata,
        )
        self.db.add(finding)
        self.db.flush()
        return finding

    def create_alert(self, finding: DataQualityFinding) -> DataQualityAlert:
        alert = DataQualityAlert(
            run_id=finding.run_id,
            finding_id=finding.id,
            project_id=finding.project_id,
            status=DataQualityAlertStatus.OPEN,
            severity=finding.severity,
            title=f"Data quality anomaly: {finding.rule_code}",
            message=finding.message,
        )
        self.db.add(alert)
        self.db.flush()
        return alert

    def finish_run(
        self,
        run: DataQualityRun,
        *,
        score: Decimal,
        total: int,
        passed: int,
        warnings: int,
        failed: int,
        metrics: dict[str, object],
        completed_at: datetime,
    ) -> None:
        run.status = DataQualityRunStatus.COMPLETED
        run.technical_score = score
        run.total_checks = total
        run.passed_checks = passed
        run.warning_checks = warnings
        run.failed_checks = failed
        run.metrics = metrics
        run.completed_at = completed_at
        run.safe_error_message = None
        self.db.add(run)
        self.db.flush()

    def fail_run(self, run: DataQualityRun, *, safe_message: str, completed_at: datetime) -> None:
        run.status = DataQualityRunStatus.FAILED
        run.safe_error_message = safe_message
        run.completed_at = completed_at
        self.db.add(run)
        self.db.flush()

    def list_findings(
        self,
        *,
        run_id: uuid.UUID,
        page: int,
        page_size: int,
        status: DataQualityFindingStatus | None,
        severity: DataQualitySeverity | None,
        dimension: DataQualityDimension | None,
    ) -> tuple[list[DataQualityFinding], int]:
        filters = [DataQualityFinding.run_id == run_id]
        if status is not None:
            filters.append(DataQualityFinding.status == status)
        if severity is not None:
            filters.append(DataQualityFinding.severity == severity)
        if dimension is not None:
            filters.append(DataQualityFinding.dimension == dimension)
        total = self.db.execute(
            select(func.count()).select_from(DataQualityFinding).where(*filters)
        ).scalar_one()
        items = list(
            self.db.execute(
                select(DataQualityFinding)
                .where(*filters)
                .order_by(
                    DataQualityFinding.status.desc(),
                    DataQualityFinding.severity.desc(),
                    DataQualityFinding.created_at.asc(),
                    DataQualityFinding.id.asc(),
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def findings_for_report(self, run_id: uuid.UUID) -> list[DataQualityFinding]:
        return list(
            self.db.execute(
                select(DataQualityFinding)
                .where(DataQualityFinding.run_id == run_id)
                .order_by(DataQualityFinding.created_at.asc(), DataQualityFinding.id.asc())
            ).scalars()
        )

    def alerts_for_run(self, run_id: uuid.UUID) -> list[DataQualityAlert]:
        return list(
            self.db.execute(
                select(DataQualityAlert)
                .where(DataQualityAlert.run_id == run_id)
                .order_by(DataQualityAlert.created_at.asc(), DataQualityAlert.id.asc())
            ).scalars()
        )

    def list_alerts(
        self,
        *,
        project_id: uuid.UUID,
        page: int,
        page_size: int,
        status: DataQualityAlertStatus | None,
        severity: DataQualitySeverity | None,
    ) -> tuple[list[DataQualityAlert], int]:
        filters = [DataQualityAlert.project_id == project_id]
        if status is not None:
            filters.append(DataQualityAlert.status == status)
        if severity is not None:
            filters.append(DataQualityAlert.severity == severity)
        total = self.db.execute(
            select(func.count()).select_from(DataQualityAlert).where(*filters)
        ).scalar_one()
        items = list(
            self.db.execute(
                select(DataQualityAlert)
                .where(*filters)
                .order_by(DataQualityAlert.created_at.desc(), DataQualityAlert.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def get_alert(self, project_id: uuid.UUID, alert_id: uuid.UUID) -> DataQualityAlert | None:
        return self.db.execute(
            select(DataQualityAlert).where(
                DataQualityAlert.id == alert_id,
                DataQualityAlert.project_id == project_id,
            )
        ).scalar_one_or_none()

    def open_alert_count(self, project_id: uuid.UUID) -> int:
        return self.db.execute(
            select(func.count())
            .select_from(DataQualityAlert)
            .where(
                DataQualityAlert.project_id == project_id,
                DataQualityAlert.status == DataQualityAlertStatus.OPEN,
            )
        ).scalar_one()
