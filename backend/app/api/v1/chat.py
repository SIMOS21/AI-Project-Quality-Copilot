"""Project-scoped grounded RAG conversation endpoints."""

from __future__ import annotations

import io
import json
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi import status as http_status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.embeddings.base import (
    EmbeddingProviderAuthenticationError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingProviderRateLimitError,
    EmbeddingProviderUnavailableError,
)
from app.ingestion.validation import UploadValidationError
from app.llm.base import (
    LLMProviderAuthenticationError,
    LLMProviderConfigurationError,
    LLMProviderError,
    LLMProviderRateLimitError,
    LLMProviderUnavailableError,
)
from app.llm.quota import ChatQuotaExceededError
from app.models.chat import ChatAttachment, ChatCitation, ChatConversation, ChatMessage
from app.models.user import User
from app.reranking.base import (
    RerankerAuthenticationError,
    RerankerConfigurationError,
    RerankerError,
    RerankerRateLimitError,
    RerankerUnavailableError,
)
from app.schemas.chat import (
    ChatAttachmentPublic,
    ChatCitationPublic,
    ChatConversationCreateRequest,
    ChatConversationDetail,
    ChatConversationPublic,
    ChatMessageCreateRequest,
    ChatMessagePairResponse,
    ChatMessagePublic,
)
from app.schemas.common import ResponseEnvelope
from app.schemas.llm_telemetry import LLMChatTelemetryPublic
from app.services.chat_attachment_service import (
    ChatAttachmentInUseError,
    ChatAttachmentLimitError,
    ChatAttachmentNotFoundError,
    ChatAttachmentProcessingError,
    ChatAttachmentServiceError,
    list_chat_attachments,
    remove_chat_attachment,
    upload_chat_attachment,
)
from app.services.chat_service import (
    ChatConversationArchivedError,
    ChatConversationNotFoundError,
    ChatAttachmentSelectionError,
    ChatLimitError,
    ChatProjectArchivedError,
    ChatServiceError,
    MessagePairOutcome,
    MessageWithCitations,
    archive_conversation,
    create_conversation,
    get_conversation_detail,
    list_conversations,
    send_message,
)
from app.services.chat_export_service import export_chat_message
from app.services.llm_telemetry_service import get_chat_telemetry
from app.services.project_service import ProjectNotFoundError
from app.services.retrieval_service import RetrievalServiceError

router = APIRouter()


def _conversation_public(conversation: ChatConversation) -> ChatConversationPublic:
    return ChatConversationPublic.model_validate(conversation)


def _citation_public(citation: ChatCitation) -> ChatCitationPublic:
    return ChatCitationPublic.model_validate(citation)


def _attachment_public(attachment: ChatAttachment) -> ChatAttachmentPublic:
    return ChatAttachmentPublic.model_validate(attachment)


def _message_public(item: MessageWithCitations) -> ChatMessagePublic:
    message: ChatMessage = item.message
    return ChatMessagePublic(
        id=message.id,
        conversation_id=message.conversation_id,
        project_id=message.project_id,
        created_by=message.created_by,
        role=message.role,
        content=message.content,
        grounded=message.grounded,
        provider=message.provider,
        model=message.model,
        retrieval_metadata=message.retrieval_metadata,
        usage_metadata=message.usage_metadata,
        created_at=message.created_at,
        citations=[_citation_public(citation) for citation in item.citations],
        attachments=[_attachment_public(attachment) for attachment in item.attachments],
    )


def _pair_public(outcome: MessagePairOutcome) -> ChatMessagePairResponse:
    return ChatMessagePairResponse(
        conversation=_conversation_public(outcome.conversation),
        user_message=_message_public(outcome.user_message),
        assistant_message=_message_public(outcome.assistant_message),
    )


