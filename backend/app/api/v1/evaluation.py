"""Project-scoped RAG/LLM benchmark and business quality intelligence endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_roles
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.common import ResponseEnvelope
from app.schemas.evaluation import EvaluationRunPublic, EvaluationRunRequest, QualityIntelligencePublic
from app.services.evaluation_service import (
    EvaluationRunNotFoundError,
    EvaluationServiceError,
    EvaluationSuiteEmptyError,
    build_quality_intelligence,
    delete_evaluation,
    get_evaluation,
    latest_evaluation,
    list_evaluations,
    run_evaluation,
)
from app.services.project_service import ProjectNotFoundError

router = APIRouter()

_require_operator = require_roles(
    UserRole.ADMINISTRATOR,
    UserRole.PROJECT_MANAGER,
)


def _raise_service_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, EvaluationRunNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EvaluationSuiteEmptyError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EvaluationServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    else:
        raise exc
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message}) from exc


@router.post("/projects/{project_id}/evaluation/runs", status_code=http_status.HTTP_201_CREATED)
def create_evaluation_run(
    project_id: uuid.UUID,
    payload: EvaluationRunRequest | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[EvaluationRunPublic]:
    try:
        run = run_evaluation(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            request=payload or EvaluationRunRequest(),
        )
    except (ProjectNotFoundError, EvaluationServiceError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=EvaluationRunPublic.model_validate(run))


@router.get("/projects/{project_id}/evaluation/runs/latest")
def latest_run(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[EvaluationRunPublic]:
    try:
        run = latest_evaluation(db, actor=actor, project_id=project_id)
    except (ProjectNotFoundError, EvaluationRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=EvaluationRunPublic.model_validate(run))


@router.get("/projects/{project_id}/evaluation/runs")
def runs(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[EvaluationRunPublic]]:
    try:
        items, total = list_evaluations(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
        )
    except ProjectNotFoundError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[EvaluationRunPublic.model_validate(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.delete(
    "/projects/{project_id}/evaluation/runs/{run_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
def delete_evaluation_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> Response:
    try:
        delete_evaluation(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
        )
    except (
        ProjectNotFoundError,
        EvaluationRunNotFoundError,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")

    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/evaluation/quality-intelligence")
def quality_intelligence(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[QualityIntelligencePublic]:
    try:
        result = build_quality_intelligence(db, actor=actor, project_id=project_id)
    except ProjectNotFoundError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=QualityIntelligencePublic.model_validate(result))


@router.get("/projects/{project_id}/evaluation/runs/{run_id}/report")
def evaluation_report(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Response:
    try:
        run = get_evaluation(db, actor=actor, project_id=project_id, run_id=run_id)
    except (ProjectNotFoundError, EvaluationRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    payload = EvaluationRunPublic.model_validate(run).model_dump(mode="json")
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    filename = f"evaluation-{run.id}.json"
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
