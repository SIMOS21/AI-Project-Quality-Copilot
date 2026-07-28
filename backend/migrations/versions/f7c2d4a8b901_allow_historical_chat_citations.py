"""Allow document reprocessing while preserving historical chat citations.

Revision ID: f7c2d4a8b901
Revises: e6b9f1d4a802
"""

from alembic import op
import sqlalchemy as sa


revision = "f7c2d4a8b901"
down_revision = "e6b9f1d4a802"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "fk_chat_citations_chunk_id_chunks",
        "chat_citations",
        type_="foreignkey",
    )

    op.alter_column(
        "chat_citations",
        "chunk_id",
        existing_type=sa.Uuid(),
        nullable=True,
    )

    op.create_foreign_key(
        "fk_chat_citations_chunk_id_chunks",
        "chat_citations",
        "document_chunks",
        ["chunk_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_chat_citations_chunk_id_chunks",
        "chat_citations",
        type_="foreignkey",
    )

    op.execute("DELETE FROM chat_citations WHERE chunk_id IS NULL")

    op.alter_column(
        "chat_citations",
        "chunk_id",
        existing_type=sa.Uuid(),
        nullable=False,
    )

    op.create_foreign_key(
        "fk_chat_citations_chunk_id_chunks",
        "chat_citations",
        "document_chunks",
        ["chunk_id"],
        ["id"],
    )
