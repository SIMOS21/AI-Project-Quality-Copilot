"""Public schemas for raw ingestion and curated document processing."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.document import (
    ChunkSourceKind,
    DocumentOrigin,
    DocumentType,
    FileSecurityStatus,
    ProcessingStatus,
)


class DocumentVersionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_number: int
    stored_filename: str
    mime_type: str
    file_extension: str
    file_size_bytes: int
    checksum_sha256: str
    security_status: FileSecurityStatus = FileSecurityStatus.LEGACY
    security_report: dict[str, Any] | None = None
    security_scanned_at: datetime | None = None
    processing_status: ProcessingStatus
    processing_error: str | None
    extractor_version: str | None = None
    content_sha256: str | None = None
    chunk_count: int = 0
    extraction_started_at: datetime | None = None
    extraction_completed_at: datetime | None = None
    created_at: datetime


class DocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    uploaded_by: uuid.UUID
    original_filename: str
    document_type: DocumentType
    origin: DocumentOrigin = DocumentOrigin.PROJECT_UPLOAD
    current_version: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    version: DocumentVersionPublic


class DocumentUpdateRequest(BaseModel):
    """Editable document metadata that affects evidence filtering."""

    model_config = ConfigDict(extra="forbid")

    document_type: DocumentType


class UploadResult(BaseModel):
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    project_id: uuid.UUID
    original_filename: str
    document_type: DocumentType
    version_number: int
    mime_type: str
    file_size_bytes: int
    checksum_sha256: str
    security_status: FileSecurityStatus = FileSecurityStatus.LEGACY
    security_report: dict[str, Any] | None = None
    security_scanned_at: datetime | None = None
    processing_status: ProcessingStatus
    reused_existing: bool = False
    knowledge_base_version: int
    created_at: datetime


class DocumentListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    document_type: DocumentType | None = None
    processing_status: ProcessingStatus | None = None
    is_active: bool = True
    search: str | None = Field(default=None, max_length=255)


class ProcessingResult(BaseModel):
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    version_number: int
    processing_status: ProcessingStatus
    extractor_version: str
    content_sha256: str
    character_count: int
    chunk_count: int
    extraction_metadata: dict[str, Any]
    knowledge_base_version: int
    extraction_started_at: datetime | None
    extraction_completed_at: datetime | None


class ProcessedContentPublic(BaseModel):
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    version_number: int
    original_filename: str
    document_type: DocumentType
    processing_status: ProcessingStatus
    extracted_text: str
    extractor_version: str
    content_sha256: str
    chunk_count: int
    extraction_metadata: dict[str, Any]
    extraction_completed_at: datetime | None


class DocumentChunkPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    content: str
    source_kind: ChunkSourceKind
    page_number: int | None
    sheet_name: str | None
    section_title: str | None
    character_count: int
    token_estimate: int
    chunk_metadata: dict[str, Any] | None
    created_at: datetime
