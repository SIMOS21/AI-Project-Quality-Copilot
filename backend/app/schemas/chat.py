"""Schemas for grounded project chat and secure conversation attachments."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.chat import (
    ChatAttachmentStatus,
    ChatConversationStatus,
    ChatMessageRole,
)
from app.models.document import ChunkSourceKind, DocumentType, FileSecurityStatus
from app.schemas.retrieval import RetrievalMode


class ChatAnswerMode(enum.StrEnum):
    DIRECT = "direct"
    ANALYSIS = "analysis"
    COMPARISON = "comparison"
    DECISION = "decision"


class ChatResponseDepth(enum.StrEnum):
    FAST = "fast"
    STANDARD = "standard"
    DEEP = "deep"


class ChatConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)


class ChatMessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(default="", max_length=20_000)
    mode: RetrievalMode = RetrievalMode.HYBRID
    answer_mode: ChatAnswerMode = ChatAnswerMode.ANALYSIS
    response_depth: ChatResponseDepth = ChatResponseDepth.STANDARD
    top_k: int | None = Field(default=None, ge=1, le=100)
    candidate_k: int | None = Field(default=None, ge=1, le=500)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    document_types: list[DocumentType] = Field(default_factory=list, max_length=20)
    source_kinds: list[ChunkSourceKind] = Field(default_factory=list, max_length=10)
    rerank: bool = False

    @model_validator(mode="after")
    def normalize(self) -> Self:
        self.question = self.question.strip()
        self.attachment_ids = list(dict.fromkeys(self.attachment_ids))
        if len(self.question) < 2 and not self.attachment_ids:
            raise ValueError("a question or at least one attachment is required")
        if self.candidate_k is not None and self.top_k is not None:
            if self.candidate_k < self.top_k:
                raise ValueError("candidate_k must be greater than or equal to top_k")
        return self


class ChatCitationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_rank: int
    chunk_id: uuid.UUID | None
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    filename: str
    version_number: int
    chunk_index: int
    source_kind: str
    page_number: int | None = None
    sheet_name: str | None = None
    section_title: str | None = None
    quote: str
    score: float


class ChatAttachmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    uploaded_by: uuid.UUID
    status: ChatAttachmentStatus
    filename: str
    mime_type: str
    file_size_bytes: int
    checksum_sha256: str
    security_status: FileSecurityStatus
    security_report: dict
    reused_existing: bool
    safe_error_message: str | None = None
    created_at: datetime
    removed_at: datetime | None = None


class ChatMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    project_id: uuid.UUID
    created_by: uuid.UUID | None
    role: ChatMessageRole
    content: str
    grounded: bool | None = None
    provider: str | None = None
    model: str | None = None
    retrieval_metadata: dict | None = None
    usage_metadata: dict | None = None
    created_at: datetime
    citations: list[ChatCitationPublic] = Field(default_factory=list)
    attachments: list[ChatAttachmentPublic] = Field(default_factory=list)


class ChatConversationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    created_by: uuid.UUID
    title: str
    status: ChatConversationStatus
    provider: str
    model: str
    knowledge_base_version: int
    created_at: datetime
    updated_at: datetime


class ChatConversationDetail(ChatConversationPublic):
    messages: list[ChatMessagePublic] = Field(default_factory=list)
    attachments: list[ChatAttachmentPublic] = Field(default_factory=list)


class ChatMessagePairResponse(BaseModel):
    conversation: ChatConversationPublic
    user_message: ChatMessagePublic
    assistant_message: ChatMessagePublic
