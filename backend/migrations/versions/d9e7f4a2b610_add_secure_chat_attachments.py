"""Add security-scanned files attached to RAG conversations.

Revision ID: d9e7f4a2b610
Revises: c8d4e6f1a205
"""

from alembic import op
import sqlalchemy as sa

revision = "d9e7f4a2b610"
down_revision = "c8d4e6f1a205"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("origin", sa.String(length=30), nullable=True),
    )
    op.execute("UPDATE documents SET origin='project_upload' WHERE origin IS NULL")
    op.alter_column("documents", "origin", nullable=False)
    op.create_check_constraint(
        "ck_documents_origin",
        "documents",
        "origin IN ('project_upload','chat_attachment')",
    )
    op.create_index("ix_documents_origin", "documents", ["origin"])

    op.add_column(
        "document_versions",
        sa.Column("security_status", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "document_versions",
        sa.Column("security_report", sa.JSON(), nullable=True),
    )
    op.add_column(
        "document_versions",
        sa.Column("security_scanned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE document_versions SET security_status='legacy' "
        "WHERE security_status IS NULL"
    )
    op.alter_column("document_versions", "security_status", nullable=False)
    op.create_check_constraint(
        "ck_document_versions_security_status",
        "document_versions",
        "security_status IN ('legacy','safe','warning')",
    )
    op.create_index(
        "ix_document_versions_security_status",
        "document_versions",
        ["security_status"],
    )

    op.create_table(
        "chat_attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=150), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("security_status", sa.String(length=20), nullable=False),
        sa.Column("security_report", sa.JSON(), nullable=False),
        sa.Column("reused_existing", sa.Boolean(), nullable=False),
        sa.Column("safe_error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('ready','failed','removed')",
            name="ck_chat_attachments_status",
        ),
        sa.CheckConstraint(
            "security_status IN ('legacy','safe','warning')",
            name="ck_chat_attachments_security_status",
        ),
        sa.CheckConstraint(
            "file_size_bytes > 0",
            name="ck_chat_attachments_size_positive",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversations.id"],
            name="fk_chat_attachments_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_chat_attachments_project_id_projects",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_chat_attachments_document_id_documents",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_chat_attachments_version_id_document_versions",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["users.id"],
            name="fk_chat_attachments_uploaded_by_users",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id",
            "document_version_id",
            name="uq_chat_attachments_conversation_version",
        ),
    )
    op.create_index(
        "ix_chat_attachments_conversation_id",
        "chat_attachments",
        ["conversation_id"],
    )
    op.create_index(
        "ix_chat_attachments_project_id",
        "chat_attachments",
        ["project_id"],
    )
    op.create_index(
        "ix_chat_attachments_document_id",
        "chat_attachments",
        ["document_id"],
    )
    op.create_index(
        "ix_chat_attachments_status",
        "chat_attachments",
        ["status"],
    )
    op.create_index(
        "ix_chat_attachments_created_at",
        "chat_attachments",
        ["created_at"],
    )

    op.create_table(
        "chat_message_attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("attachment_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["chat_messages.id"],
            name="fk_chat_message_attachments_message_id_messages",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["chat_attachments.id"],
            name="fk_chat_message_attachments_attachment_id_attachments",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "message_id",
            "attachment_id",
            name="uq_chat_message_attachments_message_attachment",
        ),
    )
    op.create_index(
        "ix_chat_message_attachments_message_id",
        "chat_message_attachments",
        ["message_id"],
    )
    op.create_index(
        "ix_chat_message_attachments_attachment_id",
        "chat_message_attachments",
        ["attachment_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_chat_message_attachments_attachment_id",
        table_name="chat_message_attachments",
    )
    op.drop_index(
        "ix_chat_message_attachments_message_id",
        table_name="chat_message_attachments",
    )
    op.drop_table("chat_message_attachments")

    op.drop_index("ix_chat_attachments_created_at", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_status", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_document_id", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_project_id", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_conversation_id", table_name="chat_attachments")
    op.drop_table("chat_attachments")

    op.drop_index(
        "ix_document_versions_security_status",
        table_name="document_versions",
    )
    op.drop_constraint(
        "ck_document_versions_security_status",
        "document_versions",
        type_="check",
    )
    op.drop_column("document_versions", "security_scanned_at")
    op.drop_column("document_versions", "security_report")
    op.drop_column("document_versions", "security_status")

    op.drop_index("ix_documents_origin", table_name="documents")
    op.drop_constraint("ck_documents_origin", "documents", type_="check")
    op.drop_column("documents", "origin")
