"""Add controlled read-only quality agent.

Revision ID: a7b3c9d2e604
Revises: f7c2d4a8b901
"""

from alembic import op
import sqlalchemy as sa

revision = "a7b3c9d2e604"
down_revision = "f7c2d4a8b901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("objective", sa.String(length=500), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("safe_error_message", sa.String(length=500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('running','completed','failed')",
            name="ck_agent_runs_status",
        ),
        sa.ForeignKeyConstraint(
            ["initiated_by"],
            ["users.id"],
            name="fk_agent_runs_initiated_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_runs_project_id_projects",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_runs_project_id", "agent_runs", ["project_id"])
    op.create_index(
        "ix_agent_runs_initiated_by",
        "agent_runs",
        ["initiated_by"],
    )
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    op.create_index("ix_agent_runs_created_at", "agent_runs", ["created_at"])

    op.create_table(
        "agent_tool_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_data", sa.JSON(), nullable=False),
        sa.Column("output_summary", sa.JSON(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("safe_error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('succeeded','failed')",
            name="ck_agent_tool_calls_status",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_tool_calls_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_tool_calls_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_tool_calls_run_id",
        "agent_tool_calls",
        ["run_id"],
    )
    op.create_index(
        "ix_agent_tool_calls_project_id",
        "agent_tool_calls",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_tool_calls_created_at",
        "agent_tool_calls",
        ["created_at"],
    )

    op.create_table(
        "agent_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('info','low','medium','high','critical')",
            name="ck_agent_findings_severity",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_findings_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_findings_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_findings_run_id",
        "agent_findings",
        ["run_id"],
    )
    op.create_index(
        "ix_agent_findings_project_id",
        "agent_findings",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_findings_severity",
        "agent_findings",
        ["severity"],
    )

    op.create_table(
        "agent_action_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decision_comment", sa.String(length=500), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "priority IN ('info','low','medium','high','critical')",
            name="ck_agent_actions_priority",
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected')",
            name="ck_agent_actions_status",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
            name="fk_agent_actions_decided_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_actions_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_actions_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_actions_run_id",
        "agent_action_proposals",
        ["run_id"],
    )
    op.create_index(
        "ix_agent_actions_project_id",
        "agent_action_proposals",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_actions_status",
        "agent_action_proposals",
        ["status"],
    )

    op.create_table(
        "agent_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("event_data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_agent_audit_events_actor_id_users",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_audit_events_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_audit_events_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_audit_events_run_id",
        "agent_audit_events",
        ["run_id"],
    )
    op.create_index(
        "ix_agent_audit_events_project_id",
        "agent_audit_events",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_audit_events_created_at",
        "agent_audit_events",
        ["created_at"],
    )


def downgrade() -> None:
    tables_and_indexes = [
        (
            "agent_audit_events",
            [
                "ix_agent_audit_events_created_at",
                "ix_agent_audit_events_project_id",
                "ix_agent_audit_events_run_id",
            ],
        ),
        (
            "agent_action_proposals",
            [
                "ix_agent_actions_status",
                "ix_agent_actions_project_id",
                "ix_agent_actions_run_id",
            ],
        ),
        (
            "agent_findings",
            [
                "ix_agent_findings_severity",
                "ix_agent_findings_project_id",
                "ix_agent_findings_run_id",
            ],
        ),
        (
            "agent_tool_calls",
            [
                "ix_agent_tool_calls_created_at",
                "ix_agent_tool_calls_project_id",
                "ix_agent_tool_calls_run_id",
            ],
        ),
        (
            "agent_runs",
            [
                "ix_agent_runs_created_at",
                "ix_agent_runs_status",
                "ix_agent_runs_initiated_by",
                "ix_agent_runs_project_id",
            ],
        ),
    ]
    for table, indexes in tables_and_indexes:
        for index in indexes:
            op.drop_index(index, table_name=table)
        op.drop_table(table)
