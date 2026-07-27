"""Project-scoped grounded RAG conversation endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.embeddings.base import (
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
)
from app.llm.base import LLMProviderConfigurationError, LLMProviderError
from app.models.chat import ChatCitation, ChatConversation, ChatMessage
from app.models.user import User
from app.reranking.base import RerankerConfigurationError, RerankerError
from app.schemas.chat import (
    ChatCitationPublic,
    ChatConversationCreateRequest,
    ChatConversationDetail,
    ChatConversationPublic,
    ChatMessageCreateRequest,
    ChatMessagePairResponse,
    ChatMessagePublic,
)
from app.schemas.common import ResponseEnvelope
from app.services.chat_service import (
    ChatConversationArchivedError,
    ChatConversationNotFoundError,
    ChatLimitError,
    ChatProjectArchivedError,
    ChatServiceError,
    MessageWithCitations,
    archive_conversation,
    create_conversation,
    get_conversation_detail,
    list_conversations,
    send_message,
)
from app.services.project_service import ProjectNotFoundError
from app.services.retrieval_service import RetrievalServiceError

router = APIRouter()


def _conversation_public(conversation: ChatConversation) -> ChatConversationPublic:
    return ChatConversationPublic.model_validate(conversation)


def _citation_public(citation: ChatCitation) -> ChatCitationPublic:
    return ChatCitationPublic.model_validate(citation)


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
    )


def _raise_chat_error(exc: Exception) -> None:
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
    elif isinstance(exc, ChatLimitError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, LLMProviderConfigurationError):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, LLMProviderError):
        status_code = http_status.HTTP_502_BAD_GATEWAY
        code = exc.code
        message = exc.safe_message
    elif isinstance(
        exc, (EmbeddingProviderConfigurationError, RerankerConfigurationError)
    ):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = getattr(exc, "code", "RETRIEVAL_PROVIDER_NOT_CONFIGURED")
        message = getattr(exc, "safe_message", "A retrieval provider is not configured.")
    elif isinstance(exc, (EmbeddingProviderError, RerankerError)):
        status_code = http_status.HTTP_502_BAD_GATEWAY
        code = getattr(exc, "code", "RETRIEVAL_PROVIDER_FAILED")
        message = getattr(exc, "safe_message", "A retrieval provider failed.")
    elif isinstance(exc, RetrievalServiceError):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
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
    ) from exc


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
        conversation, messages = get_conversation_detail(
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
            top_k=payload.top_k,
            candidate_k=payload.candidate_k,
            document_ids=payload.document_ids,
            document_types=payload.document_types,
            source_kinds=payload.source_kinds,
            rerank=payload.rerank,
        )
    except (
        ProjectNotFoundError,
        ChatServiceError,
        RetrievalServiceError,
        EmbeddingProviderError,
        RerankerError,
        LLMProviderError,
    ) as exc:
        _raise_chat_error(exc)
        raise AssertionError("unreachable")
    return ResponseEnvelope(
        data=ChatMessagePairResponse(
            conversation=_conversation_public(outcome.conversation),
            user_message=_message_public(outcome.user_message),
            assistant_message=_message_public(outcome.assistant_message),
        )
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
