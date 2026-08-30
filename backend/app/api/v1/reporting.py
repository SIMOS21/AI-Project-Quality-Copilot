"""Professional reporting API (Task 007N)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ResponseEnvelope
from app.schemas.reporting import ProfessionalReportPreview
from app.services.project_service import ProjectNotFoundError
from app.services.reporting_service import (
    build_professional_report,
    render_report,
    report_filename,
)

router = APIRouter()


@router.get("/projects/{project_id}/reports/preview")
def preview_report(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ProfessionalReportPreview]:
    try:
        report = build_professional_report(
            db,
            actor=actor,
            project_id=project_id,
            settings=settings,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROJECT_NOT_FOUND", "message": "Project not found."}) from exc
    return ResponseEnvelope(data=report)


@router.get("/projects/{project_id}/reports/export/{format_}")
def export_report(
    project_id: uuid.UUID,
    format_: Literal["pdf", "docx", "json"],
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    try:
        report = build_professional_report(
            db,
            actor=actor,
            project_id=project_id,
            settings=settings,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "PROJECT_NOT_FOUND", "message": "Project not found."}) from exc
    content, media_type = render_report(report, format_)
    filename = report_filename(report, format_)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Version": report.report_version,
        },
    )
