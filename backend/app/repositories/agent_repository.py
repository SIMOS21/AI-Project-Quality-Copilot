"""Persistence helpers for controlled quality-agent runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.agent import (
    AgentActionExecution,
    AgentActionProposal,
    AgentActionStatus,
    AgentActionType,
    AgentAuditEvent,
    AgentExecutionStatus,
    AgentFinding,
    AgentAnalysisDepth,
    AgentFollowUpStatus,
    AgentFollowUpTask,
    AgentMissionType,
    AgentRun,
    AgentRunStatus,
    AgentSeverity,
    AgentToolCall,
    AgentToolCallStatus,
)


class AgentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_run(
        self,
        *,
        project_id: uuid.UUID,
        initiated_by: uuid.UUID,
        objective: str,
        plan: list[dict[str, Any]],
        status: AgentRunStatus = AgentRunStatus.QUEUED,
        mission_type: AgentMissionType = AgentMissionType.CUSTOM,
        analysis_depth: AgentAnalysisDepth = AgentAnalysisDepth.STANDARD,
        configuration: dict[str, Any] | None = None,
    ) -> AgentRun:
        run = AgentRun(
            project_id=project_id,
            initiated_by=initiated_by,
            objective=objective,
            plan=plan,
            status=status,
            mission_type=mission_type,
            analysis_depth=analysis_depth,
            configuration=configuration or {},
        )
        self.db.add(run)
        self.db.flush()
        return run

    def get_active_run(self, project_id: uuid.UUID) -> AgentRun | None:
        return self.db.execute(
            select(AgentRun)
            .where(
                AgentRun.project_id == project_id,
                AgentRun.status.in_(
                    [
                        AgentRunStatus.QUEUED,
                        AgentRunStatus.RUNNING,
                        AgentRunStatus.CANCELLING,
                    ]
                ),
            )
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def mark_run_running(self, run: AgentRun, *, started_at: datetime) -> None:
        run.status = AgentRunStatus.RUNNING
        run.started_at = run.started_at or started_at
        run.heartbeat_at = started_at
        run.attempt_count = max(0, run.attempt_count) + 1
        run.progress_stage = "project_snapshot"
        run.progress_message = "Préparation du contexte projet…"
        run.progress_pct = 5
        run.safe_error_message = None
        self.db.add(run)
        self.db.flush()

    def touch_run_progress(
        self,
        run: AgentRun,
        *,
        stage: str,
        message: str,
        progress_pct: int,
        heartbeat_at: datetime,
    ) -> None:
        run.heartbeat_at = heartbeat_at
        run.progress_stage = stage
        run.progress_message = message
        run.progress_pct = max(0, min(100, progress_pct))
        self.db.add(run)
        self.db.flush()

    def request_cancellation(
        self,
        run: AgentRun,
        *,
        actor_id: uuid.UUID,
        reason: str | None,
        requested_at: datetime,
    ) -> None:
        run.cancellation_requested_at = requested_at
        run.cancelled_by_user_id = actor_id
        run.cancel_reason = reason
        if run.status == AgentRunStatus.QUEUED:
            run.status = AgentRunStatus.CANCELLED
            run.cancelled_at = requested_at
            run.completed_at = requested_at
            run.progress_stage = "cancelled"
            run.progress_message = "Mission annulée avant démarrage."
            run.progress_pct = 0
        else:
            run.status = AgentRunStatus.CANCELLING
            run.progress_stage = "cancelling"
            run.progress_message = "Annulation demandée, arrêt au prochain point sûr…"
        self.db.add(run)
        self.db.flush()

    def mark_cancelled(self, run: AgentRun, *, cancelled_at: datetime) -> None:
        run.status = AgentRunStatus.CANCELLED
        run.cancelled_at = cancelled_at
        run.completed_at = cancelled_at
        run.heartbeat_at = cancelled_at
        run.progress_stage = "cancelled"
        run.progress_message = "Mission annulée. Les résultats déjà collectés sont conservés."
        self.db.add(run)
        self.db.flush()

    def get_run_by_id(self, run_id: uuid.UUID) -> AgentRun | None:
        return self.db.get(AgentRun, run_id)

    def get_run(
        self, project_id: uuid.UUID, run_id: uuid.UUID
    ) -> AgentRun | None:
        return self.db.execute(
            select(AgentRun).where(
                AgentRun.id == run_id,
                AgentRun.project_id == project_id,
                AgentRun.status != AgentRunStatus.DELETED,
            )
        ).scalar_one_or_none()

    def list_queued_runs(self, *, limit: int = 5000) -> list[AgentRun]:
        """Return DB-authoritative queued runs for Redis queue reconciliation."""
        return list(
            self.db.execute(
                select(AgentRun)
                .where(AgentRun.status == AgentRunStatus.QUEUED)
                .order_by(AgentRun.created_at.asc(), AgentRun.id.asc())
                .limit(max(1, min(limit, 5000)))
            ).scalars()
        )


    def list_stale_active_runs(self, *, heartbeat_before: datetime) -> list[AgentRun]:
        return list(
            self.db.execute(
                select(AgentRun).where(
                    AgentRun.status.in_([AgentRunStatus.RUNNING, AgentRunStatus.CANCELLING]),
                    AgentRun.heartbeat_at.is_not(None),
                    AgentRun.heartbeat_at < heartbeat_before,
                )
            ).scalars()
        )


    def list_runs(
        self,
        *,
        project_id: uuid.UUID,
        page: int,
        page_size: int,
    ) -> tuple[list[AgentRun], int]:
        total = self.db.execute(
            select(func.count())
            .select_from(AgentRun)
            .where(
                AgentRun.project_id == project_id,
                AgentRun.status != AgentRunStatus.DELETED,
            )
        ).scalar_one()
        items = list(
            self.db.execute(
                select(AgentRun)
                .where(
                    AgentRun.project_id == project_id,
                    AgentRun.status != AgentRunStatus.DELETED,
                )
                .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def add_tool_call(
        self,
        *,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        tool_name: str,
        status: AgentToolCallStatus,
        input_data: dict[str, Any],
        output_summary: dict[str, Any] | None,
        duration_ms: int,
        safe_error_message: str | None = None,
    ) -> AgentToolCall:
        item = AgentToolCall(
            run_id=run_id,
            project_id=project_id,
            tool_name=tool_name,
            status=status,
            input_data=input_data,
            output_summary=output_summary,
            duration_ms=max(0, duration_ms),
            safe_error_message=safe_error_message,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def add_finding(
        self,
        *,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        category: str,
        severity: AgentSeverity,
        title: str,
        description: str,
        evidence: list[dict[str, Any]],
        analysis: dict[str, Any] | None = None,
    ) -> AgentFinding:
        item = AgentFinding(
            run_id=run_id,
            project_id=project_id,
            category=category,
            severity=severity,
            title=title,
            description=description,
            analysis=analysis or {},
            evidence=evidence,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def add_action(
        self,
        *,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        title: str,
        description: str,
        rationale: str,
        priority: AgentSeverity,
        action_type: AgentActionType = AgentActionType.CREATE_FOLLOW_UP_TASK,
        action_payload: dict[str, Any] | None = None,
    ) -> AgentActionProposal:
        item = AgentActionProposal(
            run_id=run_id,
            project_id=project_id,
            title=title,
            description=description,
            rationale=rationale,
            priority=priority,
            action_type=action_type,
            action_payload=action_payload or {},
        )
        self.db.add(item)
        self.db.flush()
        return item

    def add_audit(
        self,
        *,
        run_id: uuid.UUID,
        project_id: uuid.UUID,
        event_type: str,
        actor_id: uuid.UUID | None,
        event_data: dict[str, Any],
    ) -> AgentAuditEvent:
        item = AgentAuditEvent(
            run_id=run_id,
            project_id=project_id,
            event_type=event_type,
            actor_id=actor_id,
            event_data=event_data,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def finish_run(
        self,
        run: AgentRun,
        *,
        summary: str,
        provider: str,
        model: str,
        completed_at: datetime,
    ) -> None:
        run.status = AgentRunStatus.COMPLETED
        run.summary = summary
        run.progress_stage = "completed"
        run.progress_message = "Mission terminée · progression 100 %."
        run.progress_pct = 100
        run.heartbeat_at = completed_at
        run.provider = provider
        run.model = model
        run.completed_at = completed_at
        run.safe_error_message = None
        self.db.add(run)
        self.db.flush()

    def fail_run(
        self,
        run: AgentRun,
        *,
        safe_message: str,
        completed_at: datetime,
    ) -> None:
        run.status = AgentRunStatus.FAILED
        run.safe_error_message = safe_message
        run.completed_at = completed_at
        run.heartbeat_at = completed_at
        run.progress_stage = "failed"
        run.progress_message = safe_message
        self.db.add(run)
        self.db.flush()

    def get_action(
        self,
        *,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        action_id: uuid.UUID,
    ) -> AgentActionProposal | None:
        return self.db.execute(
            select(AgentActionProposal).where(
                AgentActionProposal.id == action_id,
                AgentActionProposal.run_id == run_id,
                AgentActionProposal.project_id == project_id,
            )
        ).scalar_one_or_none()

    def decide_action(
        self,
        action: AgentActionProposal,
        *,
        decision: AgentActionStatus,
        actor_id: uuid.UUID,
        comment: str | None,
        decided_at: datetime,
    ) -> None:
        action.status = decision
        action.decided_by = actor_id
        action.decision_comment = comment
        action.decided_at = decided_at
        self.db.add(action)
        self.db.flush()

    def get_execution_for_action(
        self,
        *,
        action_id: uuid.UUID,
    ) -> AgentActionExecution | None:
        return self.db.execute(
            select(AgentActionExecution).where(
                AgentActionExecution.action_id == action_id
            )
        ).scalar_one_or_none()

    def create_execution(
        self,
        *,
        action: AgentActionProposal,
        actor_id: uuid.UUID,
        token_hash: str,
        phrase: str,
        expires_at: datetime,
    ) -> AgentActionExecution:
        item = AgentActionExecution(
            action_id=action.id,
            run_id=action.run_id,
            project_id=action.project_id,
            status=AgentExecutionStatus.PREPARED,
            confirmation_token_hash=token_hash,
            confirmation_phrase=phrase,
            confirmation_expires_at=expires_at,
            prepared_by=actor_id,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def refresh_execution_challenge(
        self,
        execution: AgentActionExecution,
        *,
        actor_id: uuid.UUID,
        token_hash: str,
        phrase: str,
        expires_at: datetime,
        prepared_at: datetime,
    ) -> None:
        execution.status = AgentExecutionStatus.PREPARED
        execution.confirmation_token_hash = token_hash
        execution.confirmation_phrase = phrase
        execution.confirmation_expires_at = expires_at
        execution.prepared_by = actor_id
        execution.prepared_at = prepared_at
        execution.safe_error_message = None
        self.db.add(execution)
        self.db.flush()

    def mark_execution_succeeded(
        self,
        execution: AgentActionExecution,
        *,
        actor_id: uuid.UUID,
        executed_at: datetime,
        result_data: dict[str, Any],
    ) -> None:
        execution.status = AgentExecutionStatus.SUCCEEDED
        execution.executed_by = actor_id
        execution.executed_at = executed_at
        execution.result_data = result_data
        execution.confirmation_token_hash = None
        execution.confirmation_phrase = None
        execution.confirmation_expires_at = None
        execution.safe_error_message = None
        self.db.add(execution)
        self.db.flush()

    def mark_execution_failed(
        self,
        execution: AgentActionExecution,
        *,
        safe_error_message: str,
    ) -> None:
        execution.status = AgentExecutionStatus.FAILED
        execution.safe_error_message = safe_error_message
        execution.confirmation_token_hash = None
        execution.confirmation_phrase = None
        execution.confirmation_expires_at = None
        self.db.add(execution)
        self.db.flush()

    def create_follow_up_task(
        self,
        *,
        execution: AgentActionExecution,
        action: AgentActionProposal,
        actor_id: uuid.UUID,
    ) -> AgentFollowUpTask:
        item = AgentFollowUpTask(
            execution_id=execution.id,
            action_id=action.id,
            run_id=action.run_id,
            project_id=action.project_id,
            title=action.title,
            description=action.description,
            priority=action.priority,
            status=AgentFollowUpStatus.OPEN,
            created_by=actor_id,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def get_follow_up_for_execution(
        self,
        *,
        execution_id: uuid.UUID,
    ) -> AgentFollowUpTask | None:
        return self.db.execute(
            select(AgentFollowUpTask).where(
                AgentFollowUpTask.execution_id == execution_id
            )
        ).scalar_one_or_none()

    def cancel_follow_up_task(
        self,
        task: AgentFollowUpTask,
        *,
        actor_id: uuid.UUID,
        cancelled_at: datetime,
        comment: str,
    ) -> None:
        task.status = AgentFollowUpStatus.CANCELLED
        task.cancelled_by = actor_id
        task.cancelled_at = cancelled_at
        task.cancellation_comment = comment
        self.db.add(task)
        self.db.flush()

    def mark_execution_rolled_back(
        self,
        execution: AgentActionExecution,
        *,
        actor_id: uuid.UUID,
        rolled_back_at: datetime,
        comment: str,
    ) -> None:
        execution.status = AgentExecutionStatus.ROLLED_BACK
        execution.rolled_back_by = actor_id
        execution.rolled_back_at = rolled_back_at
        execution.rollback_comment = comment
        self.db.add(execution)
        self.db.flush()

    def detail(
        self, run_id: uuid.UUID
    ) -> tuple[
        list[AgentToolCall],
        list[AgentFinding],
        list[AgentActionProposal],
        list[AgentActionExecution],
        list[AgentFollowUpTask],
        list[AgentAuditEvent],
    ]:
        tools = list(
            self.db.execute(
                select(AgentToolCall)
                .where(AgentToolCall.run_id == run_id)
                .order_by(
                    AgentToolCall.created_at.asc(),
                    AgentToolCall.id.asc(),
                )
            ).scalars()
        )
        findings = list(
            self.db.execute(
                select(AgentFinding)
                .where(AgentFinding.run_id == run_id)
                .order_by(
                    AgentFinding.severity.desc(),
                    AgentFinding.created_at.asc(),
                )
            ).scalars()
        )
        actions = list(
            self.db.execute(
                select(AgentActionProposal)
                .where(AgentActionProposal.run_id == run_id)
                .order_by(
                    AgentActionProposal.priority.desc(),
                    AgentActionProposal.created_at.asc(),
                )
            ).scalars()
        )
        executions = list(
            self.db.execute(
                select(AgentActionExecution)
                .where(AgentActionExecution.run_id == run_id)
                .order_by(AgentActionExecution.created_at.asc())
            ).scalars()
        )
        follow_up_tasks = list(
            self.db.execute(
                select(AgentFollowUpTask)
                .where(AgentFollowUpTask.run_id == run_id)
                .order_by(AgentFollowUpTask.created_at.asc())
            ).scalars()
        )
        audit = list(
            self.db.execute(
                select(AgentAuditEvent)
                .where(AgentAuditEvent.run_id == run_id)
                .order_by(
                    AgentAuditEvent.created_at.asc(),
                    AgentAuditEvent.id.asc(),
                )
            ).scalars()
        )
        return tools, findings, actions, executions, follow_up_tasks, audit
