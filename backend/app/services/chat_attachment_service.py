"""Secure upload, processing, indexing, and lifecycle for chat attachments."""

from __future__ import annotations

import uuid
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.embeddings.base import (
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
)
from app.models.chat import (
    ChatAttachment,
    ChatAttachmentStatus,
    ChatConversation,
    ChatConversationStatus,
)
from app.models.document import Document, DocumentOrigin, DocumentType, ProcessingStatus
from app.models.project import Project, ProjectStatus
from app.models.user import User
from app.repositories.chat_repository import ChatRepository
from app.services.chat_service import (
    ChatConversationArchivedError,
    ChatConversationNotFoundError,
    ChatProjectArchivedError,
)
from app.services.document_service import (
    DocumentServiceError,
    soft_delete_document,
    upload_document,
)
from app.services.embedding_service import EmbeddingServiceError, run_indexing
from app.services.processing_service import ProcessingError, process_document_version
from app.services.project_service import get_project


class ChatAttachmentServiceError(Exception):
    code = "CHAT_ATTACHMENT_FAILED"
    safe_message = "The conversation file could not be accepted."


class ChatAttachmentNotFoundError(ChatAttachmentServiceError):
    code = "CHAT_ATTACHMENT_NOT_FOUND"
    safe_message = "Conversation file not found."


class ChatAttachmentLimitError(ChatAttachmentServiceError):
    code = "CHAT_ATTACHMENT_LIMIT_EXCEEDED"
    safe_message = "The conversation has reached its file limit."


class ChatAttachmentProcessingError(ChatAttachmentServiceError):
    code = "CHAT_ATTACHMENT_PROCESSING_FAILED"
    safe_message = "The file could not be read safely and was not attached."


class ChatAttachmentInUseError(ChatAttachmentServiceError):
    code = "CHAT_ATTACHMENT_IN_USE"
    safe_message = "A file already used by a message cannot be removed from the audit history."


def _active_conversation(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> tuple[Project, ChatConversation]:
    project = get_project(db, actor=actor, project_id=project_id)
    if project.status == ProjectStatus.ARCHIVED:
        raise ChatProjectArchivedError()
    conversation = ChatRepository(db).get_conversation(project_id, conversation_id)
    if conversation is None:
        raise ChatConversationNotFoundError()
    if conversation.status == ChatConversationStatus.ARCHIVED:
        raise ChatConversationArchivedError()
    return project, conversation


def list_chat_attachments(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> list[ChatAttachment]:
    _active_conversation(
        db,
        actor=actor,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    return ChatRepository(db).list_attachments(project_id, conversation_id)


def upload_chat_attachment(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    filename: str,
    source_file: BinaryIO,
) -> ChatAttachment:
    _, conversation = _active_conversation(
        db,
        actor=actor,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    repo = ChatRepository(db)
    if (
        repo.count_active_attachments(conversation_id)
        >= settings.chat_attachment_max_files_per_conversation
    ):
        raise ChatAttachmentLimitError()

    outcome = upload_document(
        db,
        settings=settings,
        actor=actor,
        project_id=project_id,
        filename=filename,
        source_file=source_file,
        document_type=DocumentType.OTHER,
        replace_document_id=None,
        origin=DocumentOrigin.CHAT_ATTACHMENT,
        max_size_bytes=settings.chat_attachment_max_size_bytes,
        allow_existing=True,
    )

    existing = repo.get_attachment_for_version(
        conversation.id, outcome.version.id, include_removed=True
    )
    if existing is not None:
        if existing.status == ChatAttachmentStatus.REMOVED:
            existing.status = ChatAttachmentStatus.READY
            existing.removed_at = None
            existing.safe_error_message = None
        existing.security_status = outcome.security_status
        existing.security_report = outcome.security_report
        existing.reused_existing = outcome.reused_existing
        conversation.updated_at = utcnow()
        repo.flush_conversation(conversation)
        db.commit()
        db.refresh(existing)
        return existing

    try:
        if outcome.version.processing_status != ProcessingStatus.PROCESSED:
            processing = process_document_version(
                db,
                settings=settings,
                actor=actor,
                project_id=project_id,
                document_id=outcome.document.id,
                version_number=outcome.version.version_number,
            )
            version = processing.version
        else:
            version = outcome.version

        report = dict(outcome.security_report)
        report["readability"] = {
            "status": "passed",
            "extractor": version.extractor_version,
            "characters": len(version.extracted_text or ""),
            "chunks": version.chunk_count,
        }

        try:
            embedding_run = run_indexing(
                db,
                settings=settings,
                actor=actor,
                project_id=project_id,
                force=False,
                document_id=outcome.document.id,
                version_number=version.version_number,
            )
            report["embedding_index"] = {
                "status": embedding_run.status.value,
                "provider": embedding_run.provider,
                "model": embedding_run.model,
                "embedded_chunks": embedding_run.embedded_chunks,
            }
        except (
            EmbeddingServiceError,
            EmbeddingProviderConfigurationError,
            EmbeddingProviderError,
        ) as exc:
            report.setdefault("warnings", []).append(
                "L’index vectoriel n’a pas pu être actualisé ; "
                "la recherche lexicale reste disponible."
            )
            report["embedding_index"] = {
                "status": "warning",
                "code": getattr(exc, "code", "EMBEDDING_FAILED"),
            }

        version.security_status = outcome.security_status
        version.security_report = report
        version.security_scanned_at = outcome.security_scanned_at
        attachment = ChatAttachment(
            conversation_id=conversation.id,
            project_id=project_id,
            document_id=outcome.document.id,
            document_version_id=version.id,
            uploaded_by=actor.id,
            status=ChatAttachmentStatus.READY,
            filename=outcome.document.original_filename,
            mime_type=version.mime_type,
            file_size_bytes=version.file_size_bytes,
            checksum_sha256=version.checksum_sha256,
            security_status=outcome.security_status,
            security_report=report,
            reused_existing=outcome.reused_existing,
        )
        repo.create_attachment(attachment)
        conversation.updated_at = utcnow()
        repo.flush_conversation(conversation)
        db.commit()
        db.refresh(attachment)
        return attachment
    except (ProcessingError, DocumentServiceError) as exc:
        db.rollback()
        if not outcome.reused_existing:
            try:
                soft_delete_document(
                    db,
                    actor=actor,
                    project_id=project_id,
                    document_id=outcome.document.id,
                )
            except Exception:
                db.rollback()
        raise ChatAttachmentProcessingError() from exc
    except Exception:
        db.rollback()
        if not outcome.reused_existing:
            try:
                soft_delete_document(
                    db,
                    actor=actor,
                    project_id=project_id,
                    document_id=outcome.document.id,
                )
            except Exception:
                db.rollback()
        raise


def remove_chat_attachment(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> None:
    _active_conversation(
        db,
        actor=actor,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    repo = ChatRepository(db)
    attachment = repo.get_attachment(project_id, conversation_id, attachment_id)
    if attachment is None:
        raise ChatAttachmentNotFoundError()
    if repo.count_attachment_message_links(attachment.id) > 0:
        raise ChatAttachmentInUseError()

    attachment.status = ChatAttachmentStatus.REMOVED
    attachment.removed_at = utcnow()
    db.commit()

    document = db.get(Document, attachment.document_id)
    if (
        repo.count_active_document_attachments(attachment.document_id) == 0
        and document is not None
        and document.origin == DocumentOrigin.CHAT_ATTACHMENT
    ):
        try:
            soft_delete_document(
                db,
                actor=actor,
                project_id=project_id,
                document_id=attachment.document_id,
            )
        except Exception:
            db.rollback()
