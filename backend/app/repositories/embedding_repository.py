"""Data access for embedding runs and chunk vectors."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk, DocumentVersion, ProcessingStatus
from app.models.embedding import ChunkEmbedding, EmbeddingRun, EmbeddingRunStatus


class EmbeddingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def acquire_project_lock(self, project_id: uuid.UUID) -> None:
        """Serialize embedding-index mutations for a project on PostgreSQL."""
        if self.db.get_bind().dialect.name == "postgresql":
            key = int.from_bytes(project_id.bytes[:8], "big", signed=True)
            self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def create_run(self, run: EmbeddingRun) -> EmbeddingRun:
        self.db.add(run)
        self.db.flush()
        return run

    def get_run(self, project_id: uuid.UUID, run_id: uuid.UUID) -> EmbeddingRun | None:
        return self.db.execute(
            select(EmbeddingRun).where(
                EmbeddingRun.id == run_id, EmbeddingRun.project_id == project_id
            )
        ).scalar_one_or_none()

    def list_runs(
        self, project_id: uuid.UUID, *, page: int, page_size: int
    ) -> tuple[list[EmbeddingRun], int]:
        total = self.db.execute(
            select(func.count()).select_from(EmbeddingRun).where(
                EmbeddingRun.project_id == project_id
            )
        ).scalar_one()
        items = list(
            self.db.execute(
                select(EmbeddingRun)
                .where(EmbeddingRun.project_id == project_id)
                .order_by(EmbeddingRun.created_at.desc(), EmbeddingRun.id.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars()
        )
        return items, total

    def last_completed_run(self, project_id: uuid.UUID) -> EmbeddingRun | None:
        return self.db.execute(
            select(EmbeddingRun)
            .where(
                EmbeddingRun.project_id == project_id,
                EmbeddingRun.status == EmbeddingRunStatus.COMPLETED,
            )
            .order_by(EmbeddingRun.completed_at.desc(), EmbeddingRun.id.asc())
            .limit(1)
        ).scalar_one_or_none()

    def eligible_chunks(
        self,
        project_id: uuid.UUID,
        *,
        document_id: uuid.UUID | None = None,
        version_number: int | None = None,
    ) -> list[DocumentChunk]:
        conditions = [
            Document.project_id == project_id,
            Document.is_active.is_(True),
            DocumentVersion.processing_status == ProcessingStatus.PROCESSED,
        ]
        if document_id is None:
            conditions.append(DocumentVersion.version_number == Document.current_version)
        else:
            conditions.append(Document.id == document_id)
            if version_number is None:
                conditions.append(DocumentVersion.version_number == Document.current_version)
            else:
                conditions.append(DocumentVersion.version_number == version_number)

        return list(
            self.db.execute(
                select(DocumentChunk)
                .join(Document, Document.id == DocumentChunk.document_id)
                .join(
                    DocumentVersion,
                    DocumentVersion.id == DocumentChunk.document_version_id,
                )
                .where(*conditions)
                .order_by(
                    DocumentChunk.document_id.asc(),
                    DocumentChunk.chunk_index.asc(),
                )
            ).scalars()
        )

    def existing_for_chunks(
        self,
        chunk_ids: list[uuid.UUID],
        *,
        provider: str,
        model: str,
    ) -> dict[uuid.UUID, ChunkEmbedding]:
        if not chunk_ids:
            return {}
        rows = self.db.execute(
            select(ChunkEmbedding).where(
                ChunkEmbedding.chunk_id.in_(chunk_ids),
                ChunkEmbedding.provider == provider,
                ChunkEmbedding.model == model,
            )
        ).scalars()
        return {row.chunk_id: row for row in rows}

    def upsert_embedding(
        self,
        *,
        chunk: DocumentChunk,
        run_id: uuid.UUID,
        provider: str,
        model: str,
        dimensions: int,
        content_sha256: str,
        embedding: list[float],
        existing: ChunkEmbedding | None,
    ) -> ChunkEmbedding:
        row = existing or ChunkEmbedding(
            project_id=chunk.project_id,
            document_id=chunk.document_id,
            document_version_id=chunk.document_version_id,
            chunk_id=chunk.id,
            run_id=run_id,
            provider=provider,
            model=model,
            dimensions=dimensions,
            content_sha256=content_sha256,
            embedding=embedding,
        )
        row.project_id = chunk.project_id
        row.document_id = chunk.document_id
        row.document_version_id = chunk.document_version_id
        row.run_id = run_id
        row.dimensions = dimensions
        row.content_sha256 = content_sha256
        row.embedding = embedding
        self.db.add(row)
        return row
