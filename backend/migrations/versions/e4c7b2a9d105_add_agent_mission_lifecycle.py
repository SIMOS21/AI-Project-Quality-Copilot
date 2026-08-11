"""Add production agent mission lifecycle and structured findings.

Revision ID: e4c7b2a9d105
Revises: d9e7f4a2b610
"""

from alembic import op
import sqlalchemy as sa

revision = "e4c7b2a9d105"
down_revision = "d9e7f4a2b610"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The UI already accepts rich mission objectives. Persist them as TEXT so
    # Chat -> Agent hand-off cannot fail on the old VARCHAR(500) boundary.
    op.alter_column(
        "agent_runs",
        "objective",
        existing_type=sa.String(length=500),
        type_=sa.Text(),
        existing_nullable=False,
    )

    op.drop_constraint("ck_agent_runs_status", "agent_runs", type_="check")
    op.create_check_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        "status IN ('queued','running','cancelling','cancelled','completed','failed')",
    )

    op.add_column(
        "agent_runs",
        sa.Column("mission_type", sa.String(length=40), nullable=False, server_default="custom"),
    )
    op.add_column(
        "agent_runs",
        sa.Column("analysis_depth", sa.String(length=20), nullable=False, server_default="standard"),
    )
    op.add_column(
        "agent_runs",
        sa.Column("configuration", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.add_column("agent_runs", sa.Column("progress_stage", sa.String(length=50), nullable=True))
    op.add_column("agent_runs", sa.Column("progress_message", sa.String(length=500), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("progress_pct", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "agent_runs",
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("agent_runs", sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE agent_runs SET queued_at = created_at WHERE queued_at IS NULL")
    op.alter_column("agent_runs", "queued_at", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.alter_column(
        "agent_runs",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=True,
    )
    op.add_column("agent_runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))

    # A deployment restart cannot safely resume a legacy synchronous run. Close
    # any pre-007J `running` row so it cannot keep blocking the project forever.
    op.execute(
        "UPDATE agent_runs "
        "SET status = 'failed', "
        "completed_at = COALESCE(completed_at, NOW()), "
        "safe_error_message = COALESCE(safe_error_message, "
        "'Mission interrompue pendant la mise a niveau 007J; relancez-la.') "
        "WHERE status = 'running'"
    )

    op.add_column(
        "agent_runs",
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("agent_runs", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_runs", sa.Column("cancelled_by_user_id", sa.Uuid(), nullable=True))
    op.add_column("agent_runs", sa.Column("cancel_reason", sa.String(length=500), nullable=True))
    op.create_foreign_key(
        "fk_agent_runs_cancelled_by_users",
        "agent_runs",
        "users",
        ["cancelled_by_user_id"],
        ["id"],
    )
    op.create_index("ix_agent_runs_heartbeat_at", "agent_runs", ["heartbeat_at"])
    op.create_index(
        "uq_agent_runs_one_active_per_project",
        "agent_runs",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued','running','cancelling')"),
    )

    op.add_column(
        "agent_findings",
        sa.Column("analysis", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )

    # Keep defaults in the ORM, not permanently in PostgreSQL.
    op.alter_column("agent_runs", "mission_type", server_default=None)
    op.alter_column("agent_runs", "analysis_depth", server_default=None)
    op.alter_column("agent_runs", "configuration", server_default=None)
    op.alter_column("agent_runs", "progress_pct", server_default=None)
    op.alter_column("agent_runs", "attempt_count", server_default=None)
    op.alter_column("agent_findings", "analysis", server_default=None)


def downgrade() -> None:
    op.drop_column("agent_findings", "analysis")

    op.drop_index("uq_agent_runs_one_active_per_project", table_name="agent_runs")
    op.drop_index("ix_agent_runs_heartbeat_at", table_name="agent_runs")
    op.drop_constraint("fk_agent_runs_cancelled_by_users", "agent_runs", type_="foreignkey")
    op.drop_column("agent_runs", "cancel_reason")
    op.drop_column("agent_runs", "cancelled_by_user_id")
    op.drop_column("agent_runs", "cancelled_at")
    op.drop_column("agent_runs", "cancellation_requested_at")
    op.drop_column("agent_runs", "heartbeat_at")
    op.alter_column(
        "agent_runs",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    op.drop_column("agent_runs", "queued_at")
    op.drop_column("agent_runs", "attempt_count")
    op.drop_column("agent_runs", "progress_pct")
    op.drop_column("agent_runs", "progress_message")
    op.drop_column("agent_runs", "progress_stage")
    op.drop_column("agent_runs", "configuration")
    op.drop_column("agent_runs", "analysis_depth")
    op.drop_column("agent_runs", "mission_type")

    op.drop_constraint("ck_agent_runs_status", "agent_runs", type_="check")
    op.execute(
        "UPDATE agent_runs SET status = 'failed' "
        "WHERE status IN ('queued','cancelling','cancelled')"
    )
    op.create_check_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        "status IN ('running','completed','failed')",
    )
    op.execute("UPDATE agent_runs SET objective = LEFT(objective, 500)")
    op.alter_column(
        "agent_runs",
        "objective",
        existing_type=sa.Text(),
        type_=sa.String(length=500),
        existing_nullable=False,
    )
