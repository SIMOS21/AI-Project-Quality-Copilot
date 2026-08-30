"""add corrective action management

Revision ID: a9b7c6d5e4f3
Revises: f1a2b3c4d5e6
Create Date: 2026-08-11 19:55:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9b7c6d5e4f3"
down_revision: str | None = "f1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "corrective_actions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_corrective_actions_project_id_projects", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column(
            "source_run_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_runs.id", name="fk_corrective_actions_source_run_id_runs", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_finding_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_findings.id", name="fk_corrective_actions_source_finding_id_findings", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_proposal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("agent_action_proposals.id", name="fk_corrective_actions_source_proposal_id_proposals", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_actions_owner_id_users", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("owner_label", sa.String(length=180), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("expected_result", sa.Text(), nullable=True),
        sa.Column("closure_requirements", sa.Text(), nullable=True),
        sa.Column("dependencies", sa.JSON(), nullable=False),
        sa.Column("risk_if_not_done", sa.Text(), nullable=True),
        sa.Column("closure_evidence", sa.JSON(), nullable=False),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_actions_created_by_users"),
            nullable=False,
        ),
        sa.Column(
            "validated_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_actions_validated_by_users"),
            nullable=True,
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "completed_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_actions_completed_by_users"),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "verified_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_actions_verified_by_users"),
            nullable=True,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('manual','agent_finding','agent_proposal')",
            name="ck_corrective_actions_source_type",
        ),
        sa.CheckConstraint("priority IN ('p1','p2','p3')", name="ck_corrective_actions_priority"),
        sa.CheckConstraint(
            "status IN ('to_validate','open','in_progress','blocked','completed','verified','cancelled')",
            name="ck_corrective_actions_status",
        ),
        sa.UniqueConstraint("source_proposal_id", name="uq_corrective_actions_source_proposal_id"),
    )
    op.create_index("ix_corrective_actions_project_id", "corrective_actions", ["project_id"])
    op.create_index("ix_corrective_actions_status", "corrective_actions", ["status"])
    op.create_index("ix_corrective_actions_priority", "corrective_actions", ["priority"])
    op.create_index("ix_corrective_actions_due_date", "corrective_actions", ["due_date"])
    op.create_index("ix_corrective_actions_owner_id", "corrective_actions", ["owner_id"])
    op.create_index("ix_corrective_actions_created_at", "corrective_actions", ["created_at"])

    op.create_table(
        "corrective_action_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "action_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("corrective_actions.id", name="fk_corrective_action_events_action_id_actions", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_corrective_action_events_project_id_projects", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_corrective_action_events_actor_id_users", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("event_data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_corrective_action_events_action_id", "corrective_action_events", ["action_id"])
    op.create_index("ix_corrective_action_events_project_id", "corrective_action_events", ["project_id"])
    op.create_index("ix_corrective_action_events_created_at", "corrective_action_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_corrective_action_events_created_at", table_name="corrective_action_events")
    op.drop_index("ix_corrective_action_events_project_id", table_name="corrective_action_events")
    op.drop_index("ix_corrective_action_events_action_id", table_name="corrective_action_events")
    op.drop_table("corrective_action_events")

    op.drop_index("ix_corrective_actions_created_at", table_name="corrective_actions")
    op.drop_index("ix_corrective_actions_owner_id", table_name="corrective_actions")
    op.drop_index("ix_corrective_actions_due_date", table_name="corrective_actions")
    op.drop_index("ix_corrective_actions_priority", table_name="corrective_actions")
    op.drop_index("ix_corrective_actions_status", table_name="corrective_actions")
    op.drop_index("ix_corrective_actions_project_id", table_name="corrective_actions")
    op.drop_table("corrective_actions")
