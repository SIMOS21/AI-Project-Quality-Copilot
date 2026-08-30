"""Migrate embeddings to Nemotron 3 / 2048 dimensions.

Revision ID: c4f1a8e9d203
Revises: b3c8d7e6f5a4
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c4f1a8e9d203"
down_revision: str | None = "b3c8d7e6f5a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "DROP INDEX IF EXISTS ix_chunk_embeddings_embedding_hnsw"
    )

    # Embeddings from different models must never be mixed.
    # Reindexing is mandatory after this migration.
    op.execute("DELETE FROM chunk_embeddings")

    op.execute(
        "ALTER TABLE chunk_embeddings "
        "ALTER COLUMN embedding TYPE vector(2048) "
        "USING embedding::vector(2048)"
    )

    # pgvector vector HNSW supports <= 2000 dimensions.
    # halfvec HNSW supports <= 4000 dimensions.
    op.execute(
        "CREATE INDEX ix_chunk_embeddings_embedding_hnsw "
        "ON chunk_embeddings USING hnsw "
        "((embedding::halfvec(2048)) halfvec_cosine_ops)"
    )


def downgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "DROP INDEX IF EXISTS ix_chunk_embeddings_embedding_hnsw"
    )

    op.execute("DELETE FROM chunk_embeddings")

    op.execute(
        "ALTER TABLE chunk_embeddings "
        "ALTER COLUMN embedding TYPE vector(1024) "
        "USING embedding::vector(1024)"
    )

    op.execute(
        "CREATE INDEX ix_chunk_embeddings_embedding_hnsw "
        "ON chunk_embeddings USING hnsw "
        "(embedding vector_cosine_ops)"
    )
