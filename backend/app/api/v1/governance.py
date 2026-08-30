"""Task 007M enterprise security and governance API."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ResponseEnvelope
from app.schemas.governance import GovernancePosturePublic, SecurityAuditEventPublic
from app.services.governance_service import governance_posture, list_security_audit_events

router = APIRouter()


@router.get("/projects/{project_id}/governance", response_model_exclude_none=True)
def posture(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[GovernancePosturePublic]:
    return ResponseEnvelope(
        data=governance_posture(db, actor=actor, project_id=project_id, settings=settings)
    )


@router.get("/projects/{project_id}/governance/audit", response_model_exclude_none=True)
def audit_events(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[SecurityAuditEventPublic]]:
    items, total = list_security_audit_events(
        db, actor=actor, project_id=project_id, page=page, page_size=page_size
    )
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=items,
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )
