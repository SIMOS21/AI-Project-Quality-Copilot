"""create users table

Revision ID: 0e698d760a57
Revises:
Create Date: 2026-07-19 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0e698d760a57"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # `role` is a plain VARCHAR with an explicit CHECK constraint
    # (rather than a native PostgreSQL ENUM type) so downgrade only
    # needs to drop this one table — there is no separate enum type
    # left behind to clean up, and the same DDL works unmodified on
    # SQLite for isolated unit tests.
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint(
            "role IN ('administrator', 'project_manager', 'quality_manager', 'project_member')",
            name="ck_users_role",
        ),
    )
    op.create_index("ix_users_email", "users", ["email"])


def downgrade() -> None:
    """Remove only the objects created by upgrade(): the index and the table.

    Dropping the table also drops the unique and check constraints
    defined inline on it — there is nothing else to remove.
    """
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
