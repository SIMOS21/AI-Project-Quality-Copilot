"""Task 007O enterprise acceptance/readiness API."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.acceptance import AcceptanceReadinessPublic
from app.schemas.common import ResponseEnvelope
from app.services.acceptance_service import acceptance_readiness
from app.services.project_service import ProjectNotFoundError

router = APIRouter()


@router.get("/projects/{project_id}/acceptance/readiness", response_model_exclude_none=True)
def readiness(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[AcceptanceReadinessPublic]:
    try:
        snapshot = acceptance_readiness(
            db,
            actor=actor,
            project_id=project_id,
            settings=settings,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "PROJECT_NOT_FOUND", "message": "Project not found."},
        ) from exc
    return ResponseEnvelope(data=snapshot)
