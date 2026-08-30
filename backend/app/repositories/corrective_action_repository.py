"""Persistence helpers for Task 007L corrective actions."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.corrective_action import (
    CorrectiveAction,
    CorrectiveActionEvent,
    CorrectiveActionPriority,
    CorrectiveActionStatus,
)


class CorrectiveActionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, action: CorrectiveAction) -> CorrectiveAction:
        self.db.add(action)
        self.db.flush()
        return action

    def get(self, *, project_id: uuid.UUID, action_id: uuid.UUID) -> CorrectiveAction | None:
        return self.db.execute(
            select(CorrectiveAction).where(
                CorrectiveAction.id == action_id,
                CorrectiveAction.project_id == project_id,
            )
        ).scalar_one_or_none()

    def get_for_update(
        self, *, project_id: uuid.UUID, action_id: uuid.UUID
    ) -> CorrectiveAction | None:
        return self.db.execute(
            select(CorrectiveAction)
            .where(
                CorrectiveAction.id == action_id,
                CorrectiveAction.project_id == project_id,
            )
            .with_for_update()
        ).scalar_one_or_none()

    def source_proposal_exists(self, proposal_id: uuid.UUID) -> bool:
        return (
            self.db.execute(
                select(CorrectiveAction.id).where(
                    CorrectiveAction.source_proposal_id == proposal_id
                )
            ).scalar_one_or_none()
            is not None
        )

    def list(
        self,
        *,
        project_id: uuid.UUID,
        page: int,
        page_size: int,
        status: CorrectiveActionStatus | None,
        priority: CorrectiveActionPriority | None,
        owner_id: uuid.UUID | None,
        overdue: bool | None,
        search: str | None,
    ) -> tuple[list[CorrectiveAction], int]:
        filters = [CorrectiveAction.project_id == project_id]
        if status is None:
            filters.append(CorrectiveAction.status != CorrectiveActionStatus.DELETED)
        if status is not None:
            filters.append(CorrectiveAction.status == status)
        if priority is not None:
            filters.append(CorrectiveAction.priority == priority)
        if owner_id is not None:
            filters.append(CorrectiveAction.owner_id == owner_id)
        if overdue is not None:
            active = CorrectiveAction.status.not_in(
                [
                    CorrectiveActionStatus.COMPLETED,
                    CorrectiveActionStatus.VERIFIED,
                    CorrectiveActionStatus.CANCELLED,
                ]
            )
            overdue_filter = CorrectiveAction.due_date < date.today()
            if overdue:
                filters.append(active & overdue_filter)
            else:
                filters.append(
                    or_(
                        CorrectiveAction.due_date.is_(None),
                        CorrectiveAction.due_date >= date.today(),
                        ~active,
                    )
                )
        if search:
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    CorrectiveAction.title.ilike(term),
                    CorrectiveAction.description.ilike(term),
                    CorrectiveAction.owner_label.ilike(term),
                )
            )

        total = int(
            self.db.execute(
                select(func.count()).select_from(CorrectiveAction).where(*filters)
            ).scalar_one()
        )
        rows = list(
            self.db.execute(
                select(CorrectiveAction)
                .where(*filters)
                .order_by(
                    CorrectiveAction.due_date.is_(None),
                    CorrectiveAction.due_date.asc(),
                    CorrectiveAction.created_at.desc(),
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return rows, total

    def all_for_dashboard(self, project_id: uuid.UUID) -> list[CorrectiveAction]:
        return list(
            self.db.execute(
                select(CorrectiveAction).where(
                    CorrectiveAction.project_id == project_id,
                    CorrectiveAction.status != CorrectiveActionStatus.DELETED,
                )
            ).scalars()
        )

    def add_event(
        self,
        *,
        action_id: uuid.UUID,
        project_id: uuid.UUID,
        actor_id: uuid.UUID | None,
        event_type: str,
        event_data: dict[str, object] | None = None,
    ) -> CorrectiveActionEvent:
        event = CorrectiveActionEvent(
            action_id=action_id,
            project_id=project_id,
            actor_id=actor_id,
            event_type=event_type,
            event_data=event_data or {},
        )
        self.db.add(event)
        self.db.flush()
        return event

    def events(self, *, project_id: uuid.UUID, action_id: uuid.UUID) -> list[CorrectiveActionEvent]:
        return list(
            self.db.execute(
                select(CorrectiveActionEvent)
                .where(
                    CorrectiveActionEvent.project_id == project_id,
                    CorrectiveActionEvent.action_id == action_id,
                )
                .order_by(CorrectiveActionEvent.created_at.asc(), CorrectiveActionEvent.id.asc())
            ).scalars()
        )
