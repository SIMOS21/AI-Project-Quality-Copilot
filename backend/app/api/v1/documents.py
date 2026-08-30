"""Project document ingestion and raw-file routes."""

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi import status as http_status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.ingestion.validation import UploadValidationError
from app.models.document import Document, DocumentType, DocumentVersion, ProcessingStatus
from app.models.user import User
from app.processing.errors import (
    ProcessingError,
    ProcessingInProgressError,
    ProcessingNotCompletedError,
    ProcessingRunSupersededError,
    SourceFileUnavailableError,
)
from app.schemas.common import ResponseEnvelope
from app.schemas.document import (
    DocumentChunkPublic,
    DocumentPublic,
    DocumentUpdateRequest,
    DocumentVersionPublic,
    ProcessedContentPublic,
    ProcessingResult,
    UploadResult,
)
from app.services.document_service import (
    DocumentInactiveError,
    DocumentNotFoundError,
    DocumentServiceError,
    DuplicateDocumentError,
    ProjectArchivedError,
    ProjectNotFoundError,
    StorageFailureError,
    get_document_detail,
    get_document_versions,
    list_documents,
    prepare_download,
    soft_delete_document,
    update_document_type,
    upload_document,
)
from app.services.processing_service import (
    get_processed_content,
    list_processed_chunks,
    process_document_version,
)

router = APIRouter()


