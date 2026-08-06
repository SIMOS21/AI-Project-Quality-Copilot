"""Document-ingestion persistence models."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class DocumentType(enum.StrEnum):
    """Supported business document classifications."""

    KICKOFF_REPORT = "kickoff_report"
    AUDIT_REPORT = "audit_report"
    QUALITY_CHECKLIST = "quality_checklist"
    ACTION_PLAN = "action_plan"
    SKILL_MATRIX = "skill_matrix"
    ACTIVITY_REPORT = "activity_report"
    OTHER = "other"


class ProcessingStatus(enum.StrEnum):
    """Lifecycle status reserved for the document-processing pipeline."""

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class DocumentOrigin(enum.StrEnum):
    """Where a project document entered the evidence base."""

    PROJECT_UPLOAD = "project_upload"
    CHAT_ATTACHMENT = "chat_attachment"


class FileSecurityStatus(enum.StrEnum):
    """Outcome of the pre-storage security inspection."""

    LEGACY = "legacy"
    SAFE = "safe"
    WARNING = "warning"


class ChunkSourceKind(enum.StrEnum):
    """Source locator category used by curated/silver chunks."""

    PAGE = "page"
    PARAGRAPH = "paragraph"
    TABLE = "table"
    SHEET = "sheet"
    TEXT = "text"


class ProcessingEventType(enum.StrEnum):
    """Auditable document transformation lifecycle events."""

    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class IngestionEventType(enum.StrEnum):
    """Auditable ingestion actions."""

    UPLOAD = "upload"
    NEW_VERSION = "new_version"
    DUPLICATE_DETECTED = "duplicate_detected"
    VALIDATION_REJECTED = "validation_rejected"
    SOFT_DELETE = "soft_delete"
    DOWNLOAD = "download"


class IngestionEventStatus(enum.StrEnum):
    """Outcome of an ingestion event."""

    SUCCEEDED = "succeeded"
    REJECTED = "rejected"
    FAILED = "failed"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class Document(Base):
    """Logical project document whose immutable files live in versions."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("current_version >= 1", name="ck_documents_current_version_positive"),
        CheckConstraint(
            "origin IN ('project_upload','chat_attachment')",
            name="ck_documents_origin",
        ),
        Index("ix_documents_project_id", "project_id"),
        Index("ix_documents_uploaded_by", "uploaded_by"),
        Index("ix_documents_document_type", "document_type"),
        Index("ix_documents_origin", "origin"),
        Index("ix_documents_is_active", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_documents_project_id_projects"),
        nullable=False,
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_documents_uploaded_by_users"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    document_type: Mapped[DocumentType] = mapped_column(
        _enum(DocumentType, "document_type", 50), nullable=False, default=DocumentType.OTHER
    )
    origin: Mapped[DocumentOrigin] = mapped_column(
        _enum(DocumentOrigin, "document_origin", 30),
        nullable=False,
        default=DocumentOrigin.PROJECT_UPLOAD,
    )
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class DocumentVersion(Base):
    """Immutable raw/bronze file version."""

    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "version_number", name="uq_document_versions_document_version"
        ),
        CheckConstraint("version_number >= 1", name="ck_document_versions_number_positive"),
        CheckConstraint("file_size_bytes > 0", name="ck_document_versions_size_positive"),
        CheckConstraint(
            "chunk_count >= 0", name="ck_document_versions_chunk_count_nonnegative"
        ),
        CheckConstraint(
            "security_status IN ('legacy','safe','warning')",
            name="ck_document_versions_security_status",
        ),
        Index("ix_document_versions_document_id", "document_id"),
        Index("ix_document_versions_checksum_sha256", "checksum_sha256"),
        Index("ix_document_versions_processing_status", "processing_status"),
        Index("ix_document_versions_security_status", "security_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_document_versions_document_id_documents"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    security_status: Mapped[FileSecurityStatus] = mapped_column(
        _enum(FileSecurityStatus, "file_security_status", 20),
        nullable=False,
        default=FileSecurityStatus.LEGACY,
    )
    security_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    security_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        _enum(ProcessingStatus, "processing_status", 30),
        nullable=False,
        default=ProcessingStatus.UPLOADED,
    )
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_run_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True), nullable=True
    )
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    extractor_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extraction_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    extraction_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DocumentChunk(Base):
    """Curated/silver text chunk with source provenance."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id", "chunk_index", name="uq_document_chunks_version_index"
        ),
        CheckConstraint("chunk_index >= 0", name="ck_document_chunks_index_nonnegative"),
        CheckConstraint("character_count > 0", name="ck_document_chunks_characters_positive"),
        CheckConstraint("token_estimate > 0", name="ck_document_chunks_tokens_positive"),
        Index("ix_document_chunks_project_id", "project_id"),
        Index("ix_document_chunks_document_id", "document_id"),
        Index("ix_document_chunks_document_version_id", "document_version_id"),
        Index("ix_document_chunks_source_kind", "source_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_document_chunks_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_document_chunks_document_id_documents"),
        nullable=False,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id", name="fk_document_chunks_version_id_document_versions"
        ),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_kind: Mapped[ChunkSourceKind] = mapped_column(
        _enum(ChunkSourceKind, "chunk_source_kind", 30), nullable=False
    )
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    character_count: Mapped[int] = mapped_column(Integer, nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ProcessingEvent(Base):
    """Safe audit trail for curated/silver processing attempts."""

    __tablename__ = "processing_events"
    __table_args__ = (
        Index("ix_processing_events_project_id", "project_id"),
        Index("ix_processing_events_document_id", "document_id"),
        Index("ix_processing_events_version_id", "document_version_id"),
        Index("ix_processing_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_processing_events_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_processing_events_document_id_documents"),
        nullable=False,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id", name="fk_processing_events_version_id_document_versions"
        ),
        nullable=False,
    )
    processing_run_id: Mapped[uuid.UUID] = mapped_column(SAUuid(as_uuid=True), nullable=False)
    event_type: Mapped[ProcessingEventType] = mapped_column(
        _enum(ProcessingEventType, "processing_event_type", 30), nullable=False
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    safe_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class IngestionEvent(Base):
    """Safe audit trail for raw-ingestion actions and rejections."""

    __tablename__ = "ingestion_events"
    __table_args__ = (
        Index("ix_ingestion_events_project_id", "project_id"),
        Index("ix_ingestion_events_document_id", "document_id"),
        Index("ix_ingestion_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_ingestion_events_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_ingestion_events_document_id_documents"),
        nullable=True,
    )
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id", name="fk_ingestion_events_document_version_id_versions"
        ),
        nullable=True,
    )
    event_type: Mapped[IngestionEventType] = mapped_column(
        _enum(IngestionEventType, "ingestion_event_type", 50), nullable=False
    )
    status: Mapped[IngestionEventStatus] = mapped_column(
        _enum(IngestionEventStatus, "ingestion_event_status", 30), nullable=False
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    safe_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
