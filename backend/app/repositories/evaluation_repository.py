"""Persistence helpers for evaluation runs."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.evaluation import EvaluationRun, EvaluationRunStatus


class EvaluationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, run: EvaluationRun) -> EvaluationRun:
        self.db.add(run)
        self.db.flush()
        return run

    def get(self, *, project_id: uuid.UUID, run_id: uuid.UUID) -> EvaluationRun | None:
        return self.db.execute(
            select(EvaluationRun).where(
                EvaluationRun.project_id == project_id,
                EvaluationRun.id == run_id,
                EvaluationRun.status != EvaluationRunStatus.DELETED,
            )
        ).scalar_one_or_none()

    def latest(self, *, project_id: uuid.UUID) -> EvaluationRun | None:
        return self.db.execute(
            select(EvaluationRun)
            .where(
                EvaluationRun.project_id == project_id,
                EvaluationRun.status != EvaluationRunStatus.DELETED,
            )
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
            .limit(1)
        ).scalar_one_or_none()

    def list(self, *, project_id: uuid.UUID, page: int, page_size: int) -> tuple[list[EvaluationRun], int]:
        total = self.db.execute(
            select(func.count()).select_from(EvaluationRun).where(
                EvaluationRun.project_id == project_id,
                EvaluationRun.status != EvaluationRunStatus.DELETED,
            )
        ).scalar_one()
        items = list(
            self.db.execute(
                select(EvaluationRun)
                .where(
                    EvaluationRun.project_id == project_id,
                    EvaluationRun.status != EvaluationRunStatus.DELETED,
                )
                .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total
