"""Data access for raw document ingestion."""

import uuid
from datetime import datetime

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session

from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentOrigin,
    DocumentType,
    DocumentVersion,
    FileSecurityStatus,
    IngestionEvent,
    IngestionEventStatus,
    IngestionEventType,
    ProcessingEvent,
    ProcessingEventType,
    ProcessingStatus,
)


class DocumentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def acquire_project_ingestion_lock(self, project_id: uuid.UUID) -> None:
        """Serialize same-project uploads on PostgreSQL.

        SQLite unit tests execute sequentially, so this is intentionally a no-op there.
        """
        if self.db.get_bind().dialect.name == "postgresql":
            key = int.from_bytes(project_id.bytes[:8], "big", signed=True)
            self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def get_document(self, project_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        return self.db.execute(
            select(Document).where(Document.id == document_id, Document.project_id == project_id)
        ).scalar_one_or_none()

    def get_document_for_update(
        self, project_id: uuid.UUID, document_id: uuid.UUID
    ) -> Document | None:
        stmt = select(Document).where(
            Document.id == document_id, Document.project_id == project_id
        )
        if self.db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self.db.execute(stmt).scalar_one_or_none()

    def find_active_checksum(
        self, project_id: uuid.UUID, checksum_sha256: str
    ) -> DocumentVersion | None:
        return self.db.execute(
            select(DocumentVersion)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
                DocumentVersion.checksum_sha256 == checksum_sha256,
            )
            .limit(1)
        ).scalar_one_or_none()

    def create_document(
        self,
        *,
        project_id: uuid.UUID,
        uploaded_by: uuid.UUID,
        original_filename: str,
        document_type: DocumentType,
        origin: DocumentOrigin,
    ) -> Document:
        document = Document(
            project_id=project_id,
            uploaded_by=uploaded_by,
            original_filename=original_filename,
            document_type=document_type,
            origin=origin,
            current_version=1,
            is_active=True,
        )
        self.db.add(document)
        self.db.flush()
        return document

    def create_version(
        self,
        *,
        document_id: uuid.UUID,
        version_number: int,
        stored_filename: str,
        mime_type: str,
        file_extension: str,
        file_size_bytes: int,
        storage_path: str,
        checksum_sha256: str,
        security_status: FileSecurityStatus,
        security_report: dict[str, object],
        security_scanned_at: datetime,
    ) -> DocumentVersion:
        version = DocumentVersion(
            document_id=document_id,
            version_number=version_number,
            stored_filename=stored_filename,
            mime_type=mime_type,
            file_extension=file_extension,
            file_size_bytes=file_size_bytes,
            storage_path=storage_path,
            checksum_sha256=checksum_sha256,
            security_status=security_status,
            security_report=security_report,
            security_scanned_at=security_scanned_at,
            processing_status=ProcessingStatus.UPLOADED,
        )
        self.db.add(version)
        self.db.flush()
        return version

    def create_event(
        self,
        *,
        project_id: uuid.UUID,
        event_type: IngestionEventType,
        status: IngestionEventStatus,
        document_id: uuid.UUID | None = None,
        document_version_id: uuid.UUID | None = None,
        error_code: str | None = None,
        safe_message: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> IngestionEvent:
        event = IngestionEvent(
            project_id=project_id,
            document_id=document_id,
            document_version_id=document_version_id,
            event_type=event_type,
            status=status,
            error_code=error_code,
            safe_message=safe_message,
            event_metadata=metadata,
        )
        self.db.add(event)
        self.db.flush()
        return event

    def get_version(self, document_id: uuid.UUID, version_number: int) -> DocumentVersion | None:
        return self.db.execute(
            select(DocumentVersion).where(
                DocumentVersion.document_id == document_id,
                DocumentVersion.version_number == version_number,
            )
        ).scalar_one_or_none()

    def current_version(self, document: Document) -> DocumentVersion:
        version = self.get_version(document.id, document.current_version)
        if version is None:  # database invariant failure
            raise RuntimeError("Current document version is missing.")
        return version

    def list_versions(self, document_id: uuid.UUID) -> list[DocumentVersion]:
        return list(
            self.db.execute(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
                .order_by(DocumentVersion.version_number.desc())
            ).scalars()
        )

    def list_documents(
        self,
        *,
        project_id: uuid.UUID,
        page: int,
        page_size: int,
        document_type: DocumentType | None,
        processing_status: ProcessingStatus | None,
        is_active: bool,
        search: str | None,
    ) -> tuple[list[tuple[Document, DocumentVersion]], int]:
        current_join = (
            DocumentVersion.document_id == Document.id
        ) & (DocumentVersion.version_number == Document.current_version)
        filters = [Document.project_id == project_id, Document.is_active.is_(is_active)]
        if document_type is not None:
            filters.append(Document.document_type == document_type)
        if processing_status is not None:
            filters.append(DocumentVersion.processing_status == processing_status)
        if search:
            pattern = f"%{search.strip().lower()}%"
            filters.append(func.lower(Document.original_filename).like(pattern))

        count_stmt = (
            select(func.count())
            .select_from(Document)
            .join(DocumentVersion, current_join)
            .where(*filters)
        )
        stmt: Select[tuple[Document, DocumentVersion]] = (
            select(Document, DocumentVersion)
            .join(DocumentVersion, current_join)
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        total = self.db.execute(count_stmt).scalar_one()
        return list(self.db.execute(stmt).all()), total

    def acquire_version_processing_lock(self, version_id: uuid.UUID) -> None:
        """Serialize processing mutations for one document version on PostgreSQL."""
        if self.db.get_bind().dialect.name == "postgresql":
            key = int.from_bytes(version_id.bytes[:8], "big", signed=True)
            self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def get_version_for_update(
        self, document_id: uuid.UUID, version_number: int
    ) -> DocumentVersion | None:
        stmt = select(DocumentVersion).where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.version_number == version_number,
        )
        if self.db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self.db.execute(stmt).scalar_one_or_none()

    def delete_chunks(self, document_version_id: uuid.UUID) -> None:
        chunks = self.db.execute(
            select(DocumentChunk).where(
                DocumentChunk.document_version_id == document_version_id
            )
        ).scalars()
        for chunk in chunks:
            self.db.delete(chunk)
        self.db.flush()

    def create_chunk(
        self,
        *,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
        document_version_id: uuid.UUID,
        chunk_index: int,
        content: str,
        source_kind: ChunkSourceKind,
        page_number: int | None,
        sheet_name: str | None,
        section_title: str | None,
        character_count: int,
        token_estimate: int,
        metadata: dict[str, object] | None,
    ) -> DocumentChunk:
        chunk = DocumentChunk(
            project_id=project_id,
            document_id=document_id,
            document_version_id=document_version_id,
            chunk_index=chunk_index,
            content=content,
            source_kind=source_kind,
            page_number=page_number,
            sheet_name=sheet_name,
            section_title=section_title,
            character_count=character_count,
            token_estimate=token_estimate,
            chunk_metadata=metadata,
        )
        self.db.add(chunk)
        return chunk

    def list_chunks(
        self, *, document_version_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[DocumentChunk], int]:
        total = self.db.execute(
            select(func.count()).select_from(DocumentChunk).where(
                DocumentChunk.document_version_id == document_version_id
            )
        ).scalar_one()
        items = list(
            self.db.execute(
                select(DocumentChunk)
                .where(DocumentChunk.document_version_id == document_version_id)
                .order_by(DocumentChunk.chunk_index.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def create_processing_event(
        self,
        *,
        project_id: uuid.UUID,
        document_id: uuid.UUID,
        document_version_id: uuid.UUID,
        processing_run_id: uuid.UUID,
        event_type: ProcessingEventType,
        error_code: str | None = None,
        safe_message: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> ProcessingEvent:
        event = ProcessingEvent(
            project_id=project_id,
            document_id=document_id,
            document_version_id=document_version_id,
            processing_run_id=processing_run_id,
            event_type=event_type,
            error_code=error_code,
            safe_message=safe_message,
            event_metadata=metadata,
        )
        self.db.add(event)
        self.db.flush()
        return event

