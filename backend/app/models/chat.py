"""Project-scoped RAG conversations, messages, and citation snapshots."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.models.document import FileSecurityStatus


class ChatConversationStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ChatMessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatAttachmentStatus(enum.StrEnum):
    READY = "ready"
    FAILED = "failed"
    REMOVED = "removed"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class ChatConversation(Base):
    __tablename__ = "chat_conversations"
    __table_args__ = (
        CheckConstraint(
            "knowledge_base_version >= 1",
            name="ck_chat_conversations_kb_positive",
        ),
        Index("ix_chat_conversations_project_id", "project_id"),
        Index("ix_chat_conversations_created_by", "created_by"),
        Index("ix_chat_conversations_status", "status"),
        Index("ix_chat_conversations_updated_at", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_chat_conversations_project_id_projects"),
        nullable=False,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_chat_conversations_created_by_users"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[ChatConversationStatus] = mapped_column(
        _enum(ChatConversationStatus, "chat_conversation_status", 20),
        nullable=False,
        default=ChatConversationStatus.ACTIVE,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    knowledge_base_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_messages_conversation_id", "conversation_id"),
        Index("ix_chat_messages_project_id", "project_id"),
        Index("ix_chat_messages_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_conversations.id",
            name="fk_chat_messages_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_chat_messages_project_id_projects"),
        nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_chat_messages_created_by_users"),
        nullable=True,
    )
    role: Mapped[ChatMessageRole] = mapped_column(
        _enum(ChatMessageRole, "chat_message_role", 20), nullable=False
    )
    content: Mapped[str] = mapped_column(Text(), nullable=False)
    grounded: Mapped[bool | None] = mapped_column(Boolean(), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    retrieval_metadata: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    usage_metadata: Mapped[dict | None] = mapped_column(JSON(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ChatCitation(Base):
    __tablename__ = "chat_citations"
    __table_args__ = (
        CheckConstraint(
            "source_rank >= 1", name="ck_chat_citations_rank_positive"
        ),
        Index("ix_chat_citations_message_id", "message_id"),
        Index("ix_chat_citations_document_id", "document_id"),
        Index("ix_chat_citations_chunk_id", "chunk_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_messages.id",
            name="fk_chat_citations_message_id_messages",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_chunks.id",
            name="fk_chat_citations_chunk_id_chunks",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "documents.id",
            name="fk_chat_citations_document_id_documents",
        ),
        nullable=False,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id",
            name="fk_chat_citations_version_id_document_versions",
        ),
        nullable=False,
    )
    source_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    quote: Mapped[str] = mapped_column(Text(), nullable=False)
    score: Mapped[float] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ChatAttachment(Base):
    """A security-scanned project document exposed inside one conversation."""

    __tablename__ = "chat_attachments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ready','failed','removed')",
            name="ck_chat_attachments_status",
        ),
        CheckConstraint(
            "security_status IN ('legacy','safe','warning')",
            name="ck_chat_attachments_security_status",
        ),
        CheckConstraint(
            "file_size_bytes > 0",
            name="ck_chat_attachments_size_positive",
        ),
        UniqueConstraint(
            "conversation_id",
            "document_version_id",
            name="uq_chat_attachments_conversation_version",
        ),
        Index("ix_chat_attachments_conversation_id", "conversation_id"),
        Index("ix_chat_attachments_project_id", "project_id"),
        Index("ix_chat_attachments_document_id", "document_id"),
        Index("ix_chat_attachments_status", "status"),
        Index("ix_chat_attachments_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_conversations.id",
            name="fk_chat_attachments_conversation_id_conversations",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_chat_attachments_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_chat_attachments_document_id_documents"),
        nullable=False,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id",
            name="fk_chat_attachments_version_id_document_versions",
        ),
        nullable=False,
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_chat_attachments_uploaded_by_users"),
        nullable=False,
    )
    status: Mapped[ChatAttachmentStatus] = mapped_column(
        _enum(ChatAttachmentStatus, "chat_attachment_status", 20),
        nullable=False,
        default=ChatAttachmentStatus.READY,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    security_status: Mapped[FileSecurityStatus] = mapped_column(
        _enum(FileSecurityStatus, "chat_attachment_security_status", 20),
        nullable=False,
    )
    security_report: Mapped[dict] = mapped_column(JSON(), nullable=False, default=dict)
    reused_existing: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    removed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ChatMessageAttachment(Base):
    """Auditable association between a user message and selected attachments."""

    __tablename__ = "chat_message_attachments"
    __table_args__ = (
        UniqueConstraint(
            "message_id",
            "attachment_id",
            name="uq_chat_message_attachments_message_attachment",
        ),
        Index("ix_chat_message_attachments_message_id", "message_id"),
        Index("ix_chat_message_attachments_attachment_id", "attachment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_messages.id",
            name="fk_chat_message_attachments_message_id_messages",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    attachment_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_attachments.id",
            name="fk_chat_message_attachments_attachment_id_attachments",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
