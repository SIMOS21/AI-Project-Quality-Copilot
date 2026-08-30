"""Persistence and aggregation for LLM telemetry events."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.llm_telemetry import LLMCallEvent


class LLMTelemetryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, event: LLMCallEvent) -> LLMCallEvent:
        self.db.add(event)
        self.db.flush()
        return event

    def list_since(
        self,
        *,
        project_id: uuid.UUID,
        since: datetime,
        limit: int = 5_000,
    ) -> list[LLMCallEvent]:
        return list(
            self.db.execute(
                select(LLMCallEvent)
                .where(
                    LLMCallEvent.project_id == project_id,
                    LLMCallEvent.created_at >= since,
                )
                .order_by(LLMCallEvent.created_at.desc())
                .limit(limit)
            ).scalars()
        )
