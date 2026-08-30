"""add enterprise security governance audit

Revision ID: b3c8d7e6f5a4
Revises: a9b7c6d5e4f3
Create Date: 2026-08-14 19:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3c8d7e6f5a4"
down_revision: str | None = "a9b7c6d5e4f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "security_audit_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("project_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_security_audit_events_request_id", "security_audit_events", ["request_id"])
    op.create_index("ix_security_audit_events_actor_id", "security_audit_events", ["actor_id"])
    op.create_index("ix_security_audit_events_project_id", "security_audit_events", ["project_id"])
    op.create_index("ix_security_audit_events_event_type", "security_audit_events", ["event_type"])
    op.create_index("ix_security_audit_events_status_code", "security_audit_events", ["status_code"])
    op.create_index("ix_security_audit_events_outcome", "security_audit_events", ["outcome"])
    op.create_index("ix_security_audit_events_created_at", "security_audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_security_audit_events_created_at", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_outcome", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_status_code", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_event_type", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_project_id", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_actor_id", table_name="security_audit_events")
    op.drop_index("ix_security_audit_events_request_id", table_name="security_audit_events")
    op.drop_table("security_audit_events")