def _raise_chat_error(exc: Exception) -> None:
    headers: dict[str, str] | None = None
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, ChatConversationNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (ChatConversationArchivedError, ChatProjectArchivedError)):
        status_code = http_status.HTTP_409_CONFLICT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, ChatQuotaExceededError):
        status_code = http_status.HTTP_429_TOO_MANY_REQUESTS
        code = exc.code
        message = exc.safe_message
        headers = {"Retry-After": str(exc.retry_after_seconds)}
    elif isinstance(exc, (ChatAttachmentSelectionError, ChatLimitError)):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc,
        (
            LLMProviderConfigurationError,
            LLMProviderAuthenticationError,
            EmbeddingProviderConfigurationError,
            EmbeddingProviderAuthenticationError,
            RerankerConfigurationError,
            RerankerAuthenticationError,
        ),
    ):
        # Authentication/configuration failures are deployment problems, not
        # user input errors. Surface a safe, actionable code without exposing
        # provider response bodies or credentials.
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = getattr(exc, "code", "PROVIDER_CONFIGURATION_FAILED")
        message = getattr(exc, "safe_message", "An AI provider is not configured correctly.")
    elif isinstance(
        exc,
        (LLMProviderRateLimitError, EmbeddingProviderRateLimitError, RerankerRateLimitError),
    ):
        status_code = http_status.HTTP_429_TOO_MANY_REQUESTS
        code = exc.code
        message = exc.safe_message
        retry_after = getattr(exc, "retry_after_seconds", None)
        headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    elif isinstance(
        exc,
        (LLMProviderUnavailableError, EmbeddingProviderUnavailableError, RerankerUnavailableError),
    ):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
        retry_after = getattr(exc, "retry_after_seconds", None)
        headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    elif isinstance(exc, (LLMProviderError, EmbeddingProviderError, RerankerError)):
        status_code = http_status.HTTP_502_BAD_GATEWAY
        code = getattr(exc, "code", "AI_PROVIDER_FAILED")
        message = getattr(exc, "safe_message", "An AI provider failed.")
    elif isinstance(exc, RetrievalServiceError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, UploadValidationError):
        status_code = {
            "FILE_TOO_LARGE": http_status.HTTP_413_CONTENT_TOO_LARGE,
            "UNSUPPORTED_FILE_TYPE": http_status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "SECURITY_SCANNER_UNAVAILABLE": http_status.HTTP_503_SERVICE_UNAVAILABLE,
        }.get(exc.code, http_status.HTTP_422_UNPROCESSABLE_CONTENT)
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, ChatAttachmentNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, ChatAttachmentInUseError):
        status_code = http_status.HTTP_409_CONFLICT
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc, (ChatAttachmentLimitError, ChatAttachmentProcessingError)
    ):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, ChatAttachmentServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, ChatServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    else:  # pragma: no cover
        raise exc
    raise HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        headers=headers,
    ) from exc


