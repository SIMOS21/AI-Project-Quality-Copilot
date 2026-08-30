"""Persistence helpers for Task 007M security audit events."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.governance import SecurityAuditEvent


class GovernanceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, event: SecurityAuditEvent) -> SecurityAuditEvent:
        self.db.add(event)
        self.db.flush()
        return event

    def list_events(
        self,
        *,
        project_id: uuid.UUID,
        page: int,
        page_size: int,
    ) -> tuple[list[SecurityAuditEvent], int]:
        predicate = SecurityAuditEvent.project_id == project_id
        total = self.db.execute(
            select(func.count()).select_from(SecurityAuditEvent).where(predicate)
        ).scalar_one()
        items = list(
            self.db.execute(
                select(SecurityAuditEvent)
                .where(predicate)
                .order_by(SecurityAuditEvent.created_at.desc(), SecurityAuditEvent.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def count_since(
        self,
        *,
        project_id: uuid.UUID,
        since: datetime,
        failures_only: bool = False,
    ) -> int:
        query = select(func.count()).select_from(SecurityAuditEvent).where(
            SecurityAuditEvent.project_id == project_id,
            SecurityAuditEvent.created_at >= since,
        )
        if failures_only:
            query = query.where(SecurityAuditEvent.status_code >= 400)
        return int(self.db.execute(query).scalar_one())
