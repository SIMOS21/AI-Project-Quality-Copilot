"""create document ingestion tables

Revision ID: 8b4f2c9d7a10
Revises: 3e0dc49c04fe
Create Date: 2026-07-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8b4f2c9d7a10"
down_revision: str | None = "3e0dc49c04fe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_documents_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_documents_uploaded_by_users"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("document_type", sa.String(length=50), nullable=False, server_default="other"),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("current_version >= 1", name="ck_documents_current_version_positive"),
        sa.CheckConstraint(
            "document_type IN ('kickoff_report','audit_report','quality_checklist',"
            "'action_plan','skill_matrix','activity_report','other')",
            name="ck_documents_document_type",
        ),
    )
    op.create_index("ix_documents_project_id", "documents", ["project_id"])
    op.create_index("ix_documents_uploaded_by", "documents", ["uploaded_by"])
    op.create_index("ix_documents_document_type", "documents", ["document_type"])
    op.create_index("ix_documents_is_active", "documents", ["is_active"])

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_document_versions_document_id_documents"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=150), nullable=False),
        sa.Column("file_extension", sa.String(length=10), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "processing_status",
            sa.String(length=30),
            nullable=False,
            server_default="uploaded",
        ),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "document_id", "version_number", name="uq_document_versions_document_version"
        ),
        sa.CheckConstraint("version_number >= 1", name="ck_document_versions_number_positive"),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_document_versions_size_positive"),
        sa.CheckConstraint(
            "processing_status IN ('uploaded','processing','processed','failed')",
            name="ck_document_versions_processing_status",
        ),
    )
    op.create_index("ix_document_versions_document_id", "document_versions", ["document_id"])
    op.create_index(
        "ix_document_versions_checksum_sha256", "document_versions", ["checksum_sha256"]
    )
    op.create_index(
        "ix_document_versions_processing_status", "document_versions", ["processing_status"]
    )

    op.create_table(
        "ingestion_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_ingestion_events_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_ingestion_events_document_id_documents"),
            nullable=True,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id", name="fk_ingestion_events_document_version_id_versions"
            ),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("safe_message", sa.String(length=500), nullable=True),
        sa.Column("event_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('upload','new_version','duplicate_detected',"
            "'validation_rejected','soft_delete','download')",
            name="ck_ingestion_events_event_type",
        ),
        sa.CheckConstraint(
            "status IN ('succeeded','rejected','failed')",
            name="ck_ingestion_events_status",
        ),
    )
    op.create_index("ix_ingestion_events_project_id", "ingestion_events", ["project_id"])
    op.create_index("ix_ingestion_events_document_id", "ingestion_events", ["document_id"])
    op.create_index("ix_ingestion_events_created_at", "ingestion_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_events_created_at", table_name="ingestion_events")
    op.drop_index("ix_ingestion_events_document_id", table_name="ingestion_events")
    op.drop_index("ix_ingestion_events_project_id", table_name="ingestion_events")
    op.drop_table("ingestion_events")

    op.drop_index("ix_document_versions_processing_status", table_name="document_versions")
    op.drop_index("ix_document_versions_checksum_sha256", table_name="document_versions")
    op.drop_index("ix_document_versions_document_id", table_name="document_versions")
    op.drop_table("document_versions")

    op.drop_index("ix_documents_is_active", table_name="documents")
    op.drop_index("ix_documents_document_type", table_name="documents")
    op.drop_index("ix_documents_uploaded_by", table_name="documents")
    op.drop_index("ix_documents_project_id", table_name="documents")
    op.drop_table("documents")