def _stream_error(exc: Exception) -> dict[str, object]:
    return {
        "code": getattr(exc, "code", "CHAT_STREAM_FAILED"),
        "message": getattr(
            exc,
            "safe_message",
            "The streamed chat request could not be completed.",
        ),
        "retry_after_seconds": getattr(exc, "retry_after_seconds", None),
    }


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.post(
    "/projects/{project_id}/chat/conversations",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def create(
    project_id: uuid.UUID,
    payload: ChatConversationCreateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ChatConversationPublic]:
    try:
        conversation = create_conversation(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            title=payload.title,
        )
    except (ProjectNotFoundError, LLMProviderError, ChatServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=_conversation_public(conversation))


@router.get(
    "/projects/{project_id}/chat/conversations",
    response_model_exclude_none=True,
)
def list_all(
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[ChatConversationPublic]]:
    try:
        items, total = list_conversations(
            db,
            actor=actor,
            project_id=project_id,
            page=page,
            page_size=page_size,
            include_archived=include_archived,
        )
    except ProjectNotFoundError as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    pages = (total + page_size - 1) // page_size if total else 0
    return ResponseEnvelope(
        data=[_conversation_public(item) for item in items],
        meta={"page": page, "page_size": page_size, "total": total, "pages": pages},
    )


@router.get(
    "/projects/{project_id}/chat/telemetry",
    response_model_exclude_none=True,
)
def telemetry(
    project_id: uuid.UUID,
    days: int = Query(default=7, ge=1, le=90),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[LLMChatTelemetryPublic]:
    try:
        summary = get_chat_telemetry(
            db,
            actor=actor,
            project_id=project_id,
            days=days,
        )
    except ProjectNotFoundError as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=summary)


@router.get(
    "/projects/{project_id}/chat/conversations/{conversation_id}/attachments",
    response_model_exclude_none=True,
)
def list_attachments(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[list[ChatAttachmentPublic]]:
    try:
        items = list_chat_attachments(
            db,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    except (ProjectNotFoundError, ChatServiceError, ChatAttachmentServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=[_attachment_public(item) for item in items])


@router.post(
    "/projects/{project_id}/chat/conversations/{conversation_id}/attachments",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def upload_attachment(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ChatAttachmentPublic]:
    try:
        attachment = upload_chat_attachment(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
            filename=file.filename or "",
            source_file=file.file,
        )
    except (
        ProjectNotFoundError,
        ChatServiceError,
        ChatAttachmentServiceError,
        UploadValidationError,
    ) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    finally:
        file.file.close()
    return ResponseEnvelope(data=_attachment_public(attachment))


@router.delete(
    "/projects/{project_id}/chat/conversations/{conversation_id}/attachments/{attachment_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
def delete_attachment(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Response:
    try:
        remove_chat_attachment(
            db,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
            attachment_id=attachment_id,
        )
    except (ProjectNotFoundError, ChatServiceError, ChatAttachmentServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/chat/conversations/{conversation_id}",
    response_model_exclude_none=True,
)
def get_one(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> ResponseEnvelope[ChatConversationDetail]:
    try:
        conversation, messages, attachments = get_conversation_detail(
            db,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    except (ProjectNotFoundError, ChatServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    public = _conversation_public(conversation)
    return ResponseEnvelope(
        data=ChatConversationDetail(
            **public.model_dump(),
            messages=[_message_public(message) for message in messages],
            attachments=[_attachment_public(item) for item in attachments],
        )
    )


@router.post(
    "/projects/{project_id}/chat/conversations/{conversation_id}/messages",
    status_code=http_status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def ask(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: ChatMessageCreateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[ChatMessagePairResponse]:
    try:
        outcome = send_message(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
            question=payload.question,
            mode=payload.mode,
            answer_mode=payload.answer_mode,
            response_depth=payload.response_depth,
            top_k=payload.top_k,
            candidate_k=payload.candidate_k,
            document_ids=payload.document_ids,
            attachment_ids=payload.attachment_ids,
            document_types=payload.document_types,
            source_kinds=payload.source_kinds,
            rerank=payload.rerank,
        )
    except (
        ProjectNotFoundError,
        ChatServiceError,
        ChatQuotaExceededError,
        RetrievalServiceError,
        EmbeddingProviderError,
        RerankerError,
        LLMProviderError,
    ) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(data=_pair_public(outcome))


@router.post(
    "/projects/{project_id}/chat/conversations/{conversation_id}/messages/stream",
    response_class=StreamingResponse,
)
def ask_stream(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: ChatMessageCreateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Stream a verified answer over SSE.

    The provider response is fully grounded and citation-validated before answer
    chunks are emitted. This intentionally favors trustworthy RAG output over
    exposing unverified provider tokens that could later need retraction.
    """

    def events() -> Iterator[str]:
        yield _sse("status", {"stage": "retrieval", "message": "Recherche des sources"})
        yield _sse(
            "status",
            {"stage": "generation", "message": "Génération et validation des citations"},
        )
        try:
            outcome = send_message(
                db,
                settings=settings,
                actor=actor,
                project_id=project_id,
                conversation_id=conversation_id,
                question=payload.question,
                mode=payload.mode,
                answer_mode=payload.answer_mode,
                response_depth=payload.response_depth,
                top_k=payload.top_k,
                candidate_k=payload.candidate_k,
                document_ids=payload.document_ids,
                attachment_ids=payload.attachment_ids,
                document_types=payload.document_types,
                source_kinds=payload.source_kinds,
                rerank=payload.rerank,
            )
            public = _pair_public(outcome)
            answer = public.assistant_message.content
            chunk_size = settings.chat_stream_chunk_chars
            for index in range(0, len(answer), chunk_size):
                yield _sse("delta", {"text": answer[index : index + chunk_size]})
            yield _sse("complete", public.model_dump(mode="json"))
        except (
            ProjectNotFoundError,
            ChatServiceError,
            ChatQuotaExceededError,
            RetrievalServiceError,
            EmbeddingProviderError,
            RerankerError,
            LLMProviderError,
        ) as exc:
            yield _sse("error", _stream_error(exc))

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/projects/{project_id}/chat/messages/{message_id}/export",
)
def export_message(
    project_id: uuid.UUID,
    message_id: uuid.UUID,
    format: str = Query(pattern="^(docx|pdf)$"),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> StreamingResponse:
    try:
        exported = export_chat_message(
            db,
            actor=actor,
            project_id=project_id,
            message_id=message_id,
            export_format=format,
        )
    except (ProjectNotFoundError, ChatServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return StreamingResponse(
        io.BytesIO(exported.content),
        media_type=exported.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{exported.filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/projects/{project_id}/chat/conversations/{conversation_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
def archive(
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Response:
    try:
        archive_conversation(
            db,
            actor=actor,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    except (ProjectNotFoundError, ChatServiceError) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)