def _raise_service_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
    elif isinstance(exc, DocumentNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
    elif isinstance(exc, DuplicateDocumentError):
        status_code = http_status.HTTP_409_CONFLICT
    elif isinstance(exc, (ProjectArchivedError, DocumentInactiveError)):
        status_code = http_status.HTTP_409_CONFLICT
    elif isinstance(exc, StorageFailureError):
        status_code = http_status.HTTP_500_INTERNAL_SERVER_ERROR
    elif isinstance(exc, UploadValidationError):
        status_code = {
            "FILE_TOO_LARGE": 413,
            "UNSUPPORTED_FILE_TYPE": http_status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "SECURITY_SCANNER_UNAVAILABLE": http_status.HTTP_503_SERVICE_UNAVAILABLE,
        }.get(exc.code, 422)
        raise HTTPException(
            status_code=status_code,
            detail={"code": exc.code, "message": exc.safe_message},
        ) from exc
    elif isinstance(exc, (ProcessingInProgressError, ProcessingRunSupersededError)):
        status_code = http_status.HTTP_409_CONFLICT
    elif isinstance(exc, ProcessingNotCompletedError):
        status_code = http_status.HTTP_409_CONFLICT
    elif isinstance(exc, SourceFileUnavailableError):
        status_code = http_status.HTTP_500_INTERNAL_SERVER_ERROR
    elif isinstance(exc, ProcessingError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
    elif isinstance(exc, DocumentServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
    else:  # pragma: no cover - callers only pass known errors
        raise exc

    typed = exc
    raise HTTPException(
        status_code=status_code,
        detail={"code": typed.code, "message": typed.safe_message},  # type: ignore[attr-defined]
    ) from exc


def _public(document: Document, version: DocumentVersion) -> DocumentPublic:
    return DocumentPublic(
        id=document.id,
        project_id=document.project_id,
        uploaded_by=document.uploaded_by,
        original_filename=document.original_filename,
        document_type=document.document_type,
        origin=document.origin,
        current_version=document.current_version,
        is_active=document.is_active,
        created_at=document.created_at,
        updated_at=document.updated_at,
        version=DocumentVersionPublic.model_validate(version),
    )


@router.post(
    "/projects/{project_id}/documents",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def upload(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    document_type: DocumentType = Form(default=DocumentType.OTHER),
    replace_document_id: uuid.UUID | None = Form(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[UploadResult]:
    """Validate and store a new raw document or immutable replacement version."""
    try:
        outcome = upload_document(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            filename=file.filename or "",
            source_file=file.file,
            document_type=document_type,
            replace_document_id=replace_document_id,
        )
    except (UploadValidationError, DocumentServiceError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    finally:
        file.file.close()

    return ResponseEnvelope(
        data=UploadResult(
            document_id=outcome.document.id,
            document_version_id=outcome.version.id,
            project_id=outcome.document.project_id,
            original_filename=outcome.document.original_filename,
            document_type=outcome.document.document_type,
            version_number=outcome.version.version_number,
            mime_type=outcome.version.mime_type,
            file_size_bytes=outcome.version.file_size_bytes,
            checksum_sha256=outcome.version.checksum_sha256,
            security_status=outcome.version.security_status,
            security_report=outcome.version.security_report or {},
            security_scanned_at=outcome.version.security_scanned_at,
            processing_status=outcome.version.processing_status,
            reused_existing=outcome.reused_existing,
            knowledge_base_version=outcome.knowledge_base_version,
            created_at=outcome.version.created_at,
        )
    )


@router.get("/projects/{project_id}/documents", response_model_exclude_none=True)
def list_all(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    document_type: DocumentType | None = Query(default=None),
    processing_status: ProcessingStatus | None = Query(default=None),
    is_active: bool = Query(default=True),
    search: str | None = Query(default=None, max_length=255),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DocumentPublic]]:
    try:
        rows, total = list_documents(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
            document_type=document_type,
            processing_status=processing_status,
            is_active=is_active,
            search=search,
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[_public(document, version) for document, version in rows],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.patch(
    "/projects/{project_id}/documents/{document_id}",
    response_model_exclude_none=True,
)
def update_metadata(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    payload: DocumentUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DocumentPublic]:
    """Update editable evidence metadata while preserving immutable file versions."""
    try:
        document, version = update_document_type(
            db,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            document_type=payload.document_type,
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")

    return ResponseEnvelope(data=_public(document, version))


@router.get(
    "/projects/{project_id}/documents/{document_id}", response_model_exclude_none=True
)
def get_one(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[DocumentPublic]:
    try:
        document, version = get_document_detail(
            db, actor=actor, project_id=project_id, document_id=document_id
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=_public(document, version))


@router.get(
    "/projects/{project_id}/documents/{document_id}/versions",
    response_model_exclude_none=True,
)
def versions(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DocumentVersionPublic]]:
    try:
        items = get_document_versions(
            db, actor=actor, project_id=project_id, document_id=document_id
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=[DocumentVersionPublic.model_validate(item) for item in items])


@router.post(
    "/projects/{project_id}/documents/{document_id}/versions/{version_number}/process",
    response_model_exclude_none=True,
)
def process_version(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ProcessingResult]:
    """Extract and persist curated/silver content for one immutable raw version."""
    try:
        outcome = process_document_version(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            version_number=version_number,
        )
    except (DocumentServiceError, ProcessingError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    version = outcome.version
    metadata = version.extraction_metadata or {}
    return ResponseEnvelope(
        data=ProcessingResult(
            document_id=outcome.document.id,
            document_version_id=version.id,
            version_number=version.version_number,
            processing_status=version.processing_status,
            extractor_version=version.extractor_version or "",
            content_sha256=version.content_sha256 or "",
            character_count=int(metadata.get("character_count", 0)),
            chunk_count=version.chunk_count,
            extraction_metadata=metadata,
            knowledge_base_version=outcome.knowledge_base_version,
            extraction_started_at=version.extraction_started_at,
            extraction_completed_at=version.extraction_completed_at,
        )
    )


@router.post(
    "/projects/{project_id}/documents/{document_id}/reprocess",
    response_model_exclude_none=True,
)
def reprocess_current_version(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ProcessingResult]:
    """Reprocess the current immutable raw version."""
    try:
        document, _version = get_document_detail(
            db, actor=actor, project_id=project_id, document_id=document_id
        )
        outcome = process_document_version(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            version_number=document.current_version,
        )
    except (DocumentServiceError, ProcessingError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    version = outcome.version
    metadata = version.extraction_metadata or {}
    return ResponseEnvelope(
        data=ProcessingResult(
            document_id=outcome.document.id,
            document_version_id=version.id,
            version_number=version.version_number,
            processing_status=version.processing_status,
            extractor_version=version.extractor_version or "",
            content_sha256=version.content_sha256 or "",
            character_count=int(metadata.get("character_count", 0)),
            chunk_count=version.chunk_count,
            extraction_metadata=metadata,
            knowledge_base_version=outcome.knowledge_base_version,
            extraction_started_at=version.extraction_started_at,
            extraction_completed_at=version.extraction_completed_at,
        )
    )


@router.get(
    "/projects/{project_id}/documents/{document_id}/versions/{version_number}/content",
    response_model_exclude_none=True,
)
def processed_content(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[ProcessedContentPublic]:
    try:
        outcome = get_processed_content(
            db,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            version_number=version_number,
        )
    except (DocumentServiceError, ProcessingError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    version = outcome.version
    return ResponseEnvelope(
        data=ProcessedContentPublic(
            document_id=outcome.document.id,
            document_version_id=version.id,
            version_number=version.version_number,
            original_filename=outcome.document.original_filename,
            document_type=outcome.document.document_type,
            processing_status=version.processing_status,
            extracted_text=version.extracted_text or "",
            extractor_version=version.extractor_version or "",
            content_sha256=version.content_sha256 or "",
            chunk_count=version.chunk_count,
            extraction_metadata=version.extraction_metadata or {},
            extraction_completed_at=version.extraction_completed_at,
        )
    )


@router.get(
    "/projects/{project_id}/documents/{document_id}/versions/{version_number}/chunks",
    response_model_exclude_none=True,
)
def chunks(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[DocumentChunkPublic]]:
    try:
        items, total = list_processed_chunks(
            db,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            version_number=version_number,
            page=page,
            page_size=page_size,
        )
    except (DocumentServiceError, ProcessingError) as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[DocumentChunkPublic.model_validate(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get(
    "/projects/{project_id}/documents/{document_id}/versions/{version_number}/download",
    response_model=None,
)
def download(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    try:
        outcome = prepare_download(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            document_id=document_id,
            version_number=version_number,
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
        raise AssertionError("unreachable")
    return FileResponse(
        outcome.absolute_path,
        media_type=outcome.version.mime_type,
        filename=outcome.document.original_filename,
    )


@router.delete(
    "/projects/{project_id}/documents/{document_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
def delete(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Response:
    try:
        soft_delete_document(
            db, actor=actor, project_id=project_id, document_id=document_id
        )
    except DocumentServiceError as exc:
        _raise_service_error(exc)
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)
