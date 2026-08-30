"""Curated/silver document extraction and chunk persistence."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.base import utcnow
from app.ingestion.storage import StorageOperationError
from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentVersion,
    ProcessingEventType,
    ProcessingStatus,
)
from app.models.project import ProjectStatus
from app.models.user import User
from app.processing.chunking import build_chunks
from app.processing.errors import (
    NoExtractableContentError,
    ProcessingError,
    ProcessingInProgressError,
    ProcessingLimitExceededError,
    ProcessingNotCompletedError,
    ProcessingRunSupersededError,
    SourceFileUnavailableError,
)
from app.processing.normalization import normalize_text
from app.processing.registry import get_extractor
from app.repositories.document_repository import DocumentRepository
from app.services.document_service import (
    DocumentInactiveError,
    DocumentNotFoundError,
    ProjectArchivedError,
    _load_accessible_project,
    _storage,
)

logger = get_logger(__name__)


@dataclass(frozen=True)
class ProcessingOutcome:
    document: Document
    version: DocumentVersion
    knowledge_base_version: int


@dataclass(frozen=True)
class ContentOutcome:
    document: Document
    version: DocumentVersion


def _load_document_and_version(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    require_active: bool = True,
) -> tuple[Document, DocumentVersion]:
    _load_accessible_project(db, actor=actor, project_id=project_id)
    repo = DocumentRepository(db)
    document = repo.get_document(project_id, document_id)
    if document is None:
        raise DocumentNotFoundError()
    if require_active and not document.is_active:
        raise DocumentInactiveError()
    version = repo.get_version(document.id, version_number)
    if version is None:
        raise DocumentNotFoundError()
    return document, version


def _claim_processing_run(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
) -> tuple[Document, DocumentVersion, uuid.UUID]:
    run_id = uuid.uuid4()
    repo = DocumentRepository(db)
    try:
        project = _load_accessible_project(
            db, actor=actor, project_id=project_id, for_update=True
        )
        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()
        document = repo.get_document_for_update(project_id, document_id)
        if document is None:
            raise DocumentNotFoundError()
        if not document.is_active:
            raise DocumentInactiveError()
        version = repo.get_version_for_update(document.id, version_number)
        if version is None:
            raise DocumentNotFoundError()
        repo.acquire_version_processing_lock(version.id)
        if version.processing_status == ProcessingStatus.PROCESSING:
            raise ProcessingInProgressError()
        version.processing_status = ProcessingStatus.PROCESSING
        version.processing_error = None
        version.processing_run_id = run_id
        version.extraction_started_at = utcnow()
        repo.create_processing_event(
            project_id=project_id,
            document_id=document.id,
            document_version_id=version.id,
            processing_run_id=run_id,
            event_type=ProcessingEventType.STARTED,
            metadata={"version_number": version_number},
        )
        db.commit()
        db.refresh(document)
        db.refresh(version)
        return document, version, run_id
    except Exception:
        db.rollback()
        raise


def _record_failure(
    db: Session,
    *,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    run_id: uuid.UUID,
    error: ProcessingError,
) -> None:
    repo = DocumentRepository(db)
    try:
        version = repo.get_version_for_update(document_id, version_number)
        if version is None or version.processing_run_id != run_id:
            db.rollback()
            return
        repo.acquire_version_processing_lock(version.id)
        version.processing_status = ProcessingStatus.FAILED
        version.processing_error = error.safe_message
        version.processing_run_id = None
        version.extraction_completed_at = utcnow()
        repo.create_processing_event(
            project_id=project_id,
            document_id=document_id,
            document_version_id=version.id,
            processing_run_id=run_id,
            event_type=ProcessingEventType.FAILED,
            error_code=error.code,
            safe_message=error.safe_message,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Unable to persist document-processing failure")


def process_document_version(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
) -> ProcessingOutcome:
    """Extract, normalize, chunk, and atomically replace curated content."""
    document, claimed_version, run_id = _claim_processing_run(
        db,
        actor=actor,
        project_id=project_id,
        document_id=document_id,
        version_number=version_number,
    )

    try:
        try:
            absolute_path = _storage(settings).resolve_relative(claimed_version.storage_path)
        except StorageOperationError as exc:
            raise SourceFileUnavailableError() from exc
        if not absolute_path.is_file():
            raise SourceFileUnavailableError()

        extractor = get_extractor(claimed_version.file_extension, settings)
        result = extractor.extract(Path(absolute_path))
        normalized_units = [
            unit for unit in result.units if normalize_text(unit.text)
        ]
        normalized_texts = [
            unit.text.strip()
            if unit.source_kind == "sheet"
            else normalize_text(unit.text)
            for unit in normalized_units
        ]
        full_text = "\n\n".join(text for text in normalized_texts if text).strip()
        if not full_text:
            raise NoExtractableContentError()
        if len(full_text) > settings.max_extracted_characters:
            raise ProcessingLimitExceededError()
        if settings.chunk_overlap_chars >= settings.chunk_size_chars:
            raise ProcessingLimitExceededError()
        chunks = build_chunks(
            normalized_units,
            max_chars=settings.chunk_size_chars,
            overlap_chars=settings.chunk_overlap_chars,
        )
        if not chunks:
            raise NoExtractableContentError()
        content_sha256 = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        extractor_version = f"{extractor.name}:{extractor.version}"

        repo = DocumentRepository(db)
        try:
            project = _load_accessible_project(
                db, actor=actor, project_id=project_id, for_update=True
            )
            if project.status == ProjectStatus.ARCHIVED:
                raise ProjectArchivedError()
            stored_document = repo.get_document_for_update(project_id, document_id)
            if stored_document is None or not stored_document.is_active:
                raise DocumentInactiveError()
            version = repo.get_version_for_update(stored_document.id, version_number)
            if version is None:
                raise DocumentNotFoundError()
            repo.acquire_version_processing_lock(version.id)
            if version.processing_run_id != run_id:
                raise ProcessingRunSupersededError()

            repo.delete_chunks(version.id)
            for index, chunk in enumerate(chunks):
                repo.create_chunk(
                    project_id=project_id,
                    document_id=stored_document.id,
                    document_version_id=version.id,
                    chunk_index=index,
                    content=chunk.content,
                    source_kind=ChunkSourceKind(chunk.source_kind),
                    page_number=chunk.page_number,
                    sheet_name=chunk.sheet_name,
                    section_title=chunk.section_title,
                    character_count=chunk.character_count,
                    token_estimate=chunk.token_estimate,
                    metadata=chunk.metadata,
                )
            metadata = dict(result.metadata)
            metadata.update(
                {
                    "warnings": result.warnings,
                    "unit_count": len(normalized_units),
                    "chunk_count": len(chunks),
                    "character_count": len(full_text),
                }
            )
            version.extracted_text = full_text
            version.extraction_metadata = metadata
            version.extractor_version = extractor_version[:100]
            version.content_sha256 = content_sha256
            version.chunk_count = len(chunks)
            version.processing_status = ProcessingStatus.PROCESSED
            version.processing_error = None
            version.processing_run_id = None
            version.extraction_completed_at = utcnow()
            project.knowledge_base_version += 1
            db.flush()
            repo.create_processing_event(
                project_id=project_id,
                document_id=stored_document.id,
                document_version_id=version.id,
                processing_run_id=run_id,
                event_type=ProcessingEventType.SUCCEEDED,
                metadata={
                    "version_number": version_number,
                    "extractor_version": extractor_version[:100],
                    "chunk_count": len(chunks),
                    "character_count": len(full_text),
                    "content_sha256": content_sha256,
                },
            )
            db.commit()
            db.refresh(stored_document)
            db.refresh(version)
            db.refresh(project)
            return ProcessingOutcome(
                stored_document, version, project.knowledge_base_version
            )
        except Exception:
            db.rollback()
            raise
    except ProcessingError as exc:
        _record_failure(
            db,
            project_id=project_id,
            document_id=document.id,
            version_number=version_number,
            run_id=run_id,
            error=exc,
        )
        raise
    except Exception as exc:
        logger.exception("Unexpected document-processing failure")
        safe_error = ProcessingError()
        _record_failure(
            db,
            project_id=project_id,
            document_id=document.id,
            version_number=version_number,
            run_id=run_id,
            error=safe_error,
        )
        raise safe_error from exc


def get_processed_content(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
) -> ContentOutcome:
    document, version = _load_document_and_version(
        db,
        actor=actor,
        project_id=project_id,
        document_id=document_id,
        version_number=version_number,
        require_active=False,
    )
    if version.processing_status != ProcessingStatus.PROCESSED or not version.extracted_text:
        raise ProcessingNotCompletedError()
    return ContentOutcome(document, version)


def list_processed_chunks(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    page: int,
    page_size: int,
) -> tuple[list[DocumentChunk], int]:
    document, version = _load_document_and_version(
        db,
        actor=actor,
        project_id=project_id,
        document_id=document_id,
        version_number=version_number,
        require_active=False,
    )
    if version.processing_status != ProcessingStatus.PROCESSED:
        raise ProcessingNotCompletedError()
    return DocumentRepository(db).list_chunks(
        document_version_id=version.id, page=page, page_size=page_size
    )
