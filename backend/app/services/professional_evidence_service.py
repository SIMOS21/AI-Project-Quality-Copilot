"""Professional multi-query evidence retrieval for complex project analysis.

The standard retrieval endpoint remains useful for technical inspection. This
module adds a bounded orchestration layer for Chat and Agents: complex business
questions are decomposed into auditable evidence dimensions, searched
independently, then merged with document and time diversity.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.document import ChunkSourceKind, DocumentType
from app.models.user import User
from app.schemas.retrieval import RetrievalMode
from app.services.retrieval_service import (
    RetrievalOutcome,
    ScoredRetrievalResult,
    search_project,
)

_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class EvidenceQuery:
    key: str
    label: str
    query: str


@dataclass(frozen=True)
class ProfessionalEvidenceBundle:
    outcome: RetrievalOutcome
    analysis_queries: tuple[EvidenceQuery, ...]
    result_dimensions: dict[uuid.UUID, tuple[str, ...]]
    documents_covered: tuple[str, ...]
    years_covered: tuple[str, ...]
    coverage_gaps: tuple[str, ...]


def _clean(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value).strip()


def _years(value: str) -> list[str]:
    return list(dict.fromkeys(_YEAR_RE.findall(value)))


def _result_year(result: ScoredRetrievalResult) -> str | None:
    return str(result.document_year) if result.document_year is not None else None


def build_evidence_queries(question: str) -> tuple[EvidenceQuery, ...]:
    """Build a small, deterministic and auditable business-analysis plan."""

    cleaned = _clean(question)
    normalized = cleaned.casefold()
    years = _years(cleaned)
    earliest = years[0] if years else ""
    latest = years[-1] if years else ""

    queries: list[EvidenceQuery] = [
        EvidenceQuery("question", "Question principale", cleaned),
    ]

    temporal = (
        len(years) >= 2
        or any(
            marker in normalized
            for marker in (
                "compare",
                "comparaison",
                "évolution",
                "longitudinal",
                "initial",
                "situation actuelle",
                "situation récente",
                "restructuration",
            )
        )
    )
    decision = any(
        marker in normalized
        for marker in (
            "action",
            "solution",
            "recommand",
            "décision",
            "prioritaire",
            "plan",
            "corriger",
        )
    )

    if temporal:
        queries.extend(
            [
                EvidenceQuery(
                    "baseline",
                    "Engagements et référence initiale",
                    _clean(
                        f"objectifs initiaux engagements cibles baseline indicateurs "
                        f"résultats attendus {earliest}"
                    ),
                ),
                EvidenceQuery(
                    "current_state",
                    "Résultats observés et situation récente",
                    _clean(
                        f"résultats atteints avancement performance réalisé situation "
                        f"récente état actuel {latest}"
                    ),
                ),
                EvidenceQuery(
                    "delays",
                    "Retards et blocages",
                    "retard échéance jalon non achevé en cours blocage report délai action",
                ),
                EvidenceQuery(
                    "scope_changes",
                    "Changements de périmètre",
                    "restructuration réallocation annulation prolongation "
                    "modification périmètre indicateur",
                ),
                EvidenceQuery(
                    "risk_evolution",
                    "Évolution des risques",
                    "risque critique substantiel évolution mise en œuvre "
                    "gouvernance capacité responsabilité",
                ),
            ]
        )
    else:
        if any(token in normalized for token in ("risque", "incident", "blocage", "anomal")):
            queries.append(
                EvidenceQuery(
                    "risks",
                    "Risques et incidents",
                    "risque incident anomalie blocage impact probabilité mesure atténuation",
                )
            )
        if any(token in normalized for token in ("budget", "coût", "financ", "décaisse")):
            queries.append(
                EvidenceQuery(
                    "finance",
                    "Budget et finances",
                    "budget coût financement décaissement écart réallocation consommation",
                )
            )
        if any(
            token in normalized
            for token in ("respons", "gouvernance", "organigramme", "pilotage")
        ):
            queries.append(
                EvidenceQuery(
                    "governance",
                    "Gouvernance et responsabilités",
                    "gouvernance responsabilité propriétaire organigramme "
                    "comité pilotage poste vacant",
                )
            )
        if any(token in normalized for token in ("retard", "délai", "planning", "échéance")):
            queries.append(
                EvidenceQuery(
                    "schedule",
                    "Planning et échéances",
                    "retard délai échéance jalon calendrier en cours non achevé report",
                )
            )

    if decision:
        queries.append(
            EvidenceQuery(
                "actions",
                "Actions, décisions et contrôles",
                "action corrective recommandation responsable échéance "
                "décision contrôle preuve clôture",
            )
        )

    deduplicated: list[EvidenceQuery] = []
    seen: set[str] = set()
    for item in queries:
        key = item.query.casefold()
        if not item.query or key in seen:
            continue
        seen.add(key)
        deduplicated.append(item)
    return tuple(deduplicated[:7])


def _select_diverse_results(
    per_query_results: list[tuple[EvidenceQuery, list[ScoredRetrievalResult]]],
    *,
    top_k: int,
) -> tuple[list[ScoredRetrievalResult], dict[uuid.UUID, tuple[str, ...]]]:
    by_chunk: dict[uuid.UUID, ScoredRetrievalResult] = {}
    dimensions: dict[uuid.UUID, list[str]] = {}
    query_order: list[uuid.UUID] = []

    for query, results in per_query_results:
        for result in results:
            chunk_id = result.context.chunk.id
            dimensions.setdefault(chunk_id, []).append(query.label)
            existing = by_chunk.get(chunk_id)
            existing_score = (
                existing.business_relevance if existing is not None else -1.0
            )
            score = result.business_relevance
            if existing is None or score > existing_score:
                by_chunk[chunk_id] = result
        if results:
            first_id = results[0].context.chunk.id
            if first_id not in query_order:
                query_order.append(first_id)

    ranked = sorted(
        by_chunk.values(),
        key=lambda item: (
            -item.business_relevance,
            str(item.context.chunk.id),
        ),
    )

    selected: list[ScoredRetrievalResult] = []
    selected_ids: set[uuid.UUID] = set()
    per_document: dict[uuid.UUID, int] = {}
    per_year: dict[str, int] = {}

    def add(result: ScoredRetrievalResult, *, force: bool = False) -> bool:
        chunk_id = result.context.chunk.id
        if chunk_id in selected_ids or len(selected) >= top_k:
            return False
        document_id = result.context.document.id
        year = _result_year(result)
        if not force:
            if per_document.get(document_id, 0) >= 2:
                return False
            if year and per_year.get(year, 0) >= 4:
                return False
        selected.append(result)
        selected_ids.add(chunk_id)
        per_document[document_id] = per_document.get(document_id, 0) + 1
        if year:
            per_year[year] = per_year.get(year, 0) + 1
        return True

    # Guarantee at least one result for as many evidence dimensions as possible.
    for chunk_id in query_order:
        result = by_chunk.get(chunk_id)
        if result is not None:
            add(result, force=True)

    for result in ranked:
        add(result)
    for result in ranked:
        add(result, force=True)

    return selected, {
        chunk_id: tuple(dict.fromkeys(labels))
        for chunk_id, labels in dimensions.items()
    }


def retrieve_professional_evidence(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    question: str,
    mode: RetrievalMode,
    top_k: int,
    candidate_k: int | None,
    document_ids: list[uuid.UUID],
    document_types: list[DocumentType],
    source_kinds: list[ChunkSourceKind],
    rerank: bool,
    visible_chat_document_ids: list[uuid.UUID] | None = None,
    period_start_year: int | None = None,
    period_end_year: int | None = None,
) -> ProfessionalEvidenceBundle:
    started = time.perf_counter()
    analysis_queries = build_evidence_queries(question)
    per_query_results: list[tuple[EvidenceQuery, list[ScoredRetrievalResult]]] = []
    outcomes: list[RetrievalOutcome] = []

    per_query_top_k = max(3, min(8, top_k))
    per_query_candidate_k = max(
        candidate_k or settings.retrieval_default_candidate_k,
        per_query_top_k,
    )

    for analysis_query in analysis_queries:
        outcome = search_project(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            query=analysis_query.query,
            mode=mode,
            top_k=per_query_top_k,
            candidate_k=per_query_candidate_k,
            document_ids=document_ids,
            visible_chat_document_ids=visible_chat_document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
            rerank=rerank,
        )
        outcomes.append(outcome)
        per_query_results.append((analysis_query, outcome.results))

    selected, result_dimensions = _select_diverse_results(
        per_query_results,
        top_k=top_k,
    )

    if period_start_year is not None or period_end_year is not None:
        scoped: list[ScoredRetrievalResult] = []
        for result in selected:
            year = result.document_year
            if year is None:
                continue
            if period_start_year is not None and year < period_start_year:
                continue
            if period_end_year is not None and year > period_end_year:
                continue
            scoped.append(result)
        selected = scoped

    documents = tuple(
        dict.fromkeys(item.context.document.original_filename for item in selected)
    )
    years = tuple(
        sorted(
            {
                year
                for item in selected
                if (year := _result_year(item)) is not None
            }
        )
    )
    gaps = tuple(
        query.label
        for query, results in per_query_results
        if not results
    )

    first = outcomes[0]
    aggregate = RetrievalOutcome(
        project_id=project_id,
        mode=mode,
        top_k=top_k,
        candidate_k=per_query_candidate_k,
        vector_candidates=sum(item.vector_candidates for item in outcomes),
        lexical_candidates=sum(item.lexical_candidates for item in outcomes),
        fused_candidates=len(
            {
                result.context.chunk.id
                for _query, results in per_query_results
                for result in results
            }
        ),
        rerank_requested=rerank,
        rerank_applied=any(item.rerank_applied for item in outcomes),
        rerank_provider=next(
            (item.rerank_provider for item in outcomes if item.rerank_provider),
            None,
        ),
        rerank_model=next((item.rerank_model for item in outcomes if item.rerank_model), None),
        embedding_provider=first.embedding_provider,
        embedding_model=first.embedding_model,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 3),
        query_variants=tuple(
            dict.fromkeys(
                variant
                for item in outcomes
                for variant in item.query_variants
            )
        ),
        expanded_terms=tuple(
            dict.fromkeys(
                term
                for item in outcomes
                for term in item.expanded_terms
            )
        ),
        temporal_anchors=tuple(
            dict.fromkeys(
                anchor
                for item in outcomes
                for anchor in item.temporal_anchors
            )
        ),
        query_expansion_applied=any(item.query_expansion_applied for item in outcomes),
        diversity_applied=True,
        duplicates_removed=sum(item.duplicates_removed for item in outcomes),
        low_quality_filtered=sum(item.low_quality_filtered for item in outcomes),
        period_start=min(
            (item.period_start for item in outcomes if item.period_start is not None),
            default=None,
        ),
        period_end=max(
            (item.period_end for item in outcomes if item.period_end is not None),
            default=None,
        ),
        temporal_evolution_detected=any(item.temporal_evolution_detected for item in outcomes),
        status_distribution={
            status: sum(item.status_distribution.get(status, 0) for item in outcomes)
            for status in {
                key for item in outcomes for key in item.status_distribution
            }
        },
        results=selected,
    )
    return ProfessionalEvidenceBundle(
        outcome=aggregate,
        analysis_queries=analysis_queries,
        result_dimensions=result_dimensions,
        documents_covered=documents,
        years_covered=years,
        coverage_gaps=gaps,
    )
