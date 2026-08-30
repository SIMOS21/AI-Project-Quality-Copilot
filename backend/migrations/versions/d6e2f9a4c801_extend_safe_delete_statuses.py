"""Extend safe-delete statuses.

Revision ID: d6e2f9a4c801
Revises: c4f1a8e9d203
"""

from alembic import op

revision = "d6e2f9a4c801"
down_revision = "c4f1a8e9d203"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_corrective_actions_status",
        "corrective_actions",
        type_="check",
    )

    op.create_check_constraint(
        "ck_corrective_actions_status",
        "corrective_actions",
        "status IN ("
        "'to_validate','open','in_progress','blocked',"
        "'completed','verified','cancelled','deleted'"
        ")",
    )

    op.drop_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        type_="check",
    )

    op.create_check_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        "status IN ("
        "'queued','running','cancelling','cancelled',"
        "'completed','failed','deleted'"
        ")",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE corrective_actions "
        "SET status='cancelled' WHERE status='deleted'"
    )

    op.execute(
        "UPDATE agent_runs "
        "SET status='cancelled' WHERE status='deleted'"
    )

    op.drop_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        type_="check",
    )

    op.create_check_constraint(
        "ck_agent_runs_status",
        "agent_runs",
        "status IN ("
        "'queued','running','cancelling','cancelled',"
        "'completed','failed'"
        ")",
    )

    op.drop_constraint(
        "ck_corrective_actions_status",
        "corrective_actions",
        type_="check",
    )

    op.create_check_constraint(
        "ck_corrective_actions_status",
        "corrective_actions",
        "status IN ("
        "'to_validate','open','in_progress','blocked',"
        "'completed','verified','cancelled'"
        ")",
    )
