"""Add controlled execution and rollback for approved agent actions.

Revision ID: c8d4e6f1a205
Revises: a7b3c9d2e604
"""

from alembic import op
import sqlalchemy as sa

revision = "c8d4e6f1a205"
down_revision = "a7b3c9d2e604"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_action_proposals",
        sa.Column("action_type", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "agent_action_proposals",
        sa.Column("action_payload", sa.JSON(), nullable=True),
    )
    op.execute(
        "UPDATE agent_action_proposals "
        "SET action_type='create_follow_up_task', action_payload='{}' "
        "WHERE action_type IS NULL"
    )
    op.alter_column(
        "agent_action_proposals",
        "action_type",
        nullable=False,
    )
    op.alter_column(
        "agent_action_proposals",
        "action_payload",
        nullable=False,
    )
    op.create_check_constraint(
        "ck_agent_actions_action_type",
        "agent_action_proposals",
        "action_type IN ('create_follow_up_task')",
    )

    op.create_table(
        "agent_action_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "confirmation_token_hash",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column(
            "confirmation_phrase",
            sa.String(length=80),
            nullable=True,
        ),
        sa.Column(
            "confirmation_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("prepared_by", sa.Uuid(), nullable=False),
        sa.Column(
            "prepared_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("executed_by", sa.Uuid(), nullable=True),
        sa.Column(
            "executed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("result_data", sa.JSON(), nullable=True),
        sa.Column(
            "safe_error_message",
            sa.String(length=500),
            nullable=True,
        ),
        sa.Column("rolled_back_by", sa.Uuid(), nullable=True),
        sa.Column(
            "rolled_back_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "rollback_comment",
            sa.String(length=500),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('prepared','succeeded','failed','rolled_back')",
            name="ck_agent_executions_status",
        ),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["agent_action_proposals.id"],
            name="fk_agent_executions_action_id_actions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_executions_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_executions_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["prepared_by"],
            ["users.id"],
            name="fk_agent_executions_prepared_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["executed_by"],
            ["users.id"],
            name="fk_agent_executions_executed_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["rolled_back_by"],
            ["users.id"],
            name="fk_agent_executions_rolled_back_by_users",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "action_id",
            name="uq_agent_action_executions_action_id",
        ),
    )
    op.create_index(
        "ix_agent_executions_run_id",
        "agent_action_executions",
        ["run_id"],
    )
    op.create_index(
        "ix_agent_executions_project_id",
        "agent_action_executions",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_executions_status",
        "agent_action_executions",
        ["status"],
    )

    op.create_table(
        "agent_follow_up_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("cancelled_by", sa.Uuid(), nullable=True),
        sa.Column(
            "cancelled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "cancellation_comment",
            sa.String(length=500),
            nullable=True,
        ),
        sa.CheckConstraint(
            "priority IN ('info','low','medium','high','critical')",
            name="ck_agent_follow_up_tasks_priority",
        ),
        sa.CheckConstraint(
            "status IN ('open','cancelled')",
            name="ck_agent_follow_up_tasks_status",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["agent_action_executions.id"],
            name="fk_agent_follow_up_tasks_execution_id_executions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["agent_action_proposals.id"],
            name="fk_agent_follow_up_tasks_action_id_actions",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_agent_follow_up_tasks_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_agent_follow_up_tasks_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_agent_follow_up_tasks_created_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["users.id"],
            name="fk_agent_follow_up_tasks_cancelled_by_users",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "execution_id",
            name="uq_agent_follow_up_tasks_execution_id",
        ),
    )
    op.create_index(
        "ix_agent_follow_up_tasks_project_id",
        "agent_follow_up_tasks",
        ["project_id"],
    )
    op.create_index(
        "ix_agent_follow_up_tasks_status",
        "agent_follow_up_tasks",
        ["status"],
    )
    op.create_index(
        "ix_agent_follow_up_tasks_created_at",
        "agent_follow_up_tasks",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_follow_up_tasks_created_at",
        table_name="agent_follow_up_tasks",
    )
    op.drop_index(
        "ix_agent_follow_up_tasks_status",
        table_name="agent_follow_up_tasks",
    )
    op.drop_index(
        "ix_agent_follow_up_tasks_project_id",
        table_name="agent_follow_up_tasks",
    )
    op.drop_table("agent_follow_up_tasks")
    op.drop_index(
        "ix_agent_executions_status",
        table_name="agent_action_executions",
    )
    op.drop_index(
        "ix_agent_executions_project_id",
        table_name="agent_action_executions",
    )
    op.drop_index(
        "ix_agent_executions_run_id",
        table_name="agent_action_executions",
    )
    op.drop_table("agent_action_executions")
    op.drop_constraint(
        "ck_agent_actions_action_type",
        "agent_action_proposals",
        type_="check",
    )
    op.drop_column("agent_action_proposals", "action_payload")
    op.drop_column("agent_action_proposals", "action_type")
