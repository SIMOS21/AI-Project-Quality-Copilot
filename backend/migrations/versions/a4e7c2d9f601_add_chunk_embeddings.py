"""add chunk embeddings and embedding runs

Revision ID: a4e7c2d9f601
Revises: f2a6c8d4e1b3
Create Date: 2026-07-27 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


class _MigrationVector(sa.types.UserDefinedType):
    """Self-contained pgvector type for this immutable migration."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **_: object) -> str:
        return f"vector({self.dimensions})"

revision: str = "a4e7c2d9f601"
down_revision: str | None = "f2a6c8d4e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "embedding_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_embedding_runs_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "initiated_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_embedding_runs_initiated_by_users"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("force_reindex", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "scoped_document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "documents.id", name="fk_embedding_runs_scoped_document_id_documents"
            ),
            nullable=True,
        ),
        sa.Column("scoped_version_number", sa.Integer(), nullable=True),
        sa.Column("total_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedded_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("safe_error_message", sa.String(length=500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('running','completed','failed')", name="ck_embedding_runs_status"
        ),
        sa.CheckConstraint(
            "dimensions > 0", name="ck_embedding_runs_dimensions_positive"
        ),
        sa.CheckConstraint(
            "total_chunks >= 0", name="ck_embedding_runs_total_nonnegative"
        ),
        sa.CheckConstraint(
            "embedded_chunks >= 0", name="ck_embedding_runs_embedded_nonnegative"
        ),
        sa.CheckConstraint(
            "skipped_chunks >= 0", name="ck_embedding_runs_skipped_nonnegative"
        ),
        sa.CheckConstraint(
            "failed_chunks >= 0", name="ck_embedding_runs_failed_nonnegative"
        ),
        sa.CheckConstraint(
            "scoped_version_number IS NULL OR scoped_version_number >= 1",
            name="ck_embedding_runs_scoped_version_positive",
        ),
    )
    op.create_index("ix_embedding_runs_project_id", "embedding_runs", ["project_id"])
    op.create_index(
        "ix_embedding_runs_project_provider_model",
        "embedding_runs",
        ["project_id", "provider", "model"],
    )
    op.create_index("ix_embedding_runs_status", "embedding_runs", ["status"])
    op.create_index("ix_embedding_runs_created_at", "embedding_runs", ["created_at"])

    vector_type = (
        _MigrationVector(1024) if bind.dialect.name == "postgresql" else sa.JSON()
    )

    op.create_table(
        "chunk_embeddings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_chunk_embeddings_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_chunk_embeddings_document_id_documents"),
            nullable=False,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id",
                name="fk_chunk_embeddings_version_id_document_versions",
            ),
            nullable=False,
        ),
        sa.Column(
            "chunk_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_chunks.id",
                name="fk_chunk_embeddings_chunk_id_document_chunks",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("embedding_runs.id", name="fk_chunk_embeddings_run_id_embedding_runs"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("embedding", vector_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "chunk_id", "provider", "model", name="uq_chunk_embeddings_chunk_provider_model"
        ),
        sa.CheckConstraint(
            "dimensions > 0", name="ck_chunk_embeddings_dimensions_positive"
        ),
    )
    op.create_index("ix_chunk_embeddings_project_id", "chunk_embeddings", ["project_id"])
    op.create_index("ix_chunk_embeddings_document_id", "chunk_embeddings", ["document_id"])
    op.create_index(
        "ix_chunk_embeddings_version_id", "chunk_embeddings", ["document_version_id"]
    )
    op.create_index(
        "ix_chunk_embeddings_provider_model", "chunk_embeddings", ["provider", "model"]
    )
    if bind.dialect.name == "postgresql":
        op.create_index(
            "ix_chunk_embeddings_embedding_hnsw",
            "chunk_embeddings",
            ["embedding"],
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        )
    else:
        op.create_index(
            "ix_chunk_embeddings_embedding_hnsw", "chunk_embeddings", ["embedding"]
        )


def downgrade() -> None:
    op.drop_index("ix_chunk_embeddings_embedding_hnsw", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_provider_model", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_version_id", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_document_id", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_project_id", table_name="chunk_embeddings")
    op.drop_table("chunk_embeddings")

    op.drop_index("ix_embedding_runs_created_at", table_name="embedding_runs")
    op.drop_index("ix_embedding_runs_status", table_name="embedding_runs")
    op.drop_index("ix_embedding_runs_project_provider_model", table_name="embedding_runs")
    op.drop_index("ix_embedding_runs_project_id", table_name="embedding_runs")
    op.drop_table("embedding_runs")
