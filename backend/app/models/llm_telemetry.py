"""Durable telemetry for LLM generations, cache hits and grounding repairs."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class LLMCallEvent(Base):
    __tablename__ = "llm_call_events"
    __table_args__ = (
        Index("ix_llm_call_events_project_id", "project_id"),
        Index("ix_llm_call_events_conversation_id", "conversation_id"),
        Index("ix_llm_call_events_actor_id", "actor_id"),
        Index("ix_llm_call_events_created_at", "created_at"),
        Index("ix_llm_call_events_provider_model", "provider", "model"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_llm_call_events_project_id_projects"),
        nullable=False,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_conversations.id",
            name="fk_llm_call_events_conversation_id_conversations",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "chat_messages.id",
            name="fk_llm_call_events_message_id_messages",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_llm_call_events_actor_id_users"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    citation_repaired: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    generation_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
