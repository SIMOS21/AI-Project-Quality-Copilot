"""Project embedding-index endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.embeddings.base import (
    EmbeddingProviderAuthenticationError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingProviderRateLimitError,
    EmbeddingProviderUnavailableError,
)
from app.models.user import User
from app.schemas.common import ResponseEnvelope
from app.schemas.embedding import (
    EmbeddingIndexRequest,
    EmbeddingIndexStatusPublic,
    EmbeddingRunPublic,
)
from app.services.embedding_service import (
    EmbeddingDocumentNotFoundError,
    EmbeddingDocumentNotProcessedError,
    EmbeddingInputTooLargeError,
    EmbeddingLimitExceededError,
    EmbeddingRunNotFoundError,
    EmbeddingServiceError,
    get_embedding_run,
    get_index_status,
    list_embedding_runs,
    run_indexing,
)
from app.services.project_service import ProjectArchivedError, ProjectNotFoundError

router = APIRouter()


def _raise_service_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, ProjectArchivedError):
        status_code = http_status.HTTP_409_CONFLICT
        code = "PROJECT_ARCHIVED"
        message = "Archived projects cannot be reindexed."
    elif isinstance(exc, (EmbeddingRunNotFoundError, EmbeddingDocumentNotFoundError)):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EmbeddingDocumentNotProcessedError):
        status_code = http_status.HTTP_409_CONFLICT
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc,
        (EmbeddingProviderConfigurationError, EmbeddingProviderAuthenticationError),
    ):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EmbeddingProviderRateLimitError):
        status_code = http_status.HTTP_429_TOO_MANY_REQUESTS
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EmbeddingProviderUnavailableError):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EmbeddingProviderError):
        status_code = http_status.HTTP_502_BAD_GATEWAY
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (EmbeddingLimitExceededError, EmbeddingInputTooLargeError)):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, EmbeddingServiceError):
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
    "/projects/{project_id}/embeddings/runs",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create_embedding_run(
    project_id: uuid.UUID,
    payload: EmbeddingIndexRequest | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[EmbeddingRunPublic]:
    request = payload or EmbeddingIndexRequest()
    try:
        run = run_indexing(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            force=request.force,
            document_id=request.document_id,
            version_number=request.version_number,
        )
    except (
        ProjectNotFoundError,
        ProjectArchivedError,
        EmbeddingServiceError,
        EmbeddingProviderError,
    ) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=EmbeddingRunPublic.model_validate(run))


@router.get(
    "/projects/{project_id}/embeddings/status",
    response_model_exclude_none=True,
)
def embedding_status(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[EmbeddingIndexStatusPublic]:
    try:
        status = get_index_status(
            db, settings=settings, actor=actor, project_id=project_id
        )
    except ProjectNotFoundError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    last = (
        EmbeddingRunPublic.model_validate(status.last_completed_run)
        if status.last_completed_run
        else None
    )
    return ResponseEnvelope(
        data=EmbeddingIndexStatusPublic(
            project_id=status.project_id,
            provider=status.provider,
            model=status.model,
            dimensions=status.dimensions,
            provider_configured=status.provider_configured,
            eligible_chunks=status.eligible_chunks,
            indexed_chunks=status.indexed_chunks,
            pending_chunks=status.pending_chunks,
            coverage_pct=status.coverage_pct,
            last_completed_run=last,
        )
    )


@router.get(
    "/projects/{project_id}/embeddings/runs",
    response_model_exclude_none=True,
)
def embedding_runs(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[EmbeddingRunPublic]]:
    try:
        runs, total = list_embedding_runs(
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
        data=[EmbeddingRunPublic.model_validate(run) for run in runs],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get(
    "/projects/{project_id}/embeddings/runs/{run_id}",
    response_model_exclude_none=True,
)
def embedding_run_detail(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[EmbeddingRunPublic]:
    try:
        run = get_embedding_run(
            db, actor=actor, project_id=project_id, run_id=run_id
        )
    except (ProjectNotFoundError, EmbeddingRunNotFoundError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=EmbeddingRunPublic.model_validate(run))
