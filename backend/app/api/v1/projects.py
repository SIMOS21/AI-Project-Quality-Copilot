"""Project management routes.

Kept thin: all business logic lives in `app.services.project_service`.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.permissions import require_roles
from app.db.session import get_db
from app.models.project import ProjectStatus
from app.models.user import User, UserRole
from app.schemas.common import ResponseEnvelope
from app.schemas.project import ProjectCreateRequest, ProjectPublic, ProjectUpdateRequest
from app.services.project_service import (
    ProjectArchivedError,
    ProjectNotFoundError,
    archive_project,
    create_project,
    get_project,
    list_projects,
    update_project,
)

router = APIRouter()

_DEFAULT_PAGE_SIZE = 20
_MAX_PAGE_SIZE = 100

# Project creation is restricted to administrators and project
# managers; every other authenticated role is rejected with 403
# before the route body ever runs.
_require_creator = require_roles(UserRole.ADMINISTRATOR, UserRole.PROJECT_MANAGER)


def _project_not_found() -> HTTPException:
    return HTTPException(
        status_code=http_status.HTTP_404_NOT_FOUND,
        detail={"code": "PROJECT_NOT_FOUND", "message": "Project not found."},
    )


def _project_archived() -> HTTPException:
    return HTTPException(
        status_code=http_status.HTTP_409_CONFLICT,
        detail={"code": "PROJECT_ARCHIVED", "message": "Archived projects cannot be updated."},
    )


@router.post(
    "/projects",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create(
    payload: ProjectCreateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_creator),
) -> ResponseEnvelope[ProjectPublic]:
    """Create a project. Administrator or project manager only.

    The authenticated actor always becomes `owner_id`; the request
    schema has no `owner_id` field for a caller to supply.
    """
    project = create_project(
        db,
        actor=actor,
        name=payload.name,
        description=payload.description,
        status=payload.status,
    )
    return ResponseEnvelope(data=ProjectPublic.model_validate(project))


@router.get("/projects", response_model_exclude_none=True)
def list_all(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=_DEFAULT_PAGE_SIZE, ge=1, le=_MAX_PAGE_SIZE),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=255),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[ProjectPublic]]:
    """List projects visible to the current user.

    Administrators see every project; project managers see only
    projects they own; every other role receives an empty list
    (HTTP 200, not 403) — the endpoint is open to any authenticated
    user, and having no accessible projects is not an authorization
    failure.
    """
    projects, total = list_projects(
        db,
        actor=actor,
        page=page,
        page_size=page_size,
        status=status_filter,
        search=search,
    )
    pages = (total + page_size - 1) // page_size if total else 0
    meta = {"page": page, "page_size": page_size, "total": total, "pages": pages}
    data = [ProjectPublic.model_validate(project) for project in projects]
    return ResponseEnvelope(data=data, meta=meta)


@router.get("/projects/{project_id}", response_model_exclude_none=True)
def get_one(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[ProjectPublic]:
    """Fetch a single project.

    Administrators can read any project; anyone else only their own —
    every other case returns 404 PROJECT_NOT_FOUND, whether the
    project truly doesn't exist or simply isn't the caller's, so the
    response never reveals which.
    """
    try:
        project = get_project(db, actor=actor, project_id=project_id)
    except ProjectNotFoundError as exc:
        raise _project_not_found() from exc

    return ResponseEnvelope(data=ProjectPublic.model_validate(project))


@router.patch("/projects/{project_id}", response_model_exclude_none=True)
def update(
    project_id: uuid.UUID,
    payload: ProjectUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[ProjectPublic]:
    """Update a project's name, description, and/or status.

    Status may only move between `draft` and `active` here —
    `archived` is rejected by the request schema itself. An archived
    project cannot be updated at all (409 PROJECT_ARCHIVED).
    `owner_id` and `knowledge_base_version` can never be changed
    through this endpoint.
    """
    try:
        project = update_project(
            db,
            actor=actor,
            project_id=project_id,
            name=payload.name,
            description=payload.description,
            status=payload.status,
            fields_provided=payload.model_fields_set,
        )
    except ProjectNotFoundError as exc:
        raise _project_not_found() from exc
    except ProjectArchivedError as exc:
        raise _project_archived() from exc

    return ResponseEnvelope(data=ProjectPublic.model_validate(project))


@router.delete("/projects/{project_id}", status_code=http_status.HTTP_204_NO_CONTENT)
def archive(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Response:
    """Archive (soft-delete) a project. Idempotent; the row is never deleted."""
    try:
        archive_project(db, actor=actor, project_id=project_id)
    except ProjectNotFoundError as exc:
        raise _project_not_found() from exc

    return Response(status_code=http_status.HTTP_204_NO_CONTENT)
