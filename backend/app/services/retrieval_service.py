"""Hybrid project retrieval with dense, lexical, RRF, and optional reranking."""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.embeddings.base import validate_embeddings
from app.embeddings.factory import get_embedding_provider
from app.models.document import ChunkSourceKind, DocumentType
from app.models.user import User
from app.repositories.retrieval_repository import CandidateScore, ChunkContext, RetrievalRepository
from app.reranking.factory import get_reranker
from app.schemas.retrieval import RetrievalMode
from app.services.project_service import get_project

logger = get_logger(__name__)
_WHITESPACE_RE = re.compile(r"\s+")


class RetrievalServiceError(Exception):
    code = "RETRIEVAL_FAILED"
    safe_message = "The project search could not be completed."


class RetrievalQueryTooLargeError(RetrievalServiceError):
    code = "RETRIEVAL_QUERY_TOO_LARGE"
    safe_message = "The search query exceeds the configured size limit."


class RetrievalLimitError(RetrievalServiceError):
    code = "RETRIEVAL_LIMIT_EXCEEDED"
    safe_message = "The requested retrieval limit exceeds the configured maximum."


@dataclass(frozen=True)
class ScoredRetrievalResult:
    context: ChunkContext
    vector_similarity: float | None
    lexical_score: float | None
    fusion_score: float
    rerank_score: float | None


@dataclass(frozen=True)
class RetrievalOutcome:
    project_id: uuid.UUID
    mode: RetrievalMode
    top_k: int
    candidate_k: int
    vector_candidates: int
    lexical_candidates: int
    fused_candidates: int
    rerank_requested: bool
    rerank_applied: bool
    rerank_provider: str | None
    rerank_model: str | None
    embedding_provider: str | None
    embedding_model: str | None
    elapsed_ms: float
    results: list[ScoredRetrievalResult]


@dataclass
class _FusedCandidate:
    chunk_id: uuid.UUID
    vector_similarity: float | None = None
    lexical_score: float | None = None
    fusion_raw: float = 0.0
    fusion_score: float = 0.0
    rerank_score: float | None = None


def _add_ranked_candidates(
    fused: dict[uuid.UUID, _FusedCandidate],
    candidates: list[CandidateScore],
    *,
    source: str,
    weight: float,
    rrf_k: int,
) -> None:
    for rank, candidate in enumerate(candidates, start=1):
        item = fused.setdefault(candidate.chunk_id, _FusedCandidate(chunk_id=candidate.chunk_id))
        item.fusion_raw += weight / (rrf_k + rank)
        if source == "vector":
            item.vector_similarity = candidate.score
        else:
            item.lexical_score = candidate.score


