"""Deterministic technical data-quality rules, KPIs, findings, and alerts.

This module evaluates the ingestion/processing pipeline. It is deliberately
separate from the future business-compliance quality engine: no LLM decides
these technical checks or their score.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.base import utcnow
from app.ingestion.storage import LocalRawStorage, StorageOperationError
from app.models.data_quality import (
    DataQualityAlert,
    DataQualityAlertStatus,
    DataQualityDimension,
    DataQualityFindingStatus,
    DataQualityRun,
    DataQualitySeverity,
)
from app.models.document import Document, DocumentVersion, ProcessingStatus
from app.models.project import Project
from app.models.user import User
from app.repositories.data_quality_repository import DataQualityRepository
from app.services.project_service import ProjectNotFoundError, get_project

logger = get_logger(__name__)


class DataQualityServiceError(Exception):
    code = "DATA_QUALITY_ERROR"
    safe_message = "The data-quality operation could not be completed."


class QualityRunNotFoundError(DataQualityServiceError):
    code = "QUALITY_RUN_NOT_FOUND"
    safe_message = "Data-quality run not found."


class QualityAlertNotFoundError(DataQualityServiceError):
    code = "QUALITY_ALERT_NOT_FOUND"
    safe_message = "Data-quality alert not found."


class QualityRunExecutionError(DataQualityServiceError):
    code = "QUALITY_ASSESSMENT_FAILED"
    safe_message = "The data-quality assessment could not be completed."


@dataclass(frozen=True)
class QualityThresholds:
    freshness_days: int
    event_window_days: int
    max_ingestion_error_rate_pct: float
    max_processing_failure_rate_pct: float

    def as_dict(self) -> dict[str, object]:
        return {
            "freshness_days": self.freshness_days,
            "event_window_days": self.event_window_days,
            "max_ingestion_error_rate_pct": self.max_ingestion_error_rate_pct,
            "max_processing_failure_rate_pct": self.max_processing_failure_rate_pct,
        }


@dataclass(frozen=True)
class FindingSpec:
    rule_code: str
    dimension: DataQualityDimension
    status: DataQualityFindingStatus
    severity: DataQualitySeverity
    message: str
    document_id: uuid.UUID | None = None
    document_version_id: uuid.UUID | None = None
    measured_value: dict[str, object] | None = None
    threshold: dict[str, object] | None = None
    metadata: dict[str, object] | None = None


@dataclass(frozen=True)
class QualityDashboard:
    run: DataQualityRun
    open_alerts_count: int


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _percentage(numerator: int, denominator: int) -> float:
    return round((numerator / denominator) * 100, 2) if denominator else 0.0


def _score(findings: list[FindingSpec]) -> Decimal:
    if not findings:
        return Decimal("0.00")
    points = Decimal("0")
    for finding in findings:
        if finding.status == DataQualityFindingStatus.PASSED:
            points += Decimal("1")
        elif finding.status == DataQualityFindingStatus.WARNING:
            points += Decimal("0.5")
    result = (points / Decimal(len(findings))) * Decimal("100")
    return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


_BUSINESS_SIGNAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "risk": re.compile(
        r"\b(risque|risques|risk|risks|critique|critical|substantiel|substantial)\b",
        re.IGNORECASE,
    ),
    "delay": re.compile(
        r"\b(retard\w*|delayed|overdue|postponed|late(?:\s+(?:submission|delivery))?)\b",
        re.IGNORECASE,
    ),
    "governance": re.compile(
        r"\b(vacant\w*|non pourvu\w*|responsab\w*|organigramme|gouvernance|governance)\b",
        re.IGNORECASE,
    ),
    "restructuring": re.compile(
        r"\b(restructur\w*|réalloc\w*|realloc\w*|annul\w*|cancelled|canceled)\b",
        re.IGNORECASE,
    ),
    "target_result": re.compile(
        r"\b(cible\w*|target\w*|atteint\w*|achieved|partiellement|partially)\b",
        re.IGNORECASE,
    ),
}


def _business_signal_snapshot(
    snapshots: list[tuple[Document, DocumentVersion | None]],
) -> dict[str, object]:
    """Compute a transparent heuristic signal, separate from technical quality."""

    category_counts = {name: 0 for name in _BUSINESS_SIGNAL_PATTERNS}
    documents_with_signals = 0
    analyzed_documents = 0
    for _document, version in snapshots:
        if version is None or version.processing_status != ProcessingStatus.PROCESSED:
            continue
        text = (version.extracted_text or "")[:5_000_000]
        if not text.strip():
            continue
        analyzed_documents += 1
        document_has_signal = False
        for name, pattern in _BUSINESS_SIGNAL_PATTERNS.items():
            count = min(100, len(pattern.findall(text)))
            category_counts[name] += count
            document_has_signal = document_has_signal or count > 0
        if document_has_signal:
            documents_with_signals += 1

    total_mentions = sum(category_counts.values())
    coverage_pct = _percentage(documents_with_signals, analyzed_documents)
    normalized_mentions = min(
        1.0,
        total_mentions / max(1, analyzed_documents * 20),
    )
    attention_index = round(
        min(100.0, (coverage_pct * 0.35) + (normalized_mentions * 100 * 0.65)),
        2,
    )
    if analyzed_documents == 0:
        status = "not_assessed"
    elif attention_index >= 75:
        status = "very_high"
    elif attention_index >= 50:
        status = "high"
    elif attention_index >= 25:
        status = "moderate"
    else:
        status = "low"

    return {
        "kind": "heuristic_attention_signal",
        "status": status,
        "attention_index": attention_index,
        "higher_means_more_review_needed": True,
        "analyzed_documents": analyzed_documents,
        "documents_with_signals": documents_with_signals,
        "document_coverage_pct": coverage_pct,
        "total_mentions": total_mentions,
        "category_counts": category_counts,
        "disclaimer": (
            "Heuristic documentary signal only; it is not a compliance decision "
            "or a business-quality score."
        ),
    }


def _status_counts(findings: list[FindingSpec]) -> dict[str, int]:
    counts = Counter(finding.status.value for finding in findings)
    return {
        "passed": counts.get(DataQualityFindingStatus.PASSED.value, 0),
        "warning": counts.get(DataQualityFindingStatus.WARNING.value, 0),
        "failed": counts.get(DataQualityFindingStatus.FAILED.value, 0),
    }


def _raw_file_finding(
    *, settings: Settings, document: Document, version: DocumentVersion
) -> FindingSpec:
    storage = LocalRawStorage(Path(settings.raw_storage_root))
    try:
        path = storage.resolve_relative(version.storage_path)
    except StorageOperationError:
        return FindingSpec(
            rule_code="DQ_RAW_FILE_AVAILABLE",
            dimension=DataQualityDimension.VALIDITY,
            status=DataQualityFindingStatus.FAILED,
            severity=DataQualitySeverity.CRITICAL,
            message="The current raw document path is invalid.",
            document_id=document.id,
            document_version_id=version.id,
        )
    if not path.is_file():
        return FindingSpec(
            rule_code="DQ_RAW_FILE_AVAILABLE",
            dimension=DataQualityDimension.VALIDITY,
            status=DataQualityFindingStatus.FAILED,
            severity=DataQualitySeverity.CRITICAL,
            message="The current raw document file is unavailable.",
            document_id=document.id,
            document_version_id=version.id,
        )
    try:
        actual_size = path.stat().st_size
    except OSError:
        return FindingSpec(
            rule_code="DQ_RAW_FILE_AVAILABLE",
            dimension=DataQualityDimension.VALIDITY,
            status=DataQualityFindingStatus.FAILED,
            severity=DataQualitySeverity.CRITICAL,
            message="The current raw document file cannot be inspected.",
            document_id=document.id,
            document_version_id=version.id,
        )
    if actual_size != version.file_size_bytes:
        return FindingSpec(
            rule_code="DQ_RAW_FILE_SIZE_CONSISTENT",
            dimension=DataQualityDimension.VALIDITY,
            status=DataQualityFindingStatus.FAILED,
            severity=DataQualitySeverity.HIGH,
            message="The stored raw file size does not match its database metadata.",
            document_id=document.id,
            document_version_id=version.id,
            measured_value={"actual_size_bytes": actual_size},
            threshold={"expected_size_bytes": version.file_size_bytes},
        )
    return FindingSpec(
        rule_code="DQ_RAW_FILE_AVAILABLE",
        dimension=DataQualityDimension.VALIDITY,
        status=DataQualityFindingStatus.PASSED,
        severity=DataQualitySeverity.INFO,
        message="The current raw document file is available and size-consistent.",
        document_id=document.id,
        document_version_id=version.id,
        measured_value={"file_size_bytes": actual_size},
    )


def _document_findings(
    *,
    settings: Settings,
    document: Document,
    version: DocumentVersion | None,
    actual_chunk_count: int,
    actual_chunk_characters: int,
    now: datetime,
    thresholds: QualityThresholds,
) -> list[FindingSpec]:
    findings: list[FindingSpec] = []
    if version is None:
        return [
            FindingSpec(
                rule_code="DQ_CURRENT_VERSION_PRESENT",
                dimension=DataQualityDimension.VALIDITY,
                status=DataQualityFindingStatus.FAILED,
                severity=DataQualitySeverity.CRITICAL,
                message="The active document has no matching current version.",
                document_id=document.id,
                measured_value={"current_version": document.current_version},
            )
        ]

    findings.append(
        FindingSpec(
            rule_code="DQ_CURRENT_VERSION_PRESENT",
            dimension=DataQualityDimension.VALIDITY,
            status=DataQualityFindingStatus.PASSED,
            severity=DataQualitySeverity.INFO,
            message="The active document has a valid current version.",
            document_id=document.id,
            document_version_id=version.id,
        )
    )

    required_values = {
        "original_filename": document.original_filename,
        "document_type": document.document_type.value,
        "mime_type": version.mime_type,
        "file_extension": version.file_extension,
        "checksum_sha256": version.checksum_sha256,
        "stored_filename": version.stored_filename,
    }
    missing = [name for name, value in required_values.items() if not str(value or "").strip()]
    findings.append(
        FindingSpec(
            rule_code="DQ_METADATA_COMPLETENESS",
            dimension=DataQualityDimension.COMPLETENESS,
            status=(
                DataQualityFindingStatus.FAILED
                if missing
                else DataQualityFindingStatus.PASSED
            ),
            severity=DataQualitySeverity.MEDIUM if missing else DataQualitySeverity.INFO,
            message=(
                "Required document metadata is incomplete."
                if missing
                else "Required document metadata is complete."
            ),
            document_id=document.id,
            document_version_id=version.id,
            measured_value={"missing_fields": missing},
        )
    )

    findings.append(_raw_file_finding(settings=settings, document=document, version=version))

    age_days = max(0, (now - _as_utc(version.created_at)).days)
    stale = age_days > thresholds.freshness_days
    findings.append(
        FindingSpec(
            rule_code="DQ_DOCUMENT_FRESHNESS",
            dimension=DataQualityDimension.FRESHNESS,
            status=(
                DataQualityFindingStatus.WARNING
                if stale
                else DataQualityFindingStatus.PASSED
            ),
            severity=DataQualitySeverity.MEDIUM if stale else DataQualitySeverity.INFO,
            message=(
                "The current document version is older than the configured freshness threshold."
                if stale
                else "The current document version is within the freshness threshold."
            ),
            document_id=document.id,
            document_version_id=version.id,
            measured_value={"age_days": age_days},
            threshold={"maximum_age_days": thresholds.freshness_days},
        )
    )

    if version.processing_status == ProcessingStatus.PROCESSED:
        processing_status = DataQualityFindingStatus.PASSED
        processing_severity = DataQualitySeverity.INFO
        processing_message = "The current document version was processed successfully."
    elif version.processing_status == ProcessingStatus.FAILED:
        processing_status = DataQualityFindingStatus.FAILED
        processing_severity = DataQualitySeverity.HIGH
        processing_message = "The current document version processing failed."
    else:
        processing_status = DataQualityFindingStatus.WARNING
        processing_severity = DataQualitySeverity.MEDIUM
        processing_message = "The current document version has not completed processing."
    findings.append(
        FindingSpec(
            rule_code="DQ_PROCESSING_SUCCESS",
            dimension=DataQualityDimension.RELIABILITY,
            status=processing_status,
            severity=processing_severity,
            message=processing_message,
            document_id=document.id,
            document_version_id=version.id,
            measured_value={"processing_status": version.processing_status.value},
        )
    )

    if version.processing_status == ProcessingStatus.PROCESSED:
        content_ok = bool((version.extracted_text or "").strip()) and bool(
            version.content_sha256
        )
        findings.append(
            FindingSpec(
                rule_code="DQ_EXTRACTED_CONTENT_COMPLETE",
                dimension=DataQualityDimension.COMPLETENESS,
                status=(
                    DataQualityFindingStatus.PASSED
                    if content_ok
                    else DataQualityFindingStatus.FAILED
                ),
                severity=(
                    DataQualitySeverity.INFO if content_ok else DataQualitySeverity.HIGH
                ),
                message=(
                    "Extracted content and its normalized hash are available."
                    if content_ok
                    else "Processed content or its normalized hash is missing."
                ),
                document_id=document.id,
                document_version_id=version.id,
                measured_value={
                    "has_extracted_text": bool((version.extracted_text or "").strip()),
                    "has_content_sha256": bool(version.content_sha256),
                },
            )
        )
        chunks_ok = version.chunk_count > 0 and actual_chunk_count == version.chunk_count
        findings.append(
            FindingSpec(
                rule_code="DQ_CHUNK_COUNT_CONSISTENT",
                dimension=DataQualityDimension.VALIDITY,
                status=(
                    DataQualityFindingStatus.PASSED
                    if chunks_ok
                    else DataQualityFindingStatus.FAILED
                ),
                severity=(
                    DataQualitySeverity.INFO if chunks_ok else DataQualitySeverity.HIGH
                ),
                message=(
                    "Persisted chunks match the document-version metadata."
                    if chunks_ok
                    else "Persisted chunks do not match the document-version metadata."
                ),
                document_id=document.id,
                document_version_id=version.id,
                measured_value={
                    "actual_chunk_count": actual_chunk_count,
                    "actual_chunk_characters": actual_chunk_characters,
                },
                threshold={"expected_chunk_count": version.chunk_count},
            )
        )

    return findings


def _project_findings(
    *,
    active_document_count: int,
    checksum_duplicates: list[tuple[str, int]],
    content_duplicates: list[tuple[str, int]],
    ingestion_counts: dict[str, int],
    processing_status_counts: Counter[str],
    thresholds: QualityThresholds,
) -> list[FindingSpec]:
    findings: list[FindingSpec] = []
    has_documents = active_document_count > 0
    findings.append(
        FindingSpec(
            rule_code="DQ_ACTIVE_DOCUMENTS_PRESENT",
            dimension=DataQualityDimension.COMPLETENESS,
            status=(
                DataQualityFindingStatus.PASSED
                if has_documents
                else DataQualityFindingStatus.FAILED
            ),
            severity=DataQualitySeverity.INFO if has_documents else DataQualitySeverity.HIGH,
            message=(
                "The project contains active documents."
                if has_documents
                else "The project contains no active documents to evaluate."
            ),
            measured_value={"active_documents": active_document_count},
            threshold={"minimum_active_documents": 1},
        )
    )

    findings.append(
        FindingSpec(
            rule_code="DQ_RAW_CHECKSUM_UNIQUENESS",
            dimension=DataQualityDimension.UNIQUENESS,
            status=(
                DataQualityFindingStatus.FAILED
                if checksum_duplicates
                else DataQualityFindingStatus.PASSED
            ),
            severity=(
                DataQualitySeverity.HIGH
                if checksum_duplicates
                else DataQualitySeverity.INFO
            ),
            message=(
                "Duplicate raw-file checksums exist among active current versions."
                if checksum_duplicates
                else "Active current raw-file checksums are unique within the project."
            ),
            measured_value={
                "duplicate_groups": len(checksum_duplicates),
                "affected_versions": sum(count for _value, count in checksum_duplicates),
            },
            metadata={"hashes": [value for value, _count in checksum_duplicates[:20]]},
        )
    )

    findings.append(
        FindingSpec(
            rule_code="DQ_CURATED_CONTENT_UNIQUENESS",
            dimension=DataQualityDimension.UNIQUENESS,
            status=(
                DataQualityFindingStatus.WARNING
                if content_duplicates
                else DataQualityFindingStatus.PASSED
            ),
            severity=(
                DataQualitySeverity.MEDIUM
                if content_duplicates
                else DataQualitySeverity.INFO
            ),
            message=(
                "Multiple active documents contain identical normalized content."
                if content_duplicates
                else "Normalized content is unique among processed active documents."
            ),
            measured_value={
                "duplicate_groups": len(content_duplicates),
                "affected_versions": sum(count for _value, count in content_duplicates),
            },
            metadata={"hashes": [value for value, _count in content_duplicates[:20]]},
        )
    )

    ingestion_total = sum(ingestion_counts.values())
    ingestion_errors = ingestion_counts["rejected"] + ingestion_counts["failed"]
    ingestion_rate = _percentage(ingestion_errors, ingestion_total)
    ingestion_bad = (
        ingestion_total > 0
        and ingestion_rate > thresholds.max_ingestion_error_rate_pct
    )
    findings.append(
        FindingSpec(
            rule_code="DQ_INGESTION_ERROR_RATE",
            dimension=DataQualityDimension.RELIABILITY,
            status=(
                DataQualityFindingStatus.FAILED
                if ingestion_bad
                else DataQualityFindingStatus.PASSED
            ),
            severity=DataQualitySeverity.HIGH if ingestion_bad else DataQualitySeverity.INFO,
            message=(
                "The recent ingestion error rate exceeds the configured threshold."
                if ingestion_bad
                else "The recent ingestion error rate is within the configured threshold."
            ),
            measured_value={
                "event_count": ingestion_total,
                "error_count": ingestion_errors,
                "error_rate_pct": ingestion_rate,
                "window_days": thresholds.event_window_days,
                "event_status_counts": dict(sorted(ingestion_counts.items())),
            },
            threshold={
                "maximum_error_rate_pct": thresholds.max_ingestion_error_rate_pct,
                "window_days": thresholds.event_window_days,
            },
        )
    )

    current_total = sum(processing_status_counts.values())
    failed_count = processing_status_counts.get(ProcessingStatus.FAILED.value, 0)
    failure_rate = _percentage(failed_count, current_total)
    processing_bad = (
        current_total > 0
        and failure_rate > thresholds.max_processing_failure_rate_pct
    )
    findings.append(
        FindingSpec(
            rule_code="DQ_PROCESSING_FAILURE_RATE",
            dimension=DataQualityDimension.RELIABILITY,
            status=(
                DataQualityFindingStatus.FAILED
                if processing_bad
                else DataQualityFindingStatus.PASSED
            ),
            severity=DataQualitySeverity.HIGH if processing_bad else DataQualitySeverity.INFO,
            message=(
                "The current processing failure rate exceeds the configured threshold."
                if processing_bad
                else "The current processing failure rate is within the configured threshold."
            ),
            measured_value={
                "current_versions": current_total,
                "failed_versions": failed_count,
                "failure_rate_pct": failure_rate,
                "window_days": thresholds.event_window_days,
            },
            threshold={
                "maximum_failure_rate_pct": thresholds.max_processing_failure_rate_pct,
            },
        )
    )
    return findings


def run_assessment(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    thresholds: QualityThresholds,
) -> DataQualityRun:
    """Run synchronous deterministic checks and persist a report snapshot."""
    try:
        project = get_project(db, actor=actor, project_id=project_id)
    except ProjectNotFoundError:
        raise

    repo = DataQualityRepository(db)
    run: DataQualityRun | None = None
    try:
        repo.acquire_project_lock(project_id)
        run = repo.create_run(
            project_id=project.id,
            initiated_by=actor.id,
            thresholds=thresholds.as_dict(),
        )
        db.commit()
        db.refresh(run)

        # The first commit preserves a visible RUNNING record. Reacquire the
        # transaction-scoped project lock before reading and persisting the
        # assessment snapshot so two runs for the same project do not race.
        repo.acquire_project_lock(project_id)

        now = utcnow()
        snapshots = repo.current_documents(project.id)
        business_signal = _business_signal_snapshot(snapshots)
        version_ids = [version.id for _document, version in snapshots if version is not None]
        chunk_aggregates = repo.chunk_aggregates(version_ids)
        checksum_duplicates = repo.duplicate_groups(project.id, field="checksum_sha256")
        content_duplicates = repo.duplicate_groups(project.id, field="content_sha256")
        since = now - timedelta(days=thresholds.event_window_days)
        ingestion_counts = repo.ingestion_event_counts(project.id, since)
        processing_event_counts = repo.processing_event_counts(project.id, since)
        base_counts = repo.project_document_counts(project.id)

        processing_status_counts: Counter[str] = Counter()
        document_type_counts: Counter[str] = Counter()
        total_raw_bytes = 0
        total_chunks = 0
        total_chunk_characters = 0
        stale_documents = 0
        processed_documents = 0
        findings: list[FindingSpec] = []

        for document, version in snapshots:
            document_type_counts[document.document_type.value] += 1
            actual_count, actual_characters = (
                chunk_aggregates.get(version.id, (0, 0)) if version is not None else (0, 0)
            )
            if version is not None:
                processing_status_counts[version.processing_status.value] += 1
                total_raw_bytes += version.file_size_bytes
                total_chunks += actual_count
                total_chunk_characters += actual_characters
                if version.processing_status == ProcessingStatus.PROCESSED:
                    processed_documents += 1
                age_days = max(0, (now - _as_utc(version.created_at)).days)
                if age_days > thresholds.freshness_days:
                    stale_documents += 1
            findings.extend(
                _document_findings(
                    settings=settings,
                    document=document,
                    version=version,
                    actual_chunk_count=actual_count,
                    actual_chunk_characters=actual_characters,
                    now=now,
                    thresholds=thresholds,
                )
            )

        findings.extend(
            _project_findings(
                active_document_count=len(snapshots),
                checksum_duplicates=checksum_duplicates,
                content_duplicates=content_duplicates,
                ingestion_counts=ingestion_counts,
                processing_status_counts=processing_status_counts,
                thresholds=thresholds,
            )
        )

        for spec in findings:
            finding = repo.create_finding(
                run_id=run.id,
                project_id=project.id,
                rule_code=spec.rule_code,
                dimension=spec.dimension,
                status=spec.status,
                severity=spec.severity,
                message=spec.message,
                document_id=spec.document_id,
                document_version_id=spec.document_version_id,
                measured_value=spec.measured_value,
                threshold=spec.threshold,
                metadata=spec.metadata,
            )
            if (
                spec.status == DataQualityFindingStatus.FAILED
                and spec.severity
                in {DataQualitySeverity.HIGH, DataQualitySeverity.CRITICAL}
            ):
                repo.create_alert(finding)

        counts = _status_counts(findings)
        technical_score = _score(findings)
        active_count = len(snapshots)
        metrics: dict[str, Any] = {
            **base_counts,
            "inactive_documents": base_counts["total_documents"] - base_counts["active_documents"],
            "current_versions_evaluated": len(version_ids),
            "processed_documents": processed_documents,
            "processed_ratio_pct": _percentage(processed_documents, active_count),
            "processing_status_counts": dict(sorted(processing_status_counts.items())),
            "document_type_counts": dict(sorted(document_type_counts.items())),
            "total_raw_bytes": total_raw_bytes,
            "average_raw_file_size_bytes": (
                round(total_raw_bytes / active_count, 2) if active_count else 0.0
            ),
            "total_chunks": total_chunks,
            "total_chunk_characters": total_chunk_characters,
            "average_chunks_per_processed_document": (
                round(total_chunks / processed_documents, 2) if processed_documents else 0.0
            ),
            "fresh_documents": max(0, active_count - stale_documents),
            "stale_documents": stale_documents,
            "duplicate_checksum_groups": len(checksum_duplicates),
            "duplicate_content_groups": len(content_duplicates),
            "ingestion_events": ingestion_counts,
            "processing_events": processing_event_counts,
            "event_window_days": thresholds.event_window_days,
            "technical_score": float(technical_score),
            "business_attention_signal": business_signal,
            "check_counts": counts,
        }
        repo.finish_run(
            run,
            score=technical_score,
            total=len(findings),
            passed=counts["passed"],
            warnings=counts["warning"],
            failed=counts["failed"],
            metrics=metrics,
            completed_at=utcnow(),
        )
        db.commit()
        db.refresh(run)
        return run
    except ProjectNotFoundError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Technical data-quality assessment failed for project %s", project_id)
        if run is not None:
            try:
                current = repo.get_run(project_id, run.id)
                if current is not None:
                    repo.fail_run(
                        current,
                        safe_message=QualityRunExecutionError.safe_message,
                        completed_at=utcnow(),
                    )
                    db.commit()
            except Exception:
                db.rollback()
                logger.exception("Unable to finalize failed data-quality run")
        raise QualityRunExecutionError() from exc


def list_runs(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[DataQualityRun], int]:
    get_project(db, actor=actor, project_id=project_id)
    return DataQualityRepository(db).list_runs(
        project_id=project_id, page=page, page_size=page_size
    )


def get_run(
    db: Session, *, actor: User, project_id: uuid.UUID, run_id: uuid.UUID
) -> DataQualityRun:
    get_project(db, actor=actor, project_id=project_id)
    run = DataQualityRepository(db).get_run(project_id, run_id)
    if run is None:
        raise QualityRunNotFoundError()
    return run


def latest_dashboard(
    db: Session, *, actor: User, project_id: uuid.UUID
) -> QualityDashboard:
    get_project(db, actor=actor, project_id=project_id)
    repo = DataQualityRepository(db)
    run = repo.latest_run(project_id)
    if run is None:
        raise QualityRunNotFoundError()
    return QualityDashboard(run=run, open_alerts_count=repo.open_alert_count(project_id))


def list_findings(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    page: int,
    page_size: int,
    status: DataQualityFindingStatus | None,
    severity: DataQualitySeverity | None,
    dimension: DataQualityDimension | None,
) -> tuple[list[DataQualityFinding], int]:
    get_run(db, actor=actor, project_id=project_id, run_id=run_id)
    return DataQualityRepository(db).list_findings(
        run_id=run_id,
        page=page,
        page_size=page_size,
        status=status,
        severity=severity,
        dimension=dimension,
    )


def list_alerts(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
    status: DataQualityAlertStatus | None,
    severity: DataQualitySeverity | None,
) -> tuple[list[DataQualityAlert], int]:
    get_project(db, actor=actor, project_id=project_id)
    return DataQualityRepository(db).list_alerts(
        project_id=project_id,
        page=page,
        page_size=page_size,
        status=status,
        severity=severity,
    )


def acknowledge_alert(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
) -> DataQualityAlert:
    get_project(db, actor=actor, project_id=project_id)
    repo = DataQualityRepository(db)
    alert = repo.get_alert(project_id, alert_id)
    if alert is None:
        raise QualityAlertNotFoundError()
    if alert.status == DataQualityAlertStatus.OPEN:
        alert.status = DataQualityAlertStatus.ACKNOWLEDGED
        alert.acknowledged_by = actor.id
        alert.acknowledged_at = utcnow()
        db.add(alert)
        db.commit()
        db.refresh(alert)
    return alert


def report_data(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
) -> tuple[Project, DataQualityRun, list[DataQualityFinding], list[DataQualityAlert]]:
    project = get_project(db, actor=actor, project_id=project_id)
    repo = DataQualityRepository(db)
    run = repo.get_run(project_id, run_id)
    if run is None:
        raise QualityRunNotFoundError()
    return project, run, repo.findings_for_report(run_id), repo.alerts_for_run(run_id)
