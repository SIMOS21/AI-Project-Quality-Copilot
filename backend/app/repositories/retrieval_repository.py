"""Project-scoped dense and lexical retrieval data access."""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import bindparam, or_, select, text
from sqlalchemy.orm import Session

from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentOrigin,
    DocumentType,
    DocumentVersion,
    ProcessingStatus,
)
from app.models.embedding import ChunkEmbedding

_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)


@dataclass(frozen=True)
class CandidateScore:
    chunk_id: uuid.UUID
    score: float


@dataclass(frozen=True)
class ChunkContext:
    chunk: DocumentChunk
    document: Document
    version: DocumentVersion


class RetrievalRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _filter_sql(
        *,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ) -> tuple[str, dict[str, object], list[str]]:
        clauses: list[str] = []
        params: dict[str, object] = {}
        expanding: list[str] = []
        if document_ids:
            clauses.append("d.id IN :document_ids")
            params["document_ids"] = document_ids
            expanding.append("document_ids")
        if visible_chat_document_ids is not None:
            params["project_upload_origin"] = DocumentOrigin.PROJECT_UPLOAD.value
            if visible_chat_document_ids:
                clauses.append(
                    "(d.origin = :project_upload_origin OR d.id IN :visible_chat_document_ids)"
                )
                params["visible_chat_document_ids"] = visible_chat_document_ids
                expanding.append("visible_chat_document_ids")
            else:
                clauses.append("d.origin = :project_upload_origin")
        if document_types:
            clauses.append("d.document_type IN :document_types")
            params["document_types"] = [item.value for item in document_types]
            expanding.append("document_types")
        if source_kinds:
            clauses.append("dc.source_kind IN :source_kinds")
            params["source_kinds"] = [item.value for item in source_kinds]
            expanding.append("source_kinds")
        suffix = "" if not clauses else " AND " + " AND ".join(clauses)
        return suffix, params, expanding

    @staticmethod
    def _vector_literal(vector: list[float]) -> str:
        if not vector or not all(math.isfinite(float(value)) for value in vector):
            raise ValueError("Query vector must contain finite values.")
        return "[" + ",".join(format(float(value), ".12g") for value in vector) + "]"

    def _eligible_orm_query(
        self,
        *,
        project_id: uuid.UUID,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ):
        statement = (
            select(DocumentChunk, Document, DocumentVersion)
            .join(Document, Document.id == DocumentChunk.document_id)
            .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
            .where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
                DocumentVersion.processing_status == ProcessingStatus.PROCESSED,
                DocumentVersion.version_number == Document.current_version,
            )
        )
        if document_ids:
            statement = statement.where(Document.id.in_(document_ids))
        if visible_chat_document_ids is not None:
            visibility = Document.origin == DocumentOrigin.PROJECT_UPLOAD
            if visible_chat_document_ids:
                visibility = or_(visibility, Document.id.in_(visible_chat_document_ids))
            statement = statement.where(visibility)
        if document_types:
            statement = statement.where(Document.document_type.in_(document_types))
        if source_kinds:
            statement = statement.where(DocumentChunk.source_kind.in_(source_kinds))
        return statement

    def hydrate(
        self,
        *,
        project_id: uuid.UUID,
        chunk_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, ChunkContext]:
        if not chunk_ids:
            return {}
        rows = self.db.execute(
            select(DocumentChunk, Document, DocumentVersion)
            .join(Document, Document.id == DocumentChunk.document_id)
            .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
            .where(
                DocumentChunk.id.in_(chunk_ids),
                DocumentChunk.project_id == project_id,
                Document.project_id == project_id,
                Document.is_active.is_(True),
                DocumentVersion.document_id == Document.id,
                DocumentVersion.processing_status == ProcessingStatus.PROCESSED,
                DocumentVersion.version_number == Document.current_version,
            )
        ).all()
        return {
            chunk.id: ChunkContext(chunk=chunk, document=document, version=version)
            for chunk, document, version in rows
        }

    def vector_candidates(
        self,
        *,
        project_id: uuid.UUID,
        query_vector: list[float],
        provider: str,
        model: str,
        dimensions: int,
        limit: int,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ) -> list[CandidateScore]:
        if self.db.get_bind().dialect.name != "postgresql":
            return self._vector_candidates_fallback(
                project_id=project_id,
                query_vector=query_vector,
                provider=provider,
                model=model,
                dimensions=dimensions,
                limit=limit,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )

        suffix, filters, expanding = self._filter_sql(
            document_ids=document_ids,
            visible_chat_document_ids=visible_chat_document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
        )
        sql = f"""
            SELECT dc.id AS chunk_id,
                   GREATEST(-1.0, LEAST(1.0,
                       1.0 - (ce.embedding::halfvec(2048) <=> CAST(:query_vector AS halfvec(2048)))
                   )) AS similarity
            FROM chunk_embeddings ce
            JOIN document_chunks dc ON dc.id = ce.chunk_id
            JOIN documents d ON d.id = dc.document_id
            JOIN document_versions dv
              ON dv.id = dc.document_version_id AND dv.document_id = d.id
            WHERE ce.project_id = :project_id
              AND ce.provider = :provider
              AND ce.model = :model
              AND ce.dimensions = :dimensions
              AND d.project_id = :project_id
              AND d.is_active IS TRUE
              AND dv.processing_status = 'processed'
              AND dv.version_number = d.current_version
              {suffix}
            ORDER BY ce.embedding::halfvec(2048) <=> CAST(:query_vector AS halfvec(2048)), dc.id
            LIMIT :candidate_limit
        """
        statement = text(sql)
        for name in expanding:
            statement = statement.bindparams(bindparam(name, expanding=True))
        params: dict[str, object] = {
            "project_id": project_id,
            "provider": provider,
            "model": model,
            "dimensions": dimensions,
            "query_vector": self._vector_literal(query_vector),
            "candidate_limit": limit,
            **filters,
        }
        rows = self.db.execute(statement, params).mappings()
        return [
            CandidateScore(chunk_id=uuid.UUID(str(row["chunk_id"])), score=float(row["similarity"]))
            for row in rows
        ]

    def embedding_vectors_for_chunks(
        self,
        *,
        project_id: uuid.UUID,
        chunk_ids: list[uuid.UUID],
        provider: str,
        model: str,
        dimensions: int,
    ) -> dict[uuid.UUID, list[float]]:
        """Load existing production embeddings for lexical PRF fallback."""
        if not chunk_ids:
            return {}

        rows = self.db.execute(
            select(
                ChunkEmbedding.chunk_id,
                ChunkEmbedding.embedding,
            ).where(
                ChunkEmbedding.project_id == project_id,
                ChunkEmbedding.chunk_id.in_(chunk_ids),
                ChunkEmbedding.provider == provider,
                ChunkEmbedding.model == model,
                ChunkEmbedding.dimensions == dimensions,
            )
        ).all()

        return {
            chunk_id: [float(value) for value in embedding]
            for chunk_id, embedding in rows
        }

    def lexical_candidates(
        self,
        *,
        project_id: uuid.UUID,
        query: str,
        limit: int,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ) -> list[CandidateScore]:
        if self.db.get_bind().dialect.name != "postgresql":
            return self._lexical_candidates_fallback(
                project_id=project_id,
                query=query,
                limit=limit,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )

        suffix, filters, expanding = self._filter_sql(
            document_ids=document_ids,
            visible_chat_document_ids=visible_chat_document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
        )
        sql = f"""
            WITH search_query AS (
                SELECT websearch_to_tsquery('simple', :query) AS query
            )
            SELECT dc.id AS chunk_id,
                   ts_rank_cd(
                       to_tsvector('simple', COALESCE(dc.content, '')),
                       search_query.query,
                       32
                   ) AS lexical_score
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            JOIN document_versions dv
              ON dv.id = dc.document_version_id AND dv.document_id = d.id
            CROSS JOIN search_query
            WHERE dc.project_id = :project_id
              AND d.project_id = :project_id
              AND d.is_active IS TRUE
              AND dv.processing_status = 'processed'
              AND dv.version_number = d.current_version
              AND search_query.query <> ''::tsquery
              AND to_tsvector('simple', COALESCE(dc.content, '')) @@ search_query.query
              {suffix}
            ORDER BY lexical_score DESC, dc.id
            LIMIT :candidate_limit
        """
        statement = text(sql)
        for name in expanding:
            statement = statement.bindparams(bindparam(name, expanding=True))
        rows = self.db.execute(
            statement,
            {
                "project_id": project_id,
                "query": query,
                "candidate_limit": limit,
                **filters,
            },
        ).mappings()
        return [
            CandidateScore(
                chunk_id=uuid.UUID(str(row["chunk_id"])),
                score=float(row["lexical_score"]),
            )
            for row in rows
        ]

    def _vector_candidates_fallback(
        self,
        *,
        project_id: uuid.UUID,
        query_vector: list[float],
        provider: str,
        model: str,
        dimensions: int,
        limit: int,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ) -> list[CandidateScore]:
        statement = (
            select(DocumentChunk.id, ChunkEmbedding.embedding)
            .join(Document, Document.id == DocumentChunk.document_id)
            .join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
                DocumentVersion.processing_status == ProcessingStatus.PROCESSED,
                DocumentVersion.version_number == Document.current_version,
                ChunkEmbedding.project_id == project_id,
                ChunkEmbedding.provider == provider,
                ChunkEmbedding.model == model,
                ChunkEmbedding.dimensions == dimensions,
            )
        )
        if document_ids:
            statement = statement.where(Document.id.in_(document_ids))
        if visible_chat_document_ids is not None:
            visibility = Document.origin == DocumentOrigin.PROJECT_UPLOAD
            if visible_chat_document_ids:
                visibility = or_(visibility, Document.id.in_(visible_chat_document_ids))
            statement = statement.where(visibility)
        if document_types:
            statement = statement.where(Document.document_type.in_(document_types))
        if source_kinds:
            statement = statement.where(DocumentChunk.source_kind.in_(source_kinds))

        query_norm = math.sqrt(sum(value * value for value in query_vector))
        candidates: list[CandidateScore] = []
        for chunk_id, embedding in self.db.execute(statement):
            stored = [float(value) for value in embedding]
            stored_norm = math.sqrt(sum(value * value for value in stored))
            denominator = query_norm * stored_norm
            similarity = (
                sum(left * right for left, right in zip(query_vector, stored, strict=True))
                / denominator
                if denominator
                else 0.0
            )
            candidates.append(
                CandidateScore(chunk_id=chunk_id, score=max(-1.0, min(1.0, similarity)))
            )
        candidates.sort(key=lambda item: (-item.score, str(item.chunk_id)))
        return candidates[:limit]

    def _lexical_candidates_fallback(
        self,
        *,
        project_id: uuid.UUID,
        query: str,
        limit: int,
        document_ids: list[uuid.UUID],
        visible_chat_document_ids: list[uuid.UUID] | None = None,
        document_types: list[DocumentType],
        source_kinds: list[ChunkSourceKind],
    ) -> list[CandidateScore]:
        query_tokens = [
            token.casefold() for token in _TOKEN_RE.findall(query) if len(token) > 1
        ]
        unique_query = set(query_tokens)
        if not unique_query:
            return []
        phrase = " ".join(query_tokens)
        candidates: list[CandidateScore] = []
        rows = self.db.execute(
            self._eligible_orm_query(
                project_id=project_id,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )
        ).all()
        for chunk, _document, _version in rows:
            content_tokens = [token.casefold() for token in _TOKEN_RE.findall(chunk.content)]
            content_set = set(content_tokens)
            matched = unique_query & content_set
            if not matched:
                continue
            coverage = len(matched) / len(unique_query)
            frequency = sum(content_tokens.count(token) for token in unique_query)
            frequency_score = min(0.2, frequency / max(len(content_tokens), 1))
            phrase_bonus = 0.15 if phrase and phrase in " ".join(content_tokens) else 0.0
            candidates.append(
                CandidateScore(
                    chunk_id=chunk.id,
                    score=min(1.0, coverage + frequency_score + phrase_bonus),
                )
            )
        candidates.sort(key=lambda item: (-item.score, str(item.chunk_id)))
        return candidates[:limit]
