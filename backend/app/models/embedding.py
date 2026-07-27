"""Embedding-index persistence models for curated document chunks."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.db.vector import VectorType

EMBEDDING_DIMENSIONS = 1024


class EmbeddingRunStatus(enum.StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


def _enum(enum_class: type[enum.StrEnum], name: str, length: int) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class EmbeddingRun(Base):
    """Auditable project embedding-index execution."""

    __tablename__ = "embedding_runs"
    __table_args__ = (
        CheckConstraint("dimensions > 0", name="ck_embedding_runs_dimensions_positive"),
        CheckConstraint("total_chunks >= 0", name="ck_embedding_runs_total_nonnegative"),
        CheckConstraint("embedded_chunks >= 0", name="ck_embedding_runs_embedded_nonnegative"),
        CheckConstraint("skipped_chunks >= 0", name="ck_embedding_runs_skipped_nonnegative"),
        CheckConstraint("failed_chunks >= 0", name="ck_embedding_runs_failed_nonnegative"),
        CheckConstraint(
            "scoped_version_number IS NULL OR scoped_version_number >= 1",
            name="ck_embedding_runs_scoped_version_positive",
        ),
        Index("ix_embedding_runs_project_id", "project_id"),
        Index("ix_embedding_runs_project_provider_model", "project_id", "provider", "model"),
        Index("ix_embedding_runs_status", "status"),
        Index("ix_embedding_runs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_embedding_runs_project_id_projects"),
        nullable=False,
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_embedding_runs_initiated_by_users"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[EmbeddingRunStatus] = mapped_column(
        _enum(EmbeddingRunStatus, "embedding_run_status", 20),
        nullable=False,
        default=EmbeddingRunStatus.RUNNING,
    )
    force_reindex: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    scoped_document_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_embedding_runs_scoped_document_id_documents"),
        nullable=True,
    )
    scoped_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedded_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    safe_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ChunkEmbedding(Base):
    """One embedding for one curated chunk and provider/model pair."""

    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "chunk_id", "provider", "model", name="uq_chunk_embeddings_chunk_provider_model"
        ),
        CheckConstraint("dimensions > 0", name="ck_chunk_embeddings_dimensions_positive"),
        Index("ix_chunk_embeddings_project_id", "project_id"),
        Index("ix_chunk_embeddings_document_id", "document_id"),
        Index("ix_chunk_embeddings_version_id", "document_version_id"),
        Index("ix_chunk_embeddings_provider_model", "provider", "model"),
        Index(
            "ix_chunk_embeddings_project_provider_model",
            "project_id",
            "provider",
            "model",
        ),
        Index(
            "ix_chunk_embeddings_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("projects.id", name="fk_chunk_embeddings_project_id_projects"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("documents.id", name="fk_chunk_embeddings_document_id_documents"),
        nullable=False,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_versions.id",
            name="fk_chunk_embeddings_version_id_document_versions",
        ),
        nullable=False,
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey(
            "document_chunks.id",
            name="fk_chunk_embeddings_chunk_id_document_chunks",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("embedding_runs.id", name="fk_chunk_embeddings_run_id_embedding_runs"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        VectorType(EMBEDDING_DIMENSIONS), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
