"""Task 007L corrective action management business logic."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models.agent import AgentActionProposal, AgentActionStatus, AgentRun, AgentRunStatus, AgentSeverity
from app.models.corrective_action import (
    CorrectiveAction,
    CorrectiveActionPriority,
    CorrectiveActionSource,
    CorrectiveActionStatus,
)
from app.models.project import ProjectStatus
from app.models.user import User
from app.repositories.corrective_action_repository import CorrectiveActionRepository
from app.schemas.corrective_action import (
    CorrectiveActionCreate,
    CorrectiveActionDashboard,
    CorrectiveActionEvidenceRequest,
    CorrectiveActionImportResult,
    CorrectiveActionPublic,
    CorrectiveActionTransitionRequest,
    CorrectiveActionUpdate,
)
from app.services.project_service import ProjectArchivedError, ProjectNotFoundError, get_project


class CorrectiveActionServiceError(Exception):
    code = "CORRECTIVE_ACTION_ERROR"
    safe_message = "The corrective action request could not be processed."


class CorrectiveActionNotFoundError(CorrectiveActionServiceError):
    code = "CORRECTIVE_ACTION_NOT_FOUND"
    safe_message = "Corrective action not found."


class CorrectiveActionTransitionError(CorrectiveActionServiceError):
    code = "CORRECTIVE_ACTION_TRANSITION_INVALID"
    safe_message = "This corrective action status transition is not allowed."


class CorrectiveActionClosureEvidenceRequiredError(CorrectiveActionServiceError):
    code = "CORRECTIVE_ACTION_CLOSURE_EVIDENCE_REQUIRED"
    safe_message = "Add at least one closure evidence item before completing this action."


class CorrectiveActionSourceError(CorrectiveActionServiceError):
    code = "CORRECTIVE_ACTION_SOURCE_INVALID"
    safe_message = "The requested Agent source is not available for this project."


class CorrectiveActionOwnerError(CorrectiveActionServiceError):
    code = "CORRECTIVE_ACTION_OWNER_INVALID"
    safe_message = "The selected owner does not exist or is inactive."


_ACTIVE_STATUSES = {
    CorrectiveActionStatus.TO_VALIDATE,
    CorrectiveActionStatus.OPEN,
    CorrectiveActionStatus.IN_PROGRESS,
    CorrectiveActionStatus.BLOCKED,
}

_ALLOWED_TRANSITIONS: dict[CorrectiveActionStatus, set[CorrectiveActionStatus]] = {
    CorrectiveActionStatus.TO_VALIDATE: {CorrectiveActionStatus.OPEN, CorrectiveActionStatus.CANCELLED},
    CorrectiveActionStatus.OPEN: {
        CorrectiveActionStatus.IN_PROGRESS,
        CorrectiveActionStatus.BLOCKED,
        CorrectiveActionStatus.CANCELLED,
    },
    CorrectiveActionStatus.IN_PROGRESS: {
        CorrectiveActionStatus.BLOCKED,
        CorrectiveActionStatus.COMPLETED,
        CorrectiveActionStatus.CANCELLED,
    },
    CorrectiveActionStatus.BLOCKED: {
        CorrectiveActionStatus.IN_PROGRESS,
        CorrectiveActionStatus.CANCELLED,
    },
    CorrectiveActionStatus.COMPLETED: {
        CorrectiveActionStatus.VERIFIED,
        CorrectiveActionStatus.IN_PROGRESS,
    },
    CorrectiveActionStatus.VERIFIED: set(),
    CorrectiveActionStatus.CANCELLED: set(),
    CorrectiveActionStatus.DELETED: set(),
}


def _ensure_project(db: Session, *, actor: User, project_id: uuid.UUID, mutate: bool = False) -> None:
    project = get_project(db, actor=actor, project_id=project_id)
    if mutate and project.status == ProjectStatus.ARCHIVED:
        raise ProjectArchivedError()


def _validate_owner(db: Session, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    owner = db.get(User, owner_id)
    if owner is None or not owner.is_active:
        raise CorrectiveActionOwnerError()


def _public(action: CorrectiveAction) -> CorrectiveActionPublic:
    overdue = bool(
        action.due_date
        and action.due_date < date.today()
        and action.status in _ACTIVE_STATUSES
    )
    return CorrectiveActionPublic.model_validate(action).model_copy(update={"is_overdue": overdue})


def _priority_from_agent(severity: AgentSeverity) -> CorrectiveActionPriority:
    if severity in {AgentSeverity.CRITICAL, AgentSeverity.HIGH}:
        return CorrectiveActionPriority.P1
    if severity == AgentSeverity.MEDIUM:
        return CorrectiveActionPriority.P2
    return CorrectiveActionPriority.P3


def create_corrective_action(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    payload: CorrectiveActionCreate,
) -> CorrectiveActionPublic:
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        _validate_owner(db, payload.owner_id)
        if payload.source_finding_id is not None:
            from app.models.agent import AgentFinding

            finding = db.get(AgentFinding, payload.source_finding_id)
            if finding is None or finding.project_id != project_id:
                raise CorrectiveActionSourceError()
            source_type = CorrectiveActionSource.AGENT_FINDING
            source_run_id = finding.run_id
        else:
            source_type = CorrectiveActionSource.MANUAL
            source_run_id = None

        action = CorrectiveAction(
            project_id=project_id,
            source_type=source_type,
            source_run_id=source_run_id,
            source_finding_id=payload.source_finding_id,
            title=payload.title.strip(),
            description=payload.description.strip(),
            priority=payload.priority,
            status=CorrectiveActionStatus.TO_VALIDATE,
            owner_id=payload.owner_id,
            owner_label=payload.owner_label.strip() if payload.owner_label else None,
            due_date=payload.due_date,
            expected_result=payload.expected_result.strip() if payload.expected_result else None,
            closure_requirements=payload.closure_requirements.strip() if payload.closure_requirements else None,
            dependencies=payload.dependencies,
            risk_if_not_done=payload.risk_if_not_done.strip() if payload.risk_if_not_done else None,
            created_by=actor.id,
        )
        repo = CorrectiveActionRepository(db)
        repo.add(action)
        repo.add_event(
            action_id=action.id,
            project_id=project_id,
            actor_id=actor.id,
            event_type="action_created",
            event_data={"source_type": source_type.value, "priority": action.priority.value},
        )
        db.commit()
        db.refresh(action)
        return _public(action)
    except Exception:
        db.rollback()
        raise


def list_corrective_actions(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
    status: CorrectiveActionStatus | None,
    priority: CorrectiveActionPriority | None,
    owner_id: uuid.UUID | None,
    overdue: bool | None,
    search: str | None,
) -> tuple[list[CorrectiveActionPublic], int]:
    _ensure_project(db, actor=actor, project_id=project_id)
    rows, total = CorrectiveActionRepository(db).list(
        project_id=project_id,
        page=page,
        page_size=page_size,
        status=status,
        priority=priority,
        owner_id=owner_id,
        overdue=overdue,
        search=search,
    )
    return [_public(row) for row in rows], total


def get_corrective_action(
    db: Session, *, actor: User, project_id: uuid.UUID, action_id: uuid.UUID
) -> CorrectiveActionPublic:
    _ensure_project(db, actor=actor, project_id=project_id)
    action = CorrectiveActionRepository(db).get(project_id=project_id, action_id=action_id)
    if action is None or action.status == CorrectiveActionStatus.DELETED:
        raise CorrectiveActionNotFoundError()
    return _public(action)


def delete_corrective_action(
    db: Session, *, actor: User, project_id: uuid.UUID, action_id: uuid.UUID
) -> None:
    """Soft-delete an action while preserving its audit trail."""
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        repo = CorrectiveActionRepository(db)

        action = repo.get_for_update(
            project_id=project_id,
            action_id=action_id,
        )

        if action is None or action.status == CorrectiveActionStatus.DELETED:
            raise CorrectiveActionNotFoundError()

        previous = action.status
        action.status = CorrectiveActionStatus.DELETED

        repo.add_event(
            action_id=action.id,
            project_id=project_id,
            actor_id=actor.id,
            event_type="action_deleted",
            event_data={
                "from": previous.value,
                "mode": "soft_delete",
            },
        )

        db.add(action)
        db.commit()

    except Exception:
        db.rollback()
        raise


def update_corrective_action(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionUpdate,
) -> CorrectiveActionPublic:
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        repo = CorrectiveActionRepository(db)
        action = repo.get_for_update(project_id=project_id, action_id=action_id)
        if action is None or action.status == CorrectiveActionStatus.DELETED:
            raise CorrectiveActionNotFoundError()
        if "owner_id" in payload.model_fields_set:
            _validate_owner(db, payload.owner_id)

        changed: list[str] = []
        for field in (
            "title",
            "description",
            "priority",
            "owner_id",
            "owner_label",
            "due_date",
            "expected_result",
            "closure_requirements",
            "dependencies",
            "risk_if_not_done",
        ):
            if field not in payload.model_fields_set:
                continue
            value = getattr(payload, field)
            if isinstance(value, str):
                value = value.strip() or None
            if field in {"title", "description"} and value is None:
                continue
            setattr(action, field, value)
            changed.append(field)

        repo.add_event(
            action_id=action.id,
            project_id=project_id,
            actor_id=actor.id,
            event_type="action_updated",
            event_data={"fields": changed},
        )
        db.add(action)
        db.commit()
        db.refresh(action)
        return _public(action)
    except Exception:
        db.rollback()
        raise


def transition_corrective_action(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionTransitionRequest,
) -> CorrectiveActionPublic:
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        repo = CorrectiveActionRepository(db)
        action = repo.get_for_update(project_id=project_id, action_id=action_id)
        if action is None or action.status == CorrectiveActionStatus.DELETED:
            raise CorrectiveActionNotFoundError()
        target = payload.status
        if target not in _ALLOWED_TRANSITIONS[action.status]:
            raise CorrectiveActionTransitionError()
        if target == CorrectiveActionStatus.COMPLETED and not action.closure_evidence:
            raise CorrectiveActionClosureEvidenceRequiredError()

        previous = action.status
        action.status = target
        now = utcnow()
        if previous == CorrectiveActionStatus.TO_VALIDATE and target == CorrectiveActionStatus.OPEN:
            action.validated_by = actor.id
            action.validated_at = now
        if target == CorrectiveActionStatus.COMPLETED:
            action.completed_by = actor.id
            action.completed_at = now
        elif previous == CorrectiveActionStatus.COMPLETED and target == CorrectiveActionStatus.IN_PROGRESS:
            action.completed_by = None
            action.completed_at = None
            action.verified_by = None
            action.verified_at = None
        if target == CorrectiveActionStatus.VERIFIED:
            action.verified_by = actor.id
            action.verified_at = now

        repo.add_event(
            action_id=action.id,
            project_id=project_id,
            actor_id=actor.id,
            event_type="status_changed",
            event_data={
                "from": previous.value,
                "to": target.value,
                "comment": payload.comment.strip() if payload.comment else None,
            },
        )
        db.add(action)
        db.commit()
        db.refresh(action)
        return _public(action)
    except Exception:
        db.rollback()
        raise


def add_closure_evidence(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    action_id: uuid.UUID,
    payload: CorrectiveActionEvidenceRequest,
) -> CorrectiveActionPublic:
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        repo = CorrectiveActionRepository(db)
        action = repo.get_for_update(project_id=project_id, action_id=action_id)
        if action is None or action.status == CorrectiveActionStatus.DELETED:
            raise CorrectiveActionNotFoundError()
        evidence = list(action.closure_evidence or [])
        item: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "kind": payload.kind,
            "label": payload.label.strip(),
            "reference": payload.reference.strip() if payload.reference else None,
            "note": payload.note.strip() if payload.note else None,
            "added_by": str(actor.id),
            "added_at": utcnow().isoformat(),
        }
        evidence.append(item)
        action.closure_evidence = evidence
        repo.add_event(
            action_id=action.id,
            project_id=project_id,
            actor_id=actor.id,
            event_type="closure_evidence_added",
            event_data={"evidence_id": item["id"], "kind": payload.kind, "label": item["label"]},
        )
        db.add(action)
        db.commit()
        db.refresh(action)
        return _public(action)
    except Exception:
        db.rollback()
        raise


def list_action_events(
    db: Session, *, actor: User, project_id: uuid.UUID, action_id: uuid.UUID
):
    _ensure_project(db, actor=actor, project_id=project_id)
    repo = CorrectiveActionRepository(db)
    if repo.get(project_id=project_id, action_id=action_id) is None:
        raise CorrectiveActionNotFoundError()
    return repo.events(project_id=project_id, action_id=action_id)


def corrective_action_dashboard(
    db: Session, *, actor: User, project_id: uuid.UUID
) -> CorrectiveActionDashboard:
    _ensure_project(db, actor=actor, project_id=project_id)
    items = CorrectiveActionRepository(db).all_for_dashboard(project_id)
    counts = {status: 0 for status in CorrectiveActionStatus}
    for item in items:
        counts[item.status] += 1
    overdue = sum(
        1
        for item in items
        if item.due_date and item.due_date < date.today() and item.status in _ACTIVE_STATUSES
    )
    p1_active = sum(
        1 for item in items if item.priority == CorrectiveActionPriority.P1 and item.status in _ACTIVE_STATUSES
    )
    closed = counts[CorrectiveActionStatus.COMPLETED] + counts[CorrectiveActionStatus.VERIFIED]
    denominator = len(items) - counts[CorrectiveActionStatus.CANCELLED] - counts[CorrectiveActionStatus.DELETED]
    rate = round((closed / denominator) * 100, 1) if denominator else 0.0
    return CorrectiveActionDashboard(
        total=len(items),
        to_validate=counts[CorrectiveActionStatus.TO_VALIDATE],
        open=counts[CorrectiveActionStatus.OPEN],
        in_progress=counts[CorrectiveActionStatus.IN_PROGRESS],
        blocked=counts[CorrectiveActionStatus.BLOCKED],
        completed=counts[CorrectiveActionStatus.COMPLETED],
        verified=counts[CorrectiveActionStatus.VERIFIED],
        cancelled=counts[CorrectiveActionStatus.CANCELLED],
        overdue=overdue,
        p1_active=p1_active,
        completion_rate_pct=rate,
    )


def import_agent_actions(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    run_id: uuid.UUID | None,
) -> CorrectiveActionImportResult:
    try:
        _ensure_project(db, actor=actor, project_id=project_id, mutate=True)
        if run_id is None:
            run = db.execute(
                select(AgentRun)
                .where(AgentRun.project_id == project_id, AgentRun.status == AgentRunStatus.COMPLETED)
                .order_by(AgentRun.completed_at.desc(), AgentRun.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()
        else:
            run = db.get(AgentRun, run_id)
            if run is not None and (run.project_id != project_id or run.status != AgentRunStatus.COMPLETED):
                run = None
        if run is None:
            raise CorrectiveActionSourceError()

        proposals = list(
            db.execute(
                select(AgentActionProposal)
                .where(AgentActionProposal.run_id == run.id)
                .order_by(AgentActionProposal.created_at.asc())
            ).scalars()
        )
        repo = CorrectiveActionRepository(db)
        created: list[CorrectiveAction] = []
        skipped_existing = 0
        skipped_rejected = 0
        for proposal in proposals:
            if proposal.status == AgentActionStatus.REJECTED:
                skipped_rejected += 1
                continue
            if repo.source_proposal_exists(proposal.id):
                skipped_existing += 1
                continue
            data = proposal.action_payload or {}
            due_days_raw = data.get("recommended_due_days", 14)
            try:
                due_days = max(1, min(int(due_days_raw), 365))
            except (TypeError, ValueError):
                due_days = 14
            dependencies = data.get("dependencies") if isinstance(data.get("dependencies"), list) else []
            action = CorrectiveAction(
                project_id=project_id,
                source_type=CorrectiveActionSource.AGENT_PROPOSAL,
                source_run_id=run.id,
                source_proposal_id=proposal.id,
                title=proposal.title,
                description=proposal.description,
                priority=_priority_from_agent(proposal.priority),
                status=(
                    CorrectiveActionStatus.OPEN
                    if proposal.status == AgentActionStatus.APPROVED
                    else CorrectiveActionStatus.TO_VALIDATE
                ),
                owner_label=str(data.get("recommended_owner") or "Responsable à assigner")[:180],
                due_date=date.today() + timedelta(days=due_days),
                expected_result=str(data.get("expected_result") or "") or None,
                closure_requirements=str(data.get("closure_evidence") or "") or None,
                dependencies=[str(item)[:300] for item in dependencies[:20]],
                risk_if_not_done=str(data.get("risk_if_not_done") or "") or None,
                created_by=actor.id,
                validated_by=proposal.decided_by if proposal.status == AgentActionStatus.APPROVED else None,
                validated_at=proposal.decided_at if proposal.status == AgentActionStatus.APPROVED else None,
            )
            repo.add(action)
            repo.add_event(
                action_id=action.id,
                project_id=project_id,
                actor_id=actor.id,
                event_type="agent_action_imported",
                event_data={
                    "run_id": str(run.id),
                    "proposal_id": str(proposal.id),
                    "proposal_status": proposal.status.value,
                },
            )
            created.append(action)
        db.commit()
        for action in created:
            db.refresh(action)
        return CorrectiveActionImportResult(
            run_id=run.id,
            created=len(created),
            skipped_existing=skipped_existing,
            skipped_rejected=skipped_rejected,
            actions=[_public(action) for action in created],
        )
    except Exception:
        db.rollback()
        raise
