"""add hybrid retrieval indexes

Revision ID: b8f4d1c2e907
Revises: a4e7c2d9f601
Create Date: 2026-07-27 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8f4d1c2e907"
down_revision: str | None = "a4e7c2d9f601"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_chunk_embeddings_project_provider_model",
        "chunk_embeddings",
        ["project_id", "provider", "model"],
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # `simple` is intentionally language-neutral for mixed French,
        # English, and multilingual enterprise documents.
        op.execute(
            "CREATE INDEX ix_document_chunks_content_fts "
            "ON document_chunks USING GIN "
            "(to_tsvector('simple', COALESCE(content, '')))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_content_fts")
    op.drop_index(
        "ix_chunk_embeddings_project_provider_model",
        table_name="chunk_embeddings",
    )
