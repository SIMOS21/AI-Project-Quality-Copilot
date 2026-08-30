"""Task 007L corrective action management API."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_roles
from app.db.session import get_db
from app.models.corrective_action import CorrectiveActionPriority, CorrectiveActionStatus
from app.models.user import User, UserRole
from app.schemas.common import ResponseEnvelope
from app.schemas.corrective_action import (
    CorrectiveActionCreate,
    CorrectiveActionDashboard,
    CorrectiveActionEventPublic,
    CorrectiveActionEvidenceRequest,
    CorrectiveActionImportRequest,
    CorrectiveActionImportResult,
    CorrectiveActionPublic,
    CorrectiveActionTransitionRequest,
    CorrectiveActionUpdate,
)
from app.services.corrective_action_service import (
    CorrectiveActionServiceError,
    add_closure_evidence,
    corrective_action_dashboard,
    create_corrective_action,
    delete_corrective_action,
    get_corrective_action,
    import_agent_actions,
    list_action_events,
    list_corrective_actions,
    transition_corrective_action,
    update_corrective_action,
)
from app.services.project_service import ProjectArchivedError, ProjectNotFoundError

router = APIRouter()
_require_operator = require_roles(
    UserRole.ADMINISTRATOR,
    UserRole.PROJECT_MANAGER,
)


def _raise_action_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, ProjectArchivedError):
        status_code = http_status.HTTP_409_CONFLICT
        code = "PROJECT_ARCHIVED"
        message = "Archived projects cannot be modified."
    elif isinstance(exc, CorrectiveActionServiceError):
        if exc.code in {"CORRECTIVE_ACTION_NOT_FOUND", "CORRECTIVE_ACTION_SOURCE_INVALID"}:
            status_code = http_status.HTTP_404_NOT_FOUND
        elif exc.code in {
            "CORRECTIVE_ACTION_TRANSITION_INVALID",
            "CORRECTIVE_ACTION_CLOSURE_EVIDENCE_REQUIRED",
        }:
            status_code = http_status.HTTP_409_CONFLICT
        else:
            status_code = http_status.HTTP_422_UNPROCESSABLE_ENTITY
        code = exc.code
        message = exc.safe_message
    else:  # pragma: no cover
        raise exc
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message}) from exc


@router.get("/projects/{project_id}/actions", response_model_exclude_none=True)
def list_actions(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    status: CorrectiveActionStatus | None = Query(default=None),
    priority: CorrectiveActionPriority | None = Query(default=None),
    owner_id: uuid.UUID | None = Query(default=None),
    overdue: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[CorrectiveActionPublic]]:
    try:
        items, total = list_corrective_actions(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
            status=status,
            priority=priority,
            owner_id=owner_id,
            overdue=overdue,
            search=search,
        )
    except (ProjectNotFoundError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=items,
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get("/projects/{project_id}/actions/dashboard", response_model_exclude_none=True)
def dashboard(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[CorrectiveActionDashboard]:
    try:
        data = corrective_action_dashboard(db, actor=actor, project_id=project_id)
    except (ProjectNotFoundError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.post(
    "/projects/{project_id}/actions",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create_action(
    project_id: uuid.UUID,
    payload: CorrectiveActionCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[CorrectiveActionPublic]:
    try:
        data = create_corrective_action(db, actor=actor, project_id=project_id, payload=payload)
    except (ProjectNotFoundError, ProjectArchivedError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.post(
    "/projects/{project_id}/actions/import-agent",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def import_from_agent(
    project_id: uuid.UUID,
    payload: CorrectiveActionImportRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[CorrectiveActionImportResult]:
    try:
        data = import_agent_actions(
            db,
            actor=actor,
            project_id=project_id,
            run_id=payload.run_id,
        )
    except (ProjectNotFoundError, ProjectArchivedError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.get("/projects/{project_id}/actions/{action_id}", response_model_exclude_none=True)
def get_action(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[CorrectiveActionPublic]:
    try:
        data = get_corrective_action(db, actor=actor, project_id=project_id, action_id=action_id)
    except (ProjectNotFoundError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.delete(
    "/projects/{project_id}/actions/{action_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
def delete_action(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> Response:
    try:
        delete_corrective_action(
            db,
            actor=actor,
            project_id=project_id,
            action_id=action_id,
        )
    except (
        ProjectNotFoundError,
        ProjectArchivedError,
        CorrectiveActionServiceError,
    ) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")

    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.patch("/projects/{project_id}/actions/{action_id}", response_model_exclude_none=True)
def update_action(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[CorrectiveActionPublic]:
    try:
        data = update_corrective_action(
            db,
            actor=actor,
            project_id=project_id,
            action_id=action_id,
            payload=payload,
        )
    except (ProjectNotFoundError, ProjectArchivedError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.post(
    "/projects/{project_id}/actions/{action_id}/transition",
    response_model_exclude_none=True,
)
def transition_action(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionTransitionRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[CorrectiveActionPublic]:
    try:
        data = transition_corrective_action(
            db,
            actor=actor,
            project_id=project_id,
            action_id=action_id,
            payload=payload,
        )
    except (ProjectNotFoundError, ProjectArchivedError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.post(
    "/projects/{project_id}/actions/{action_id}/evidence",
    response_model_exclude_none=True,
)
def add_evidence(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionEvidenceRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[CorrectiveActionPublic]:
    try:
        data = add_closure_evidence(
            db,
            actor=actor,
            project_id=project_id,
            action_id=action_id,
            payload=payload,
        )
    except (ProjectNotFoundError, ProjectArchivedError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=data)


@router.get(
    "/projects/{project_id}/actions/{action_id}/events",
    response_model_exclude_none=True,
)
def events(
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[CorrectiveActionEventPublic]]:
    try:
        items = list_action_events(db, actor=actor, project_id=project_id, action_id=action_id)
    except (ProjectNotFoundError, CorrectiveActionServiceError) as exc:
        _raise_action_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=[CorrectiveActionEventPublic.model_validate(item) for item in items])
