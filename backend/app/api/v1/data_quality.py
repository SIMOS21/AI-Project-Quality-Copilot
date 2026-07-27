"""Technical data-quality endpoints for ingestion and curated processing."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.db.session import get_db
from app.models.data_quality import (
    DataQualityAlertStatus,
    DataQualityDimension,
    DataQualityFindingStatus,
    DataQualitySeverity,
)
from app.models.user import User
from app.schemas.common import ResponseEnvelope
from app.schemas.data_quality import (
    DataQualityAlertPublic,
    DataQualityDashboardPublic,
    DataQualityFindingPublic,
    DataQualityReportProject,
    DataQualityReportPublic,
    DataQualityRunPublic,
    DataQualityRunRequest,
)
from app.services.data_quality_service import (
    DataQualityServiceError,
    QualityAlertNotFoundError,
    QualityRunExecutionError,
    QualityRunNotFoundError,
    QualityThresholds,
    acknowledge_alert,
    get_run,
    latest_dashboard,
    list_alerts,
    list_findings,
    list_runs,
    report_data,
    run_assessment,
)
from app.services.project_service import ProjectNotFoundError

router = APIRouter()


def _raise_service_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, QualityRunNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, QualityAlertNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, QualityRunExecutionError):
        status_code = http_status.HTTP_500_INTERNAL_SERVER_ERROR
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, DataQualityServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    else:  # pragma: no cover - callers only pass known service errors
        raise exc
    raise HTTPException(
        status_code=status_code, detail={"code": code, "message": message}
    ) from exc


def _thresholds(payload: DataQualityRunRequest, settings: Settings) -> QualityThresholds:
    return QualityThresholds(
        freshness_days=payload.freshness_days or settings.quality_freshness_days,
        event_window_days=payload.event_window_days or settings.quality_event_window_days,
        max_ingestion_error_rate_pct=(
            payload.max_ingestion_error_rate_pct
            if payload.max_ingestion_error_rate_pct is not None
            else settings.quality_max_ingestion_error_rate_pct
        ),
        max_processing_failure_rate_pct=(
            payload.max_processing_failure_rate_pct
            if payload.max_processing_failure_rate_pct is not None
            else settings.quality_max_processing_failure_rate_pct
        ),
    )


@router.post(
    "/projects/{project_id}/data-quality/runs",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create_run(
    project_id: uuid.UUID,
    payload: DataQualityRunRequest | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[DataQualityRunPublic]:
    request = payload or DataQualityRunRequest()
    try:
        run = run_assessment(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            thresholds=_thresholds(request, settings),
        )
    except (ProjectNotFoundError, DataQualityServiceError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=DataQualityRunPublic.model_validate(run))


@router.get("/projects/{project_id}/data-quality/runs", response_model_exclude_none=True)
def runs(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DataQualityRunPublic]]:
    try:
        items, total = list_runs(
            db, actor=actor, project_id=project_id, page=page, page_size=page_size
        )
    except ProjectNotFoundError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[DataQualityRunPublic.model_validate(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get(
    "/projects/{project_id}/data-quality/runs/{run_id}",
    response_model_exclude_none=True,
)
def run_detail(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DataQualityRunPublic]:
    try:
        run = get_run(db, actor=actor, project_id=project_id, run_id=run_id)
    except (ProjectNotFoundError, QualityRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=DataQualityRunPublic.model_validate(run))


@router.get(
    "/projects/{project_id}/data-quality/runs/{run_id}/findings",
    response_model_exclude_none=True,
)
def findings(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    finding_status: DataQualityFindingStatus | None = Query(default=None, alias="status"),
    severity: DataQualitySeverity | None = Query(default=None),
    dimension: DataQualityDimension | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DataQualityFindingPublic]]:
    try:
        items, total = list_findings(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            page=page,
            page_size=page_size,
            status=finding_status,
            severity=severity,
            dimension=dimension,
        )
    except (ProjectNotFoundError, QualityRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[DataQualityFindingPublic.model_validate(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get(
    "/projects/{project_id}/data-quality/dashboard/latest",
    response_model_exclude_none=True,
)
def dashboard(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DataQualityDashboardPublic]:
    try:
        result = latest_dashboard(db, actor=actor, project_id=project_id)
    except (ProjectNotFoundError, QualityRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    run_public = DataQualityRunPublic.model_validate(result.run)
    return ResponseEnvelope(
        data=DataQualityDashboardPublic(
            latest_run=run_public,
            open_alerts_count=result.open_alerts_count,
            metrics=result.run.metrics or {},
        )
    )


@router.get(
    "/projects/{project_id}/data-quality/alerts",
    response_model_exclude_none=True,
)
def alerts(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    alert_status: DataQualityAlertStatus | None = Query(default=None, alias="status"),
    severity: DataQualitySeverity | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DataQualityAlertPublic]]:
    try:
        items, total = list_alerts(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
            status=alert_status,
            severity=severity,
        )
    except ProjectNotFoundError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[DataQualityAlertPublic.model_validate(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.patch(
    "/projects/{project_id}/data-quality/alerts/{alert_id}/acknowledge",
    response_model_exclude_none=True,
)
def acknowledge(
    project_id: uuid.UUID,
    alert_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DataQualityAlertPublic]:
    try:
        alert = acknowledge_alert(
            db, actor=actor, project_id=project_id, alert_id=alert_id
        )
    except (ProjectNotFoundError, QualityAlertNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=DataQualityAlertPublic.model_validate(alert))


@router.get(
    "/projects/{project_id}/data-quality/runs/{run_id}/report",
    response_model_exclude_none=True,
)
def report(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DataQualityReportPublic]:
    try:
        project, run, run_findings, run_alerts = report_data(
            db, actor=actor, project_id=project_id, run_id=run_id
        )
    except (ProjectNotFoundError, QualityRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")

    response.headers["Content-Disposition"] = (
        f'attachment; filename="technical-data-quality-{run.id}.json"'
    )
    report_public = DataQualityReportPublic(
        generated_at=utcnow(),
        project=DataQualityReportProject(
            id=project.id,
            name=project.name,
            status=project.status.value,
            knowledge_base_version=project.knowledge_base_version,
        ),
        run=DataQualityRunPublic.model_validate(run),
        metrics=run.metrics or {},
        findings=[DataQualityFindingPublic.model_validate(item) for item in run_findings],
        alerts=[DataQualityAlertPublic.model_validate(item) for item in run_alerts],
    )
    return ResponseEnvelope(data=report_public)
