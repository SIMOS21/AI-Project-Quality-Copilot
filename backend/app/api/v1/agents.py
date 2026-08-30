"""Controlled project-quality agent endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_roles
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.agent import (
    AgentActionDecisionRequest,
    AgentActionExecutionPublic,
    AgentActionProposalPublic,
    AgentExecutionConfirmRequest,
    AgentExecutionPreparation,
    AgentExecutionRollbackRequest,
    AgentRunCancelRequest,
    AgentRunDetail,
    AgentRunPublic,
    AgentRunRequest,
)
from app.schemas.common import ResponseEnvelope
from app.services.agent_service import (
    delete_agent_run,
    AgentActionAlreadyDecidedError,
    AgentActionNotApprovedError,
    AgentActionNotFoundError,
    AgentExecutionConfirmationError,
    AgentExecutionConflictError,
    AgentExecutionNotFoundError,
    AgentProviderAuthenticationError,
    AgentProviderConfigurationError,
    AgentProviderRateLimitError,
    AgentProviderUnavailableError,
    AgentRunActiveError,
    AgentRunCancelConflictError,
    AgentRunNotCompletedError,
    AgentRunNotFoundError,
    AgentRunRetryConflictError,
    AgentServiceError,
    cancel_agent_run,
    confirm_agent_action_execution,
    create_queued_agent_run,
    decide_agent_action,
    execute_queued_agent_run,
    fail_agent_run_dispatch,
    get_agent_run_detail,
    list_agent_runs,
    prepare_agent_action_execution,
    retry_agent_run,
    rollback_agent_action_execution,
    run_quality_agent,
)
from app.services.project_service import ProjectNotFoundError
from app.workers.agent_queue import AgentQueueError, enqueue_agent_run

router = APIRouter()
_require_operator = require_roles(
    UserRole.ADMINISTRATOR,
    UserRole.PROJECT_MANAGER,
)


def _raise_agent_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, AgentProviderRateLimitError):
        status_code = http_status.HTTP_429_TOO_MANY_REQUESTS
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc,
        (
            AgentProviderConfigurationError,
            AgentProviderAuthenticationError,
            AgentProviderUnavailableError,
        ),
    ):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (AgentRunNotFoundError, AgentActionNotFoundError)):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc,
        (
            AgentActionAlreadyDecidedError,
            AgentExecutionConflictError,
            AgentRunActiveError,
            AgentRunCancelConflictError,
            AgentRunRetryConflictError,
            AgentRunNotCompletedError,
        ),
    ):
        status_code = http_status.HTTP_409_CONFLICT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, AgentExecutionConfirmationError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_ENTITY
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (AgentActionNotApprovedError, AgentExecutionNotFoundError)):
        status_code = http_status.HTTP_409_CONFLICT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, AgentServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    else:  # pragma: no cover
        raise exc
    raise HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    ) from exc


@router.post(
    "/projects/{project_id}/agents/runs",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create_run(
    project_id: uuid.UUID,
    payload: AgentRunRequest,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[AgentRunDetail]:
    configuration = {
        "period_start_year": payload.period_start_year,
        "period_end_year": payload.period_end_year,
        "document_ids": [str(value) for value in payload.document_ids],
    }
    try:
        if settings.agent_async_enabled:
            run = create_queued_agent_run(
                db,
                actor=actor,
                project_id=project_id,
                objective=payload.objective,
                mission_type=payload.mission_type,
                analysis_depth=payload.analysis_depth,
                configuration=configuration,
            )
            try:
                enqueue_agent_run(settings, run.id)
            except AgentQueueError as exc:
                fail_agent_run_dispatch(db, run_id=run.id)
                raise HTTPException(
                    status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={
                        "code": "AGENT_QUEUE_UNAVAILABLE",
                        "message": "La file d’exécution Agent est temporairement indisponible.",
                    },
                ) from exc
            response.status_code = http_status.HTTP_202_ACCEPTED
        else:
            run = run_quality_agent(
                db,
                settings=settings,
                actor=actor,
                project_id=project_id,
                objective=payload.objective,
                mission_type=payload.mission_type,
                analysis_depth=payload.analysis_depth,
                configuration=configuration,
            )
        detail = get_agent_run_detail(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run.id,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=detail)


@router.get(
    "/projects/{project_id}/agents/runs",
    response_model_exclude_none=True,
)
def list_runs(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[AgentRunPublic]]:
    try:
        items, total = list_agent_runs(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
        )
    except ProjectNotFoundError as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[AgentRunPublic.model_validate(item) for item in items],
        meta={
            "page": page,
            "page_size": page_size,
            "total": total,
            "pages": pages,
        },
    )


@router.get(
    "/projects/{project_id}/agents/runs/{run_id}",
    response_model_exclude_none=True,
)
def get_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[AgentRunDetail]:
    try:
        detail = get_agent_run_detail(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=detail)



@router.delete(
    "/projects/{project_id}/agents/runs/{run_id}",
    status_code=204,
)
def delete_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> Response:
    try:
        delete_agent_run(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
        )
    except AgentServiceError as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")

    return Response(status_code=204)


@router.post(
    "/projects/{project_id}/agents/runs/{run_id}/cancel",
    response_model_exclude_none=True,
)
def cancel_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AgentRunCancelRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[AgentRunPublic]:
    try:
        run = cancel_agent_run(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            reason=payload.reason,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=AgentRunPublic.model_validate(run))


@router.post(
    "/projects/{project_id}/agents/runs/{run_id}/retry",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def retry_run(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[AgentRunDetail]:
    try:
        run = retry_agent_run(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
        )
        if settings.agent_async_enabled:
            try:
                enqueue_agent_run(settings, run.id)
            except AgentQueueError as exc:
                fail_agent_run_dispatch(db, run_id=run.id)
                raise HTTPException(
                    status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={
                        "code": "AGENT_QUEUE_UNAVAILABLE",
                        "message": "La file d’exécution Agent est temporairement indisponible.",
                    },
                ) from exc
            response.status_code = http_status.HTTP_202_ACCEPTED
        else:
            run = execute_queued_agent_run(db, settings=settings, run_id=run.id)
        detail = get_agent_run_detail(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run.id,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=detail)


@router.patch(
    "/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/decision",
    response_model_exclude_none=True,
)
def decide(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AgentActionDecisionRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_operator),
) -> ResponseEnvelope[AgentActionProposalPublic]:
    try:
        action = decide_agent_action(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            action_id=action_id,
            decision=payload.decision,
            comment=payload.comment,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(
        data=AgentActionProposalPublic.model_validate(action)
    )


_execute_roles = require_roles(UserRole.ADMINISTRATOR, UserRole.PROJECT_MANAGER)


@router.post(
    "/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/prepare",
    response_model_exclude_none=True,
)
def prepare_execution(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(_execute_roles),
) -> ResponseEnvelope[AgentExecutionPreparation]:
    try:
        result = prepare_agent_action_execution(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            action_id=action_id,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=result)


@router.post(
    "/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/confirm",
    response_model_exclude_none=True,
)
def confirm_execution(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AgentExecutionConfirmRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_execute_roles),
) -> ResponseEnvelope[AgentActionExecutionPublic]:
    try:
        execution = confirm_agent_action_execution(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            action_id=action_id,
            confirmation_token=payload.confirmation_token,
            confirmation_phrase=payload.confirmation_phrase,
            comment=payload.comment,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=AgentActionExecutionPublic.model_validate(execution))


@router.post(
    "/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/rollback",
    response_model_exclude_none=True,
)
def rollback_execution(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: AgentExecutionRollbackRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_execute_roles),
) -> ResponseEnvelope[AgentActionExecutionPublic]:
    try:
        execution = rollback_agent_action_execution(
            db,
            actor=actor,
            project_id=project_id,
            run_id=run_id,
            action_id=action_id,
            comment=payload.comment,
        )
    except (ProjectNotFoundError, AgentServiceError) as exc:
        _raise_agent_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=AgentActionExecutionPublic.model_validate(execution))
