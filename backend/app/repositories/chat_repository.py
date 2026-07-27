"""Persistence operations for project-scoped chat conversations."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.chat import ChatCitation, ChatConversation, ChatConversationStatus, ChatMessage


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_conversation(self, conversation: ChatConversation) -> ChatConversation:
        self.db.add(conversation)
        self.db.flush()
        return conversation

    def get_conversation(
        self, project_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> ChatConversation | None:
        return self.db.execute(
            select(ChatConversation).where(
                ChatConversation.id == conversation_id,
                ChatConversation.project_id == project_id,
            )
        ).scalar_one_or_none()

    def get_conversation_for_update(
        self, project_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> ChatConversation | None:
        statement = select(ChatConversation).where(
            ChatConversation.id == conversation_id,
            ChatConversation.project_id == project_id,
        )
        if self.db.get_bind().dialect.name == "postgresql":
            statement = statement.with_for_update()
        return self.db.execute(statement).scalar_one_or_none()

    def list_conversations(
        self,
        project_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        include_archived: bool,
    ) -> tuple[list[ChatConversation], int]:
        filters = [ChatConversation.project_id == project_id]
        if not include_archived:
            filters.append(ChatConversation.status == ChatConversationStatus.ACTIVE)
        total = self.db.execute(
            select(func.count()).select_from(ChatConversation).where(*filters)
        ).scalar_one()
        items = list(
            self.db.execute(
                select(ChatConversation)
                .where(*filters)
                .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def count_messages(self, conversation_id: uuid.UUID) -> int:
        return int(
            self.db.execute(
                select(func.count()).select_from(ChatMessage).where(
                    ChatMessage.conversation_id == conversation_id
                )
            ).scalar_one()
        )

    def list_messages(
        self,
        project_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        limit: int | None = None,
    ) -> list[ChatMessage]:
        statement = (
            select(ChatMessage)
            .where(
                ChatMessage.project_id == project_id,
                ChatMessage.conversation_id == conversation_id,
            )
            .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        )
        if limit is not None:
            subquery = (
                select(ChatMessage.id)
                .where(
                    ChatMessage.project_id == project_id,
                    ChatMessage.conversation_id == conversation_id,
                )
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(limit)
                .subquery()
            )
            statement = (
                select(ChatMessage)
                .where(ChatMessage.id.in_(select(subquery.c.id)))
                .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
            )
        return list(self.db.execute(statement).scalars())

    def citations_for_messages(
        self, message_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[ChatCitation]]:
        if not message_ids:
            return {}
        rows = list(
            self.db.execute(
                select(ChatCitation)
                .where(ChatCitation.message_id.in_(message_ids))
                .order_by(ChatCitation.source_rank.asc(), ChatCitation.id.asc())
            ).scalars()
        )
        grouped: dict[uuid.UUID, list[ChatCitation]] = {}
        for citation in rows:
            grouped.setdefault(citation.message_id, []).append(citation)
        return grouped

    def add_message(self, message: ChatMessage) -> ChatMessage:
        self.db.add(message)
        self.db.flush()
        return message

    def add_citations(self, citations: list[ChatCitation]) -> None:
        self.db.add_all(citations)
        self.db.flush()

    def flush_conversation(self, conversation: ChatConversation) -> None:
        self.db.add(conversation)
        self.db.flush()
