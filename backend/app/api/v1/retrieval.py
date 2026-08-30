"""Project-scoped hybrid retrieval endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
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
from app.models.user import User
from app.reranking.base import (
    RerankerAuthenticationError,
    RerankerConfigurationError,
    RerankerError,
    RerankerRateLimitError,
    RerankerUnavailableError,
)
from app.schemas.common import ResponseEnvelope
from app.schemas.retrieval import (
    HybridSearchRequest,
    HybridSearchResponse,
    RetrievalCitation,
    RetrievalMeta,
    RetrievalResultPublic,
    RetrievalTimelineEntry,
    RetrievalScore,
)
from app.services.project_service import ProjectNotFoundError
from app.services.retrieval_service import (
    RetrievalLimitError,
    RetrievalQueryTooLargeError,
    RetrievalServiceError,
    search_project,
)

router = APIRouter()


def _raise_search_error(exc: Exception) -> None:
    if isinstance(exc, ProjectNotFoundError):
        status_code = http_status.HTTP_404_NOT_FOUND
        code = "PROJECT_NOT_FOUND"
        message = "Project not found."
    elif isinstance(exc, RerankerConfigurationError):
        # Preserve the public API contract introduced by the retrieval module.
        # Internally the provider taxonomy is more explicit, but existing
        # clients/tests still rely on this stable configuration error code.
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = "RERANKER_NOT_CONFIGURED"
        message = exc.safe_message
    elif isinstance(
        exc,
        (
            EmbeddingProviderConfigurationError,
            EmbeddingProviderAuthenticationError,
            RerankerAuthenticationError,
        ),
    ):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (EmbeddingProviderRateLimitError, RerankerRateLimitError)):
        status_code = http_status.HTTP_429_TOO_MANY_REQUESTS
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (EmbeddingProviderUnavailableError, RerankerUnavailableError)):
        status_code = http_status.HTTP_503_SERVICE_UNAVAILABLE
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (EmbeddingProviderError, RerankerError)):
        status_code = http_status.HTTP_502_BAD_GATEWAY
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, (RetrievalQueryTooLargeError, RetrievalLimitError)):
        status_code = http_status.HTTP_422_UNPROCESSABLE_CONTENT
        code = exc.code
        message = exc.safe_message
    elif isinstance(exc, RetrievalServiceError):
        status_code = http_status.HTTP_400_BAD_REQUEST
        code = exc.code
        message = exc.safe_message
    else:  # pragma: no cover - route only forwards known domain errors
        raise exc
    raise HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    ) from exc


@router.post(
    "/projects/{project_id}/search",
    response_model_exclude_none=True,
)
def search(
    project_id: uuid.UUID,
    payload: HybridSearchRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ResponseEnvelope[HybridSearchResponse]:
    """Search only active, current, processed chunks visible in one project."""
    try:
        outcome = search_project(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            query=payload.query,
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
        RetrievalServiceError,
        EmbeddingProviderError,
        RerankerError,
    ) as exc:
        _raise_search_error(exc)
        raise AssertionError("unreachable")

    results: list[RetrievalResultPublic] = []
    for rank, item in enumerate(outcome.results, start=1):
        chunk = item.context.chunk
        document = item.context.document
        version = item.context.version
        results.append(
            RetrievalResultPublic(
                rank=rank,
                content=chunk.content[: settings.retrieval_max_result_chars],
                evidence_summary=item.evidence_summary,
                matched_terms=list(item.matched_terms),
                evidence_category=item.evidence_category,
                evidence_category_label=item.evidence_category_label,
                status_signals=list(item.status_signals),
                status_labels=list(item.status_labels),
                citation=RetrievalCitation(
                    chunk_id=chunk.id,
                    document_id=document.id,
                    document_version_id=version.id,
                    filename=document.original_filename,
                    document_type=document.document_type,
                    version_number=version.version_number,
                    chunk_index=chunk.chunk_index,
                    source_kind=chunk.source_kind,
                    page_number=chunk.page_number,
                    sheet_name=chunk.sheet_name,
                    section_title=chunk.section_title,
                    document_year=item.document_year,
                ),
                score=RetrievalScore(
                    vector_similarity=(
                        round(item.vector_similarity, 8)
                        if item.vector_similarity is not None
                        else None
                    ),
                    lexical_score=(
                        round(item.lexical_score, 8)
                        if item.lexical_score is not None
                        else None
                    ),
                    fusion_score=item.fusion_score,
                    rerank_score=item.rerank_score,
                    business_relevance=item.business_relevance,
                    noise_score=item.noise_score,
                ),
            )
        )

    timeline = [
        RetrievalTimelineEntry(
            year=item.document_year,
            document_id=item.context.document.id,
            filename=item.context.document.original_filename,
            rank=rank,
            page_number=item.context.chunk.page_number,
            section_title=item.context.chunk.section_title,
            category=item.evidence_category,
            category_label=item.evidence_category_label,
            status_signals=list(item.status_signals),
            status_labels=list(item.status_labels),
            summary=item.evidence_summary,
        )
        for rank, item in sorted(
            enumerate(outcome.results, start=1),
            key=lambda pair: (
                pair[1].document_year is None,
                pair[1].document_year or 9999,
                pair[0],
            ),
        )
        if item.status_signals or item.document_year is not None
    ]

    return ResponseEnvelope(
        data=HybridSearchResponse(
            project_id=outcome.project_id,
            results=results,
            timeline=timeline,
            meta=RetrievalMeta(
                mode=outcome.mode,
                top_k=outcome.top_k,
                candidate_k=outcome.candidate_k,
                vector_candidates=outcome.vector_candidates,
                lexical_candidates=outcome.lexical_candidates,
                fused_candidates=outcome.fused_candidates,
                rerank_requested=outcome.rerank_requested,
                rerank_applied=outcome.rerank_applied,
                rerank_provider=outcome.rerank_provider,
                rerank_model=outcome.rerank_model,
                embedding_provider=outcome.embedding_provider,
                embedding_model=outcome.embedding_model,
                embedding_query_strategy=outcome.embedding_query_strategy,
                embedding_query_fallback_applied=(
                    outcome.embedding_query_fallback_applied
                ),
                query_variants=list(outcome.query_variants),
                expanded_terms=list(outcome.expanded_terms),
                temporal_anchors=list(outcome.temporal_anchors),
                query_expansion_applied=outcome.query_expansion_applied,
                diversity_applied=outcome.diversity_applied,
                duplicates_removed=outcome.duplicates_removed,
                low_quality_filtered=outcome.low_quality_filtered,
                documents_covered=len({item.context.document.id for item in outcome.results}),
                years_covered=sorted(
                    {
                        item.document_year
                        for item in outcome.results
                        if item.document_year is not None
                    }
                ),
                period_start=outcome.period_start,
                period_end=outcome.period_end,
                temporal_evolution_detected=outcome.temporal_evolution_detected,
                status_distribution=outcome.status_distribution,
                elapsed_ms=outcome.elapsed_ms,
            ),
        )
    )
