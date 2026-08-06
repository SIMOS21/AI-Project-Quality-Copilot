"""add curated document processing

Revision ID: c7d1e4a9b2f0
Revises: 8b4f2c9d7a10
Create Date: 2026-07-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7d1e4a9b2f0"
down_revision: str | None = "8b4f2c9d7a10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("document_versions") as batch:
        batch.add_column(sa.Column("processing_run_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("extracted_text", sa.Text(), nullable=True))
        batch.add_column(sa.Column("extraction_metadata", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("extractor_version", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("content_sha256", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("extraction_started_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("extraction_completed_at", sa.DateTime(timezone=True)))
        batch.create_check_constraint(
            "ck_document_versions_chunk_count_nonnegative", "chunk_count >= 0"
        )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_document_chunks_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_document_chunks_document_id_documents"),
            nullable=False,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id",
                name="fk_document_chunks_version_id_document_versions",
            ),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.String(length=30), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("section_title", sa.String(length=500), nullable=True),
        sa.Column("character_count", sa.Integer(), nullable=False),
        sa.Column("token_estimate", sa.Integer(), nullable=False),
        sa.Column("chunk_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "document_version_id", "chunk_index", name="uq_document_chunks_version_index"
        ),
        sa.CheckConstraint("chunk_index >= 0", name="ck_document_chunks_index_nonnegative"),
        sa.CheckConstraint(
            "character_count > 0", name="ck_document_chunks_characters_positive"
        ),
        sa.CheckConstraint("token_estimate > 0", name="ck_document_chunks_tokens_positive"),
        sa.CheckConstraint(
            "source_kind IN ('page','paragraph','table','sheet','text')",
            name="ck_document_chunks_source_kind",
        ),
    )
    op.create_index("ix_document_chunks_project_id", "document_chunks", ["project_id"])
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_index(
        "ix_document_chunks_document_version_id",
        "document_chunks",
        ["document_version_id"],
    )
    op.create_index("ix_document_chunks_source_kind", "document_chunks", ["source_kind"])

    op.create_table(
        "processing_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_processing_events_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_processing_events_document_id_documents"),
            nullable=False,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id",
                name="fk_processing_events_version_id_document_versions",
            ),
            nullable=False,
        ),
        sa.Column("processing_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("safe_message", sa.String(length=500), nullable=True),
        sa.Column("event_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('started','succeeded','failed')",
            name="ck_processing_events_event_type",
        ),
    )
    op.create_index("ix_processing_events_project_id", "processing_events", ["project_id"])
    op.create_index("ix_processing_events_document_id", "processing_events", ["document_id"])
    op.create_index(
        "ix_processing_events_version_id", "processing_events", ["document_version_id"]
    )
    op.create_index("ix_processing_events_created_at", "processing_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_processing_events_created_at", table_name="processing_events")
    op.drop_index("ix_processing_events_version_id", table_name="processing_events")
    op.drop_index("ix_processing_events_document_id", table_name="processing_events")
    op.drop_index("ix_processing_events_project_id", table_name="processing_events")
    op.drop_table("processing_events")

    op.drop_index("ix_document_chunks_source_kind", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document_version_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_project_id", table_name="document_chunks")
    op.drop_table("document_chunks")

    with op.batch_alter_table("document_versions") as batch:
        batch.drop_constraint(
            "ck_document_versions_chunk_count_nonnegative", type_="check"
        )
        batch.drop_column("extraction_completed_at")
        batch.drop_column("extraction_started_at")
        batch.drop_column("chunk_count")
        batch.drop_column("content_sha256")
        batch.drop_column("extractor_version")
        batch.drop_column("extraction_metadata")
        batch.drop_column("extracted_text")
        batch.drop_column("processing_run_id")
