"""add grounded RAG chat

Revision ID: d3c7a9e5f204
Revises: b8f4d1c2e907
Create Date: 2026-07-27 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d3c7a9e5f204"
down_revision: str | None = "b8f4d1c2e907"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "projects.id",
                name="fk_chat_conversations_project_id_projects",
            ),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_chat_conversations_created_by_users",
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("knowledge_base_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active','archived')",
            name="ck_chat_conversations_status",
        ),
        sa.CheckConstraint(
            "knowledge_base_version >= 1",
            name="ck_chat_conversations_kb_positive",
        ),
    )
    op.create_index(
        "ix_chat_conversations_project_id",
        "chat_conversations",
        ["project_id"],
    )
    op.create_index(
        "ix_chat_conversations_created_by",
        "chat_conversations",
        ["created_by"],
    )
    op.create_index(
        "ix_chat_conversations_status",
        "chat_conversations",
        ["status"],
    )
    op.create_index(
        "ix_chat_conversations_updated_at",
        "chat_conversations",
        ["updated_at"],
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "chat_conversations.id",
                name="fk_chat_messages_conversation_id_conversations",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "projects.id",
                name="fk_chat_messages_project_id_projects",
            ),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_chat_messages_created_by_users",
            ),
            nullable=True,
        ),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("grounded", sa.Boolean(), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("retrieval_metadata", sa.JSON(), nullable=True),
        sa.Column("usage_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('user','assistant')",
            name="ck_chat_messages_role",
        ),
    )
    op.create_index(
        "ix_chat_messages_conversation_id",
        "chat_messages",
        ["conversation_id"],
    )
    op.create_index(
        "ix_chat_messages_project_id",
        "chat_messages",
        ["project_id"],
    )
    op.create_index(
        "ix_chat_messages_created_at",
        "chat_messages",
        ["created_at"],
    )

    op.create_table(
        "chat_citations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "message_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "chat_messages.id",
                name="fk_chat_citations_message_id_messages",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "chunk_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_chunks.id",
                name="fk_chat_citations_chunk_id_chunks",
            ),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "documents.id",
                name="fk_chat_citations_document_id_documents",
            ),
            nullable=False,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id",
                name="fk_chat_citations_version_id_document_versions",
            ),
            nullable=False,
        ),
        sa.Column("source_rank", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=30), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("section_title", sa.String(length=500), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_rank >= 1",
            name="ck_chat_citations_rank_positive",
        ),
    )
    op.create_index(
        "ix_chat_citations_message_id",
        "chat_citations",
        ["message_id"],
    )
    op.create_index(
        "ix_chat_citations_document_id",
        "chat_citations",
        ["document_id"],
    )
    op.create_index(
        "ix_chat_citations_chunk_id",
        "chat_citations",
        ["chunk_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_chat_citations_chunk_id", table_name="chat_citations")
    op.drop_index("ix_chat_citations_document_id", table_name="chat_citations")
    op.drop_index("ix_chat_citations_message_id", table_name="chat_citations")
    op.drop_table("chat_citations")
    op.drop_index("ix_chat_messages_created_at", table_name="chat_messages")
    op.drop_index("ix_chat_messages_project_id", table_name="chat_messages")
    op.drop_index("ix_chat_messages_conversation_id", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chat_conversations_updated_at", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_status", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_created_by", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_project_id", table_name="chat_conversations")
    op.drop_table("chat_conversations")
