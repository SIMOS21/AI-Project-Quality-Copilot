"""Hybrid project retrieval with dense, lexical, RRF, and optional reranking."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.embeddings.base import (
    EmbeddingProviderRateLimitError,
    EmbeddingProviderUnavailableError,
    validate_embeddings,
)
from app.embeddings.factory import get_embedding_provider
from app.models.document import ChunkSourceKind, DocumentType
from app.models.user import User
from app.repositories.retrieval_repository import CandidateScore, ChunkContext, RetrievalRepository
from app.reranking.factory import get_reranker
from app.retrieval.evidence_analysis import (
    analyze_evidence,
    jaccard_similarity,
    token_shingles,
)
from app.retrieval.query_planner import QueryPlan, plan_query
from app.schemas.retrieval import RetrievalMode
from app.services.project_service import get_project

logger = get_logger(__name__)

# Short process-local circuit breaker. A provider outage should not make every
# professional evidence query wait for the same external timeout.
_embedding_circuit_open_until = 0.0


def _mean_normalized_embedding(
    vectors: list[list[float]],
    dimensions: int,
) -> list[float] | None:
    """Create a normalized centroid in the existing embedding space."""

    usable = [vector for vector in vectors if len(vector) == dimensions]
    if not usable:
        return None

    centroid = [
        sum(vector[index] for vector in usable) / len(usable)
        for index in range(dimensions)
    ]

    norm = sum(value * value for value in centroid) ** 0.5
    if norm <= 0:
        return None

    return [value / norm for value in centroid]


def _lexical_prf_vector(
    repo: RetrievalRepository,
    *,
    project_id: uuid.UUID,
    seed_rows: list[CandidateScore],
    provider: str,
    model: str,
    dimensions: int,
    max_seeds: int = 5,
) -> list[float] | None:
    """Build fallback query vector from NVIDIA vectors of lexical hits."""

    seed_ids = [row.chunk_id for row in seed_rows[:max_seeds]]

    stored = repo.embedding_vectors_for_chunks(
        project_id=project_id,
        chunk_ids=seed_ids,
        provider=provider,
        model=model,
        dimensions=dimensions,
    )

    vectors = [
        stored[chunk_id]
        for chunk_id in seed_ids
        if chunk_id in stored
    ]

    return _mean_normalized_embedding(vectors, dimensions)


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
    business_relevance: float
    evidence_summary: str
    matched_terms: tuple[str, ...]
    evidence_category: str
    evidence_category_label: str
    status_signals: tuple[str, ...]
    status_labels: tuple[str, ...]
    document_year: int | None
    noise_score: float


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
    embedding_query_strategy: str
    embedding_query_fallback_applied: bool
    elapsed_ms: float
    query_variants: tuple[str, ...]
    expanded_terms: tuple[str, ...]
    temporal_anchors: tuple[str, ...]
    query_expansion_applied: bool
    diversity_applied: bool
    duplicates_removed: int
    low_quality_filtered: int
    period_start: int | None
    period_end: int | None
    temporal_evolution_detected: bool
    status_distribution: dict[str, int]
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
            item.vector_similarity = max(
                item.vector_similarity if item.vector_similarity is not None else -1.0,
                candidate.score,
            )
        else:
            item.lexical_score = max(
                item.lexical_score if item.lexical_score is not None else 0.0,
                candidate.score,
            )


def _single_query_plan(query: str) -> QueryPlan:
    cleaned = " ".join(query.strip().split())
    return QueryPlan(
        original_query=cleaned,
        normalized_query=cleaned.casefold(),
        variants=(cleaned,),
        expanded_terms=(),
        temporal_anchors=(),
        complex_query=False,
        temporal_query=False,
    )


def _diversify_hydrated(
    hydrated: list[tuple[_FusedCandidate, ChunkContext]],
    *,
    top_k: int,
    max_per_document: int,
) -> tuple[list[tuple[_FusedCandidate, ChunkContext]], bool]:
    """Prefer evidence from several documents, then fill from the original rank."""

    if top_k <= 1 or max_per_document <= 0:
        return hydrated, False

    selected: list[tuple[_FusedCandidate, ChunkContext]] = []
    deferred: list[tuple[_FusedCandidate, ChunkContext]] = []
    per_document: dict[uuid.UUID, int] = {}
    for pair in hydrated:
        document_id = pair[1].document.id
        if per_document.get(document_id, 0) < max_per_document:
            selected.append(pair)
            per_document[document_id] = per_document.get(document_id, 0) + 1
        else:
            deferred.append(pair)

    diversified = selected + deferred
    changed = [item[0].chunk_id for item in diversified[:top_k]] != [
        item[0].chunk_id for item in hydrated[:top_k]
    ]
    return diversified, changed


def _deduplicate_scored(
    results: list[ScoredRetrievalResult],
) -> tuple[list[ScoredRetrievalResult], int]:
    """Remove near-duplicate evidence while preserving cross-year evolution."""

    kept: list[ScoredRetrievalResult] = []
    signatures: list[tuple[ScoredRetrievalResult, set[tuple[str, ...]]]] = []
    removed = 0
    for result in results:
        signature = token_shingles(result.context.chunk.content)
        duplicate = False
        for existing, existing_signature in signatures:
            same_document = existing.context.document.id == result.context.document.id
            same_year = (
                existing.document_year is not None
                and existing.document_year == result.document_year
            )
            threshold = 0.82 if same_document else 0.95 if same_year else 1.01
            if threshold <= 1.0 and jaccard_similarity(signature, existing_signature) >= threshold:
                duplicate = True
                break
        if duplicate:
            removed += 1
            continue
        kept.append(result)
        signatures.append((result, signature))
    return kept, removed


def _diversify_scored(
    results: list[ScoredRetrievalResult],
    *,
    top_k: int,
    max_per_document: int,
) -> tuple[list[ScoredRetrievalResult], bool]:
    if top_k <= 1 or max_per_document <= 0:
        return results, False

    selected: list[ScoredRetrievalResult] = []
    deferred: list[ScoredRetrievalResult] = []
    per_document: dict[uuid.UUID, int] = {}
    per_year: dict[int, int] = {}
    for result in results:
        document_id = result.context.document.id
        year = result.document_year
        document_allowed = per_document.get(document_id, 0) < max_per_document
        year_allowed = year is None or per_year.get(year, 0) < max(2, top_k // 3)
        if document_allowed and year_allowed:
            selected.append(result)
            per_document[document_id] = per_document.get(document_id, 0) + 1
            if year is not None:
                per_year[year] = per_year.get(year, 0) + 1
        else:
            deferred.append(result)

    diversified = selected + deferred
    changed = [item.context.chunk.id for item in diversified[:top_k]] != [
        item.context.chunk.id for item in results[:top_k]
    ]
    return diversified, changed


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
    visible_chat_document_ids: list[uuid.UUID] | None = None,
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

    query_plan = (
        plan_query(
            cleaned_query,
            max_variants=settings.retrieval_query_max_variants,
        )
        if settings.retrieval_query_expansion_enabled
        else _single_query_plan(cleaned_query)
    )
    variants = list(query_plan.variants) or [cleaned_query]
    variant_weight = 1.0 / len(variants)

    repo = RetrievalRepository(db)
    fused: dict[uuid.UUID, _FusedCandidate] = {}
    vector_candidate_ids: set[uuid.UUID] = set()
    lexical_candidate_ids: set[uuid.UUID] = set()
    embedding_provider_name: str | None = None
    embedding_model_name: str | None = None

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

    lexical_rows_by_variant: dict[str, list[CandidateScore]] = {}
    embedding_query_strategy = "none"
    embedding_query_fallback_applied = False

    # Lexical first:
    # - normal HYBRID still performs RRF with lexical + vector
    # - if NVIDIA query embedding is unavailable, lexical results seed a
    #   pseudo-relevance-feedback vector in the SAME NVIDIA 2048D space.
    if active_lexical_weight:
        for variant in variants:
            rows = repo.lexical_candidates(
                project_id=project_id,
                query=variant,
                limit=effective_candidate_k,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )

            lexical_rows_by_variant[variant] = rows
            lexical_candidate_ids.update(item.chunk_id for item in rows)

            _add_ranked_candidates(
                fused,
                rows,
                source="lexical",
                weight=active_lexical_weight * variant_weight,
                rrf_k=settings.retrieval_rrf_k,
            )

            logger.debug(
                "Lexical retrieval variant project_id=%s variant=%s candidates=%s",
                project_id,
                variant[:120],
                len(rows),
            )

    if active_vector_weight:
        provider = get_embedding_provider(
            settings,
            timeout_seconds=settings.embedding_query_timeout_seconds,
        )
        identity = provider.identity

        embedding_provider_name = identity.provider
        embedding_model_name = identity.model

        global _embedding_circuit_open_until

        provider_vectors: list[list[float]] | None = None
        circuit_open = (
            time.monotonic() < _embedding_circuit_open_until
        )

        if not circuit_open:
            try:
                provider_vectors = validate_embeddings(
                    getattr(
                        provider,
                        "embed_query",
                        provider.embed,
                    )(variants),
                    expected_count=len(variants),
                    dimensions=identity.dimensions,
                )

                embedding_query_strategy = "provider"
                _embedding_circuit_open_until = 0.0

            except (
                EmbeddingProviderUnavailableError,
                EmbeddingProviderRateLimitError,
            ) as exc:

                # Explicit VECTOR mode must preserve its semantics.
                # Only HYBRID is allowed to use lexical PRF degradation.
                if mode == RetrievalMode.VECTOR:
                    raise

                embedding_query_fallback_applied = True
                embedding_query_strategy = "lexical_prf"

                _embedding_circuit_open_until = (
                    time.monotonic()
                    + settings.embedding_query_circuit_breaker_seconds
                )

                logger.warning(
                    "Embedding query provider unavailable; "
                    "using lexical PRF fallback "
                    "project_id=%s error=%s circuit_seconds=%s",
                    project_id,
                    exc.code,
                    settings.embedding_query_circuit_breaker_seconds,
                )

        else:
            if mode == RetrievalMode.VECTOR:
                raise EmbeddingProviderUnavailableError(
                    retry_after_seconds=max(
                        1,
                        int(
                            _embedding_circuit_open_until
                            - time.monotonic()
                        ),
                    )
                )

            embedding_query_fallback_applied = True
            embedding_query_strategy = "lexical_prf"

            logger.info(
                "Embedding query circuit open; "
                "using lexical PRF fallback project_id=%s",
                project_id,
            )

        if provider_vectors is not None:
            vector_inputs = list(
                zip(variants, provider_vectors, strict=True)
            )

        else:
            vector_inputs: list[tuple[str, list[float]]] = []

            # Global seeds are only used if a specific query variant produced
            # no lexical candidates.
            all_lexical_rows: list[CandidateScore] = []
            seen_seed_ids: set[uuid.UUID] = set()

            for variant in variants:
                for row in lexical_rows_by_variant.get(variant, []):
                    if row.chunk_id not in seen_seed_ids:
                        seen_seed_ids.add(row.chunk_id)
                        all_lexical_rows.append(row)

            for variant in variants:
                seed_rows = (
                    lexical_rows_by_variant.get(variant, [])
                    or all_lexical_rows
                )

                query_vector = _lexical_prf_vector(
                    repo,
                    project_id=project_id,
                    seed_rows=seed_rows,
                    provider=identity.provider,
                    model=identity.model,
                    dimensions=identity.dimensions,
                )

                if query_vector is not None:
                    vector_inputs.append(
                        (variant, query_vector)
                    )

        for variant, query_vector in vector_inputs:
            rows = repo.vector_candidates(
                project_id=project_id,
                query_vector=query_vector,
                provider=identity.provider,
                model=identity.model,
                dimensions=identity.dimensions,
                limit=effective_candidate_k,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )

            vector_candidate_ids.update(
                item.chunk_id for item in rows
            )

            _add_ranked_candidates(
                fused,
                rows,
                source="vector",
                weight=active_vector_weight * variant_weight,
                rrf_k=settings.retrieval_rrf_k,
            )

            logger.debug(
                "Vector retrieval variant "
                "project_id=%s variant=%s candidates=%s strategy=%s",
                project_id,
                variant[:120],
                len(rows),
                embedding_query_strategy,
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

    hydrated: list[tuple[_FusedCandidate, ChunkContext]] = []
    for item in ordered:
        context = contexts.get(item.chunk_id)
        if context is None:
            continue
        hydrated.append((item, context))

    hydrated, diversity_applied = _diversify_hydrated(
        hydrated,
        top_k=top_k,
        max_per_document=settings.retrieval_diversity_per_document,
    )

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
        hydrated, rerank_diversity = _diversify_hydrated(
            hydrated,
            top_k=top_k,
            max_per_document=settings.retrieval_diversity_per_document,
        )
        diversity_applied = diversity_applied or rerank_diversity

    analyzed_results: list[ScoredRetrievalResult] = []
    low_quality_filtered = 0
    for item, context in hydrated:
        analysis = analyze_evidence(
            query=cleaned_query,
            context=context,
            fusion_score=item.fusion_score,
            rerank_score=item.rerank_score,
        )
        # Very noisy OCR fragments are excluded unless they are the only
        # available candidates. Table chunks receive a more tolerant noise
        # estimate in evidence_analysis.py.
        if analysis.noise_score >= 0.86 and len(hydrated) - low_quality_filtered > top_k:
            low_quality_filtered += 1
            continue
        analyzed_results.append(
            ScoredRetrievalResult(
                context=context,
                vector_similarity=item.vector_similarity,
                lexical_score=item.lexical_score,
                fusion_score=round(item.fusion_score, 8),
                rerank_score=(
                    round(item.rerank_score, 8)
                    if item.rerank_score is not None
                    else None
                ),
                business_relevance=analysis.business_relevance,
                evidence_summary=analysis.summary,
                matched_terms=analysis.matched_terms,
                evidence_category=analysis.category,
                evidence_category_label=analysis.category_label,
                status_signals=analysis.status_signals,
                status_labels=analysis.status_labels,
                document_year=analysis.document_year,
                noise_score=analysis.noise_score,
            )
        )

    analyzed_results.sort(
        key=lambda result: (
            -result.business_relevance,
            -(result.rerank_score if result.rerank_score is not None else -1.0),
            -result.fusion_score,
            str(result.context.chunk.id),
        )
    )
    deduplicated, duplicates_removed = _deduplicate_scored(analyzed_results)
    deduplicated, business_diversity = _diversify_scored(
        deduplicated,
        top_k=top_k,
        max_per_document=settings.retrieval_diversity_per_document,
    )
    diversity_applied = diversity_applied or business_diversity
    final_results = deduplicated[:top_k]

    years = sorted(
        {result.document_year for result in final_results if result.document_year is not None}
    )
    status_distribution: dict[str, int] = {}
    for result in final_results:
        for signal in result.status_signals:
            status_distribution[signal] = status_distribution.get(signal, 0) + 1
    temporal_evolution_detected = len(years) >= 2 and len(status_distribution) >= 2
    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    logger.info(
        "Project retrieval complete project_id=%s mode=%s variants=%s top_k=%s "
        "vector_candidates=%s lexical_candidates=%s results=%s diversity=%s "
        "rerank=%s embedding_strategy=%s embedding_fallback=%s "
        "duplicates_removed=%s low_quality_filtered=%s elapsed_ms=%s",
        project_id,
        mode.value,
        len(variants),
        top_k,
        len(vector_candidate_ids),
        len(lexical_candidate_ids),
        len(final_results),
        diversity_applied,
        rerank_applied,
        embedding_query_strategy,
        embedding_query_fallback_applied,
        duplicates_removed,
        low_quality_filtered,
        elapsed_ms,
    )
    return RetrievalOutcome(
        project_id=project_id,
        mode=mode,
        top_k=top_k,
        candidate_k=effective_candidate_k,
        vector_candidates=len(vector_candidate_ids),
        lexical_candidates=len(lexical_candidate_ids),
        fused_candidates=len(hydrated),
        rerank_requested=rerank,
        rerank_applied=rerank_applied,
        rerank_provider=rerank_provider_name,
        rerank_model=rerank_model_name,
        embedding_provider=embedding_provider_name,
        embedding_model=embedding_model_name,
        embedding_query_strategy=embedding_query_strategy,
        embedding_query_fallback_applied=embedding_query_fallback_applied,
        elapsed_ms=elapsed_ms,
        query_variants=tuple(variants),
        expanded_terms=query_plan.expanded_terms,
        temporal_anchors=query_plan.temporal_anchors,
        query_expansion_applied=len(variants) > 1,
        diversity_applied=diversity_applied,
        duplicates_removed=duplicates_removed,
        low_quality_filtered=low_quality_filtered,
        period_start=years[0] if years else None,
        period_end=years[-1] if years else None,
        temporal_evolution_detected=temporal_evolution_detected,
        status_distribution=status_distribution,
        results=final_results,
    )
