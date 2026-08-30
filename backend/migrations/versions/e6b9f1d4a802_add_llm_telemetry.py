"""add LLM telemetry

Revision ID: e6b9f1d4a802
Revises: d3c7a9e5f204
Create Date: 2026-07-27 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e6b9f1d4a802"
down_revision: str | None = "d3c7a9e5f204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_call_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_llm_call_events_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "chat_conversations.id",
                name="fk_llm_call_events_conversation_id_conversations",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "message_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "chat_messages.id",
                name="fk_llm_call_events_message_id_messages",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "actor_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_llm_call_events_actor_id_users"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cache_hit", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("citation_repaired", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("generation_id", sa.String(length=255), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_llm_call_events_project_id", "llm_call_events", ["project_id"])
    op.create_index(
        "ix_llm_call_events_conversation_id", "llm_call_events", ["conversation_id"]
    )
    op.create_index("ix_llm_call_events_actor_id", "llm_call_events", ["actor_id"])
    op.create_index("ix_llm_call_events_created_at", "llm_call_events", ["created_at"])
    op.create_index(
        "ix_llm_call_events_provider_model", "llm_call_events", ["provider", "model"]
    )


def downgrade() -> None:
    op.drop_index("ix_llm_call_events_provider_model", table_name="llm_call_events")
    op.drop_index("ix_llm_call_events_created_at", table_name="llm_call_events")
    op.drop_index("ix_llm_call_events_actor_id", table_name="llm_call_events")
    op.drop_index("ix_llm_call_events_conversation_id", table_name="llm_call_events")
    op.drop_index("ix_llm_call_events_project_id", table_name="llm_call_events")
    op.drop_table("llm_call_events")