def _content_key(content: str) -> str:
    normalized = _WHITESPACE_RE.sub(" ", content).strip().casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def search_project(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    query: str,
    mode: RetrievalMode,
    top_k: int,
    candidate_k: int | None,
    document_ids: list[uuid.UUID],
    document_types: list[DocumentType],
    source_kinds: list[ChunkSourceKind],
    rerank: bool,
) -> RetrievalOutcome:
    started = time.perf_counter()
    get_project(db, actor=actor, project_id=project_id)

    cleaned_query = query.strip()
    if len(cleaned_query) > settings.retrieval_max_query_chars:
        raise RetrievalQueryTooLargeError()
    if top_k > settings.retrieval_max_top_k:
        raise RetrievalLimitError()

    effective_candidate_k = candidate_k or max(
        settings.retrieval_default_candidate_k, top_k
    )
    if effective_candidate_k < top_k or effective_candidate_k > settings.retrieval_max_candidate_k:
        raise RetrievalLimitError()

    repo = RetrievalRepository(db)
    vector_rows: list[CandidateScore] = []
    lexical_rows: list[CandidateScore] = []
    embedding_provider_name: str | None = None
    embedding_model_name: str | None = None

    if mode in {RetrievalMode.HYBRID, RetrievalMode.VECTOR}:
        provider = get_embedding_provider(settings)
        identity = provider.identity
        query_vector = validate_embeddings(
            provider.embed([cleaned_query]),
            expected_count=1,
            dimensions=identity.dimensions,
        )[0]
        embedding_provider_name = identity.provider
        embedding_model_name = identity.model
        vector_rows = repo.vector_candidates(
            project_id=project_id,
            query_vector=query_vector,
            provider=identity.provider,
            model=identity.model,
            dimensions=identity.dimensions,
            limit=effective_candidate_k,
            document_ids=document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
        )

    if mode in {RetrievalMode.HYBRID, RetrievalMode.LEXICAL}:
        lexical_rows = repo.lexical_candidates(
            project_id=project_id,
            query=cleaned_query,
            limit=effective_candidate_k,
            document_ids=document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
        )

    fused: dict[uuid.UUID, _FusedCandidate] = {}
    active_vector_weight = (
        settings.retrieval_vector_weight
        if mode in {RetrievalMode.HYBRID, RetrievalMode.VECTOR}
        else 0.0
    )
    active_lexical_weight = (
        settings.retrieval_lexical_weight
        if mode in {RetrievalMode.HYBRID, RetrievalMode.LEXICAL}
        else 0.0
    )
    _add_ranked_candidates(
        fused,
        vector_rows,
        source="vector",
        weight=active_vector_weight,
        rrf_k=settings.retrieval_rrf_k,
    )
    _add_ranked_candidates(
        fused,
        lexical_rows,
        source="lexical",
        weight=active_lexical_weight,
        rrf_k=settings.retrieval_rrf_k,
    )

    maximum_rrf = (
        active_vector_weight + active_lexical_weight
    ) / (settings.retrieval_rrf_k + 1)
    for candidate in fused.values():
        candidate.fusion_score = (
            min(1.0, max(0.0, candidate.fusion_raw / maximum_rrf))
            if maximum_rrf > 0
            else 0.0
        )

    ordered = sorted(
        fused.values(),
        key=lambda item: (-item.fusion_score, str(item.chunk_id)),
    )
    contexts = repo.hydrate(
        project_id=project_id,
        chunk_ids=[item.chunk_id for item in ordered],
    )

    # Drop candidates that disappeared during a concurrent document reprocess,
    # and suppress exact duplicate text so the RAG context is not wasted.
    hydrated: list[tuple[_FusedCandidate, ChunkContext]] = []
    seen_content: set[str] = set()
    for item in ordered:
        context = contexts.get(item.chunk_id)
        if context is None:
            continue
        key = _content_key(context.chunk.content)
        if key in seen_content:
            continue
        seen_content.add(key)
        hydrated.append((item, context))

    rerank_applied = False
    rerank_provider_name: str | None = None
    rerank_model_name: str | None = None
    if rerank and hydrated:
        reranker = get_reranker(settings)
        rerank_identity = reranker.identity
        rerank_count = min(len(hydrated), settings.rerank_max_candidates)
        passages = [
            context.chunk.content[: settings.rerank_max_passage_chars]
            for _item, context in hydrated[:rerank_count]
        ]
        scores = reranker.score(cleaned_query, passages)
        for (item, _context), score in zip(hydrated[:rerank_count], scores, strict=True):
            item.rerank_score = score
        rerank_applied = True
        rerank_provider_name = rerank_identity.provider
        rerank_model_name = rerank_identity.model
        reranked_head = sorted(
            hydrated[:rerank_count],
            key=lambda pair: (
                -(pair[0].rerank_score if pair[0].rerank_score is not None else -1.0),
                -pair[0].fusion_score,
                str(pair[0].chunk_id),
            ),
        )
        hydrated = reranked_head + hydrated[rerank_count:]

    final_results = [
        ScoredRetrievalResult(
            context=context,
            vector_similarity=item.vector_similarity,
            lexical_score=item.lexical_score,
            fusion_score=round(item.fusion_score, 8),
            rerank_score=(round(item.rerank_score, 8) if item.rerank_score is not None else None),
        )
        for item, context in hydrated[:top_k]
    ]
    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    logger.info(
        "Project retrieval complete project_id=%s mode=%s top_k=%s vector_candidates=%s "
        "lexical_candidates=%s results=%s rerank=%s elapsed_ms=%s",
        project_id,
        mode.value,
        top_k,
        len(vector_rows),
        len(lexical_rows),
        len(final_results),
        rerank_applied,
        elapsed_ms,
    )
    return RetrievalOutcome(
        project_id=project_id,
        mode=mode,
        top_k=top_k,
        candidate_k=effective_candidate_k,
        vector_candidates=len(vector_rows),
        lexical_candidates=len(lexical_rows),
        fused_candidates=len(hydrated),
        rerank_requested=rerank,
        rerank_applied=rerank_applied,
        rerank_provider=rerank_provider_name,
        rerank_model=rerank_model_name,
        embedding_provider=embedding_provider_name,
        embedding_model=embedding_model_name,
        elapsed_ms=elapsed_ms,
        results=final_results,
    )
