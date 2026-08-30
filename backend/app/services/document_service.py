"""Secure raw/bronze document-ingestion business logic."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.base import utcnow
from app.ingestion.file_upload import FileUploadConnector
from app.ingestion.security import FileSecurityScanner
from app.ingestion.storage import LocalRawStorage, StorageOperationError
from app.ingestion.validation import UploadLimits, UploadValidationError
from app.models.document import (
    Document,
    DocumentOrigin,
    DocumentType,
    DocumentVersion,
    FileSecurityStatus,
    IngestionEventStatus,
    IngestionEventType,
    ProcessingStatus,
)
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.repositories.document_repository import DocumentRepository
from app.repositories.project_repository import ProjectRepository

logger = get_logger(__name__)


class DocumentServiceError(Exception):
    code = "DOCUMENT_ERROR"
    safe_message = "The document operation could not be completed."


class ProjectNotFoundError(DocumentServiceError):
    code = "PROJECT_NOT_FOUND"
    safe_message = "Project not found."


class ProjectArchivedError(DocumentServiceError):
    code = "PROJECT_ARCHIVED"
    safe_message = "Archived projects cannot accept document changes."


class DocumentNotFoundError(DocumentServiceError):
    code = "DOCUMENT_NOT_FOUND"
    safe_message = "Document not found."


class DocumentInactiveError(DocumentServiceError):
    code = "DOCUMENT_INACTIVE"
    safe_message = "Inactive documents cannot receive new versions."


class DuplicateDocumentError(DocumentServiceError):
    code = "DUPLICATE_DOCUMENT"
    safe_message = "This file already exists in the project."


class StorageFailureError(DocumentServiceError):
    code = "STORAGE_OPERATION_FAILED"
    safe_message = "The document could not be stored safely."


@dataclass(frozen=True)
class UploadOutcome:
    document: Document
    version: DocumentVersion
    knowledge_base_version: int
    security_status: FileSecurityStatus
    security_report: dict[str, object]
    security_scanned_at: datetime
    reused_existing: bool = False


@dataclass(frozen=True)
class DownloadOutcome:
    document: Document
    version: DocumentVersion
    absolute_path: Path


def _can_access(actor: User, project: Project) -> bool:
    return actor.role == UserRole.ADMINISTRATOR or project.owner_id == actor.id


def _load_accessible_project(
    db: Session, *, actor: User, project_id: uuid.UUID, for_update: bool = False
) -> Project:
    repo = ProjectRepository(db)
    project = (
        repo.get_by_id_for_update(project_id) if for_update else repo.get_by_id(project_id)
    )
    if project is None or not _can_access(actor, project):
        raise ProjectNotFoundError()
    return project


def _storage(settings: Settings) -> LocalRawStorage:
    return LocalRawStorage(Path(settings.raw_storage_root))


def _connector(
    settings: Settings,
    storage: LocalRawStorage,
    *,
    max_size_bytes: int | None = None,
) -> FileUploadConnector:
    scanner = FileSecurityScanner(
        enabled=settings.file_security_scan_enabled,
        max_inspection_bytes=settings.file_security_max_inspection_bytes,
        clamav_mode=settings.file_security_clamav_mode,
        clamav_host=settings.clamav_host,
        clamav_port=settings.clamav_port,
        clamav_timeout_seconds=settings.clamav_timeout_seconds,
    )
    return FileUploadConnector(
        storage,
        UploadLimits(
            max_size_bytes=max_size_bytes or settings.max_upload_size_bytes,
            max_archive_entries=settings.max_archive_entries,
            max_archive_uncompressed_bytes=settings.max_archive_uncompressed_bytes,
        ),
        scanner,
    )


def _log_rejection(
    db: Session,
    *,
    project_id: uuid.UUID,
    code: str,
    message: str,
    filename: str | None,
) -> None:
    """Persist a safe rejection event in its own completed transaction."""
    try:
        DocumentRepository(db).create_event(
            project_id=project_id,
            event_type=IngestionEventType.VALIDATION_REJECTED,
            status=IngestionEventStatus.REJECTED,
            error_code=code,
            safe_message=message,
            metadata={"filename": (filename or "")[:255]},
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Unable to persist safe ingestion rejection event")


def upload_document(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    filename: str,
    source_file: BinaryIO,
    document_type: DocumentType,
    replace_document_id: uuid.UUID | None,
    origin: DocumentOrigin = DocumentOrigin.PROJECT_UPLOAD,
    max_size_bytes: int | None = None,
    allow_existing: bool = False,
) -> UploadOutcome:
    """Validate, hash, deduplicate, version, and atomically store a raw file."""
    project = _load_accessible_project(db, actor=actor, project_id=project_id)
    if project.status == ProjectStatus.ARCHIVED:
        raise ProjectArchivedError()

    storage = _storage(settings)
    connector = _connector(settings, storage, max_size_bytes=max_size_bytes)
    try:
        staged = connector.ingest(filename=filename, source_file=source_file)
    except UploadValidationError as exc:
        _log_rejection(
            db,
            project_id=project_id,
            code=exc.code,
            message=exc.safe_message,
            filename=filename,
        )
        raise

    repo = DocumentRepository(db)
    moved_relative_path: Path | None = None
    try:
        repo.acquire_project_ingestion_lock(project_id)
        project = _load_accessible_project(
            db, actor=actor, project_id=project_id, for_update=True
        )
        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()

        duplicate = repo.find_active_checksum(project_id, staged.checksum_sha256)
        if duplicate is not None:
            duplicate_document = repo.get_document(project_id, duplicate.document_id)
            if allow_existing and duplicate_document is not None:
                repo.create_event(
                    project_id=project_id,
                    event_type=IngestionEventType.DUPLICATE_DETECTED,
                    status=IngestionEventStatus.SUCCEEDED,
                    document_id=duplicate.document_id,
                    document_version_id=duplicate.id,
                    metadata={
                        "checksum_sha256": staged.checksum_sha256,
                        "reused_existing": True,
                        "origin_requested": origin.value,
                        "security_status": staged.security_status,
                        "security_report": staged.security_report,
                    },
                )
                db.commit()
                connector.cleanup(staged.temporary_path)
                return UploadOutcome(
                    document=duplicate_document,
                    version=duplicate,
                    knowledge_base_version=project.knowledge_base_version,
                    security_status=FileSecurityStatus(staged.security_status),
                    security_report=staged.security_report,
                    security_scanned_at=utcnow(),
                    reused_existing=True,
                )
            repo.create_event(
                project_id=project_id,
                event_type=IngestionEventType.DUPLICATE_DETECTED,
                status=IngestionEventStatus.REJECTED,
                document_id=duplicate.document_id,
                document_version_id=duplicate.id,
                error_code=DuplicateDocumentError.code,
                safe_message=DuplicateDocumentError.safe_message,
                metadata={"checksum_sha256": staged.checksum_sha256},
            )
            db.commit()
            connector.cleanup(staged.temporary_path)
            raise DuplicateDocumentError()

        if replace_document_id is None:
            document = repo.create_document(
                project_id=project_id,
                uploaded_by=actor.id,
                original_filename=staged.display_filename,
                document_type=document_type,
                origin=origin,
            )
            version_number = 1
            event_type = IngestionEventType.UPLOAD
        else:
            document = repo.get_document_for_update(project_id, replace_document_id)
            if document is None:
                raise DocumentNotFoundError()
            if not document.is_active:
                raise DocumentInactiveError()
            version_number = document.current_version + 1
            document.current_version = version_number
            document.original_filename = staged.display_filename
            document.document_type = document_type
            db.flush()
            event_type = IngestionEventType.NEW_VERSION

        relative_path = storage.relative_version_path(
            project_id=project_id,
            document_id=document.id,
            version_number=version_number,
            extension=staged.extension,
        )
        storage.move_into_storage(staged.temporary_path, relative_path)
        moved_relative_path = relative_path

        version = repo.create_version(
            document_id=document.id,
            version_number=version_number,
            stored_filename=f"source{staged.extension}",
            mime_type=staged.mime_type,
            file_extension=staged.extension,
            file_size_bytes=staged.size_bytes,
            storage_path=relative_path.as_posix(),
            checksum_sha256=staged.checksum_sha256,
            security_status=FileSecurityStatus(staged.security_status),
            security_report=staged.security_report,
            security_scanned_at=utcnow(),
        )
        project.knowledge_base_version += 1
        db.flush()
        repo.create_event(
            project_id=project_id,
            document_id=document.id,
            document_version_id=version.id,
            event_type=event_type,
            status=IngestionEventStatus.SUCCEEDED,
            metadata={
                "version_number": version_number,
                "mime_type": staged.mime_type,
                "file_size_bytes": staged.size_bytes,
                "origin": origin.value,
                "security_status": staged.security_status,
                "security_report": staged.security_report,
            },
        )
        db.commit()
        db.refresh(document)
        db.refresh(version)
        db.refresh(project)
        return UploadOutcome(
            document=document,
            version=version,
            knowledge_base_version=project.knowledge_base_version,
            security_status=version.security_status,
            security_report=version.security_report or {},
            security_scanned_at=version.security_scanned_at or utcnow(),
            reused_existing=False,
        )
    except DuplicateDocumentError:
        raise
    except (
        ProjectNotFoundError,
        ProjectArchivedError,
        DocumentNotFoundError,
        DocumentInactiveError,
    ):
        db.rollback()
        connector.cleanup(staged.temporary_path)
        raise
    except StorageOperationError as exc:
        db.rollback()
        connector.cleanup(staged.temporary_path)
        logger.exception("Raw storage operation failed")
        _record_failed_event(db, project_id=project_id, code=StorageFailureError.code)
        raise StorageFailureError() from exc
    except Exception as exc:
        db.rollback()
        connector.cleanup(staged.temporary_path)
        if moved_relative_path is not None:
            storage.remove_relative_if_exists(moved_relative_path)
        logger.exception("Document ingestion transaction failed")
        _record_failed_event(db, project_id=project_id, code=StorageFailureError.code)
        raise StorageFailureError() from exc


def _record_failed_event(db: Session, *, project_id: uuid.UUID, code: str) -> None:
    try:
        DocumentRepository(db).create_event(
            project_id=project_id,
            event_type=IngestionEventType.UPLOAD,
            status=IngestionEventStatus.FAILED,
            error_code=code,
            safe_message="The document could not be ingested.",
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Unable to persist failed ingestion event")


def list_documents(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
    document_type: DocumentType | None,
    processing_status: ProcessingStatus | None,
    is_active: bool,
    search: str | None,
) -> tuple[list[tuple[Document, DocumentVersion]], int]:
    _load_accessible_project(db, actor=actor, project_id=project_id)
    return DocumentRepository(db).list_documents(
        project_id=project_id,
        page=page,
        page_size=page_size,
        document_type=document_type,
        processing_status=processing_status,
        is_active=is_active,
        search=search,
    )


def get_document_detail(
    db: Session, *, actor: User, project_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[Document, DocumentVersion]:
    _load_accessible_project(db, actor=actor, project_id=project_id)
    repo = DocumentRepository(db)
    document = repo.get_document(project_id, document_id)
    if document is None:
        raise DocumentNotFoundError()
    return document, repo.current_version(document)


def update_document_type(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    document_type: DocumentType,
) -> tuple[Document, DocumentVersion]:
    """Update the business classification without mutating the immutable raw file.

    Classification participates in retrieval filters and cached evidence contracts, so a
    real change bumps the project's knowledge-base version. The generic governance
    middleware records the PATCH mutation for auditability.
    """
    try:
        repo = DocumentRepository(db)
        repo.acquire_project_ingestion_lock(project_id)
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

        if document.document_type != document_type:
            previous_type = document.document_type
            document.document_type = document_type
            project.knowledge_base_version += 1
            db.flush()
            logger.info(
                "Document classification updated",
                extra={
                    "project_id": str(project_id),
                    "document_id": str(document_id),
                    "previous_document_type": previous_type.value,
                    "document_type": document_type.value,
                    "knowledge_base_version": project.knowledge_base_version,
                },
            )

        version = repo.current_version(document)
        db.commit()
        db.refresh(document)
        db.refresh(version)
        return document, version
    except Exception:
        db.rollback()
        raise


def get_document_versions(
    db: Session, *, actor: User, project_id: uuid.UUID, document_id: uuid.UUID
) -> list[DocumentVersion]:
    _load_accessible_project(db, actor=actor, project_id=project_id)
    repo = DocumentRepository(db)
    document = repo.get_document(project_id, document_id)
    if document is None:
        raise DocumentNotFoundError()
    return repo.list_versions(document.id)


def prepare_download(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
) -> DownloadOutcome:
    _load_accessible_project(db, actor=actor, project_id=project_id)
    repo = DocumentRepository(db)
    document = repo.get_document(project_id, document_id)
    if document is None:
        raise DocumentNotFoundError()
    version = repo.get_version(document.id, version_number)
    if version is None:
        raise DocumentNotFoundError()
    try:
        absolute_path = _storage(settings).resolve_relative(version.storage_path)
        if not absolute_path.is_file():
            raise StorageFailureError()
        repo.create_event(
            project_id=project_id,
            document_id=document.id,
            document_version_id=version.id,
            event_type=IngestionEventType.DOWNLOAD,
            status=IngestionEventStatus.SUCCEEDED,
            metadata={"version_number": version_number},
        )
        db.commit()
        return DownloadOutcome(document, version, absolute_path)
    except StorageOperationError as exc:
        db.rollback()
        raise StorageFailureError() from exc
    except StorageFailureError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Download event persistence failed")
        raise StorageFailureError() from exc


def soft_delete_document(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    document_id: uuid.UUID,
) -> None:
    try:
        repo = DocumentRepository(db)
        repo.acquire_project_ingestion_lock(project_id)
        project = _load_accessible_project(
            db, actor=actor, project_id=project_id, for_update=True
        )
        document = repo.get_document_for_update(project_id, document_id)
        if document is None:
            raise DocumentNotFoundError()
        if document.is_active:
            document.is_active = False
            project.knowledge_base_version += 1
            db.flush()
            repo.create_event(
                project_id=project_id,
                document_id=document.id,
                event_type=IngestionEventType.SOFT_DELETE,
                status=IngestionEventStatus.SUCCEEDED,
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
