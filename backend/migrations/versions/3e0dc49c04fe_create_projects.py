"""create projects table

Revision ID: 3e0dc49c04fe
Revises: 0e698d760a57
Create Date: 2026-07-22 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3e0dc49c04fe"
down_revision: str | None = "0e698d760a57"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # `status` is a plain VARCHAR with an explicit CHECK constraint
    # (rather than a native PostgreSQL ENUM type) for the same reason
    # as `users.role`: the downgrade only has to drop this one table,
    # and the same DDL works unmodified on SQLite for isolated unit
    # tests.
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column(
            "owner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_projects_owner_id_users"),
            nullable=False,
        ),
        sa.Column("knowledge_base_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_projects_status"),
        sa.CheckConstraint("knowledge_base_version >= 1", name="ck_projects_kb_version_positive"),
    )
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])
    op.create_index("ix_projects_status", "projects", ["status"])


def downgrade() -> None:
    """Remove only the objects created by upgrade(): both indexes and the table.

    Dropping the table also drops the foreign key and the two CHECK
    constraints defined inline on it — there is nothing else to
    remove, and `users` (created by an earlier migration) is
    untouched.
    """
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_index("ix_projects_owner_id", table_name="projects")
    op.drop_table("projects")
