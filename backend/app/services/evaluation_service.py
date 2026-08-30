"""Reproducible retrieval benchmark, LLM observability, and quality intelligence."""

from __future__ import annotations

import json
import math
import statistics
import uuid
from pathlib import Path
from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.embeddings.base import EmbeddingProviderError
from app.models.agent import (
    AgentFinding,
    AgentRun,
    AgentRunStatus,
    AgentSeverity,
)
from app.models.chat import ChatCitation, ChatMessage, ChatMessageRole
from app.models.data_quality import (
    DataQualityFinding,
    DataQualityFindingStatus,
    DataQualityRun,
    DataQualityRunStatus,
)
from app.models.document import Document, DocumentChunk
from app.models.evaluation import EvaluationRun, EvaluationRunStatus
from app.models.llm_telemetry import LLMCallEvent
from app.models.user import User
from app.repositories.evaluation_repository import EvaluationRepository
from app.reranking.base import RerankerError
from app.reranking.factory import reranker_is_configured
from app.schemas.evaluation import EvaluationCaseRequest, EvaluationRunRequest
from app.schemas.retrieval import RetrievalMode
from app.services.project_service import ProjectNotFoundError, get_project
from app.services.retrieval_service import RetrievalServiceError, search_project


class EvaluationServiceError(Exception):
    code = "EVALUATION_FAILED"
    safe_message = "The evaluation could not be completed."


class EvaluationSuiteEmptyError(EvaluationServiceError):
    code = "EVALUATION_SUITE_EMPTY"
    safe_message = (
        "No evidence-anchored evaluation cases are available. Complete an Agent mission "
        "or submit manual benchmark cases first."
    )


class EvaluationRunNotFoundError(EvaluationServiceError):
    code = "EVALUATION_RUN_NOT_FOUND"
    safe_message = "Evaluation run not found."


_STRATEGIES: tuple[tuple[str, str, RetrievalMode, bool], ...] = (
    ("lexical", "Lexical FTS", RetrievalMode.LEXICAL, False),
    ("vector", "Vector pgvector", RetrievalMode.VECTOR, False),
    ("hybrid", "Hybrid RRF", RetrievalMode.HYBRID, False),
    ("hybrid_rerank", "Hybrid + reranking", RetrievalMode.HYBRID, True),
)

_SEVERITY_PENALTY: dict[AgentSeverity, float] = {
    AgentSeverity.INFO: 5.0,
    AgentSeverity.LOW: 15.0,
    AgentSeverity.MEDIUM: 35.0,
    AgentSeverity.HIGH: 60.0,
    AgentSeverity.CRITICAL: 85.0,
}

_BUSINESS_DIMENSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "governance": ("Gouvernance", ("governance",)),
    "planning": ("Planning", ("planning", "schedule")),
    "risks": ("Risques", ("risk", "risks")),
    "finance": ("Budget & finances", ("finance", "budget")),
    "scope": ("Périmètre & changements", ("scope", "scope_change")),
    "performance": ("Résultats", ("performance", "achievement")),
}

_GOLD_SUITE_PATH = Path(__file__).resolve().parents[1] / "evaluation_suites" / "pacc_p149995_gold_v1.json"


def _load_gold_suite_definition() -> dict[str, Any]:
    return json.loads(_GOLD_SUITE_PATH.read_text(encoding="utf-8"))


def _normalise_filename(value: str) -> str:
    return value.strip().casefold()


def _resolve_pacc_gold_cases(db: Session, project_id: uuid.UUID) -> list[EvaluationCaseRequest]:
    definition = _load_gold_suite_definition()
    documents = list(
        db.execute(
            select(Document).where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
            )
        ).scalars()
    )
    by_filename = {_normalise_filename(document.original_filename): document for document in documents}
    expected_names = {
        _normalise_filename(name)
        for item in definition.get("cases", [])
        for name in item.get("expected_filenames", [])
    }
    matched_expected = expected_names.intersection(by_filename)
    if not expected_names or len(matched_expected) != len(expected_names):
        return []

    matched_documents = [by_filename[name] for name in matched_expected]
    document_ids = [document.id for document in matched_documents]
    chunks = list(
        db.execute(
            select(DocumentChunk).where(
                DocumentChunk.project_id == project_id,
                DocumentChunk.document_id.in_(document_ids),
            )
        ).scalars()
    ) if document_ids else []
    chunks_by_document: dict[uuid.UUID, list[DocumentChunk]] = defaultdict(list)
    for chunk in chunks:
        chunks_by_document[chunk.document_id].append(chunk)

    cases: list[EvaluationCaseRequest] = []
    for item in definition.get("cases", []):
        answerable = bool(item.get("answerable", True))
        expected_filenames = [str(name) for name in item.get("expected_filenames", [])]
        relevant_documents = [
            by_filename[_normalise_filename(name)]
            for name in expected_filenames
            if _normalise_filename(name) in by_filename
        ]
        if answerable and not relevant_documents:
            continue

        anchor_terms = [str(term).casefold().strip() for term in item.get("anchor_terms", []) if str(term).strip()]
        chunk_candidates: list[tuple[int, int, uuid.UUID, DocumentChunk]] = []
        for document in relevant_documents:
            best_for_document: list[tuple[int, int, uuid.UUID, DocumentChunk]] = []
            for chunk in chunks_by_document.get(document.id, []):
                content = (chunk.content or "").casefold()
                score = sum(1 for term in anchor_terms if term in content)
                if score > 0:
                    best_for_document.append((score, -int(chunk.chunk_index), document.id, chunk))
            best_for_document.sort(key=lambda row: (row[0], row[1]), reverse=True)
            if best_for_document:
                chunk_candidates.append(best_for_document[0])
        chunk_candidates.sort(key=lambda row: (row[0], row[1]), reverse=True)
        relevant_chunk_ids = [row[3].id for row in chunk_candidates[:4]]

        cases.append(
            EvaluationCaseRequest(
                id=str(item["id"]),
                query=str(item["query"]),
                relevant_document_ids=[document.id for document in relevant_documents],
                relevant_chunk_ids=relevant_chunk_ids,
                source_label=f"Gold PACC v1 / {item.get('category', 'general')}",
                category=str(item.get("category") or "general"),
                difficulty=item.get("difficulty"),
                answerable=answerable,
                expected_filenames=expected_filenames,
            )
        )
    return cases


def _round_pct(value: float | None) -> float | None:
    return None if value is None else round(max(0.0, min(100.0, value)), 2)


def _percentage(numerator: int, denominator: int) -> float | None:
    return None if denominator <= 0 else round((numerator / denominator) * 100, 2)


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(float(ordered[index]), 3)


def _status_for_score(score: float | None) -> str:
    if score is None:
        return "not_assessed"
    if score >= 80:
        return "good"
    if score >= 55:
        return "watch"
    return "critical"


def _latest_quality_run(db: Session, project_id: uuid.UUID) -> DataQualityRun | None:
    return db.execute(
        select(DataQualityRun)
        .where(
            DataQualityRun.project_id == project_id,
            DataQualityRun.status == DataQualityRunStatus.COMPLETED,
        )
        .order_by(DataQualityRun.completed_at.desc(), DataQualityRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _latest_agent_run(db: Session, project_id: uuid.UUID) -> AgentRun | None:
    return db.execute(
        select(AgentRun)
        .where(
            AgentRun.project_id == project_id,
            AgentRun.status == AgentRunStatus.COMPLETED,
        )
        .order_by(AgentRun.completed_at.desc(), AgentRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _document_evidence_fallback_cases(
    db: Session,
    project_id: uuid.UUID,
) -> list[EvaluationCaseRequest]:
    """
    Last-resort retrieval benchmark for projects whose Agent mission
    completed successfully but legitimately published zero findings.

    Cases remain grounded in active project documents. This is a
    document-level regression/smoke suite, not a Gold benchmark.
    """
    documents = list(
        db.execute(
            select(Document)
            .where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
            )
            .order_by(
                Document.original_filename.asc(),
                Document.id.asc(),
            )
        ).scalars()
    )

    if not documents:
        return []

    stopwords = {
        "avec", "dans", "pour", "plus", "cette", "comme", "sans",
        "entre", "ainsi", "sont", "?tre", "etre", "leur", "leurs",
        "des", "les", "une", "aux", "sur", "par", "que", "qui",
        "the", "and", "for", "with", "from", "this", "that",
        "into", "are", "was", "were", "have", "has", "project",
        "program", "programme", "document", "page",
    }

    cases: list[EvaluationCaseRequest] = []

    for document in documents[:20]:
        chunks = list(
            db.execute(
                select(DocumentChunk)
                .where(
                    DocumentChunk.project_id == project_id,
                    DocumentChunk.document_id == document.id,
                )
                .order_by(DocumentChunk.chunk_index.asc())
                .limit(20)
            ).scalars()
        )

        usable_chunks = [
            chunk
            for chunk in chunks
            if (chunk.content or "").strip()
        ]

        if not usable_chunks:
            continue

        # Among the first chunks, favour the richest textual passage
        # instead of blindly using a cover/title chunk.
        anchor_chunk = max(
            usable_chunks,
            key=lambda chunk: len((chunk.content or "").strip()),
        )

        content = " ".join(
            (anchor_chunk.content or "").split()
        )

        keywords: list[str] = []

        for raw_word in content.split():
            word = raw_word.strip(
                ".,;:!?()[]{}<>\"'??????/-_"
            ).casefold()

            if (
                len(word) < 4
                or word in stopwords
                or word.isdigit()
            ):
                continue

            if word not in keywords:
                keywords.append(word)

            if len(keywords) >= 10:
                break

        filename_topic = Path(
            document.original_filename
        ).stem.replace("_", " ").replace("-", " ").strip()

        if keywords:
            query = (
                f"{filename_topic}: "
                + " ".join(keywords)
            )
        else:
            query = filename_topic

        if not query.strip():
            continue

        cases.append(
            EvaluationCaseRequest(
                id=f"document-{len(cases) + 1:02d}",
                query=query[:1_000],
                relevant_document_ids=[document.id],
                relevant_chunk_ids=[],
                source_label=(
                    "Document evidence fallback / "
                    f"{document.original_filename}"
                ),
                category="document_evidence",
                difficulty="medium",
                answerable=True,
                expected_filenames=[
                    document.original_filename
                ],
            )
        )

    return cases


def _bootstrap_cases(
    db: Session,
    project_id: uuid.UUID,
) -> list[EvaluationCaseRequest]:
    """
    Prefer evidence-backed Agent findings.

    If recent completed Agent runs contain no publishable findings,
    use the latest older run with evidence.

    If the project legitimately has zero Agent findings, fall back to
    document-grounded benchmark cases instead of rejecting the run.
    """
    runs = list(
        db.execute(
            select(AgentRun)
            .where(
                AgentRun.project_id == project_id,
                AgentRun.status == AgentRunStatus.COMPLETED,
            )
            .order_by(
                AgentRun.completed_at.desc(),
                AgentRun.created_at.desc(),
            )
            .limit(20)
        ).scalars()
    )

    for run in runs:
        findings = list(
            db.execute(
                select(AgentFinding)
                .where(
                    AgentFinding.run_id == run.id,
                    AgentFinding.project_id == project_id,
                )
                .order_by(
                    AgentFinding.created_at.asc(),
                    AgentFinding.id.asc(),
                )
                .limit(20)
            ).scalars()
        )

        if not findings:
            continue

        cases: list[EvaluationCaseRequest] = []

        for index, finding in enumerate(findings, start=1):
            chunk_ids: list[uuid.UUID] = []
            document_ids: list[uuid.UUID] = []

            for evidence in finding.evidence or []:
                try:
                    if evidence.get("chunk_id"):
                        chunk_ids.append(
                            uuid.UUID(
                                str(evidence["chunk_id"])
                            )
                        )

                    if evidence.get("document_id"):
                        document_ids.append(
                            uuid.UUID(
                                str(evidence["document_id"])
                            )
                        )

                except (
                    TypeError,
                    ValueError,
                    AttributeError,
                ):
                    continue

            chunk_ids = list(dict.fromkeys(chunk_ids))
            document_ids = list(dict.fromkeys(document_ids))

            # Recover the owning document when evidence contains
            # a chunk anchor but no explicit document id.
            if chunk_ids and not document_ids:
                document_ids = list(
                    dict.fromkeys(
                        db.execute(
                            select(
                                DocumentChunk.document_id
                            ).where(
                                DocumentChunk.project_id
                                == project_id,
                                DocumentChunk.id.in_(
                                    chunk_ids
                                ),
                            )
                        ).scalars()
                    )
                )

            if not document_ids:
                continue

            gap = str(
                (finding.analysis or {}).get("gap")
                or ""
            ).strip()

            query = finding.title.strip()

            if gap:
                query = f"{query}. {gap}"

            cases.append(
                EvaluationCaseRequest(
                    id=f"agent-{index:02d}",
                    query=query[:2_000],
                    relevant_document_ids=
                        document_ids[:30],
                    relevant_chunk_ids=[],
                    source_label=(
                        f"Agent {run.id} / "
                        f"{finding.category}"
                    ),
                    category=str(
                        finding.category or "agent"
                    ),
                    difficulty="medium",
                    answerable=True,
                    expected_filenames=[],
                )
            )

        if cases:
            return cases

    # Important:
    # zero findings can be a valid Agent outcome.
    # It must not make retrieval evaluation impossible.
    return _document_evidence_fallback_cases(
        db,
        project_id,
    )


def _grade_result(result: Any, case: EvaluationCaseRequest) -> int:
    """Return binary relevance using one explicit evaluation unit.

    When chunk anchors exist, only exact chunk matches are relevant. Otherwise relevance
    falls back to the curated document set. This avoids mixing chunk and document units
    inside the same Precision/Recall/nDCG computation.
    """
    if not case.answerable:
        return 0
    if case.relevant_chunk_ids:
        return 1 if result.context.chunk.id in set(case.relevant_chunk_ids) else 0
    return 1 if result.context.document.id in set(case.relevant_document_ids) else 0


def _case_metrics(results: list[Any], case: EvaluationCaseRequest) -> dict[str, float]:
    if not case.answerable:
        raise ValueError("No-answer controls are not scored with retrieval relevance metrics.")

    grades = [_grade_result(result, case) for result in results]
    relevant_at_5 = sum(grades[:5])

    if case.relevant_chunk_ids:
        gold_ids = set(case.relevant_chunk_ids)
        found_5 = {result.context.chunk.id for result in results[:5] if result.context.chunk.id in gold_ids}
        found_10 = {result.context.chunk.id for result in results[:10] if result.context.chunk.id in gold_ids}
    else:
        gold_ids = set(case.relevant_document_ids)
        found_5 = {result.context.document.id for result in results[:5] if result.context.document.id in gold_ids}
        found_10 = {result.context.document.id for result in results[:10] if result.context.document.id in gold_ids}

    recall_5 = len(found_5) / len(gold_ids) if gold_ids else 0.0
    recall_10 = len(found_10) / len(gold_ids) if gold_ids else 0.0

    first_rank = next((index for index, grade in enumerate(grades, start=1) if grade > 0), None)
    mrr = 1.0 / first_rank if first_rank else 0.0

    dcg = sum(grade / math.log2(index + 2) for index, grade in enumerate(grades[:10]))
    ideal_count = min(len(gold_ids), 10)
    idcg = sum(1.0 / math.log2(index + 2) for index in range(ideal_count))
    ndcg = dcg / idcg if idcg > 0 else 0.0

    return {
        "precision_at_5": relevant_at_5 / 5.0,
        "recall_at_5": recall_5,
        "recall_at_10": recall_10,
        "mrr": mrr,
        "ndcg_at_10": min(1.0, ndcg),
        "hit_at_10": 1.0 if any(grade > 0 for grade in grades[:10]) else 0.0,
    }


def _apply_strategy_recommendation(metrics: list[dict[str, Any]]) -> None:
    """Attach a transparent benchmark score and one recommended strategy in place."""
    available = [item for item in metrics if item.get("available")]
    for item in available:
        quality_score = (
            0.30 * float(item.get("ndcg_at_10") or 0.0)
            + 0.25 * float(item.get("mrr") or 0.0)
            + 0.20 * float(item.get("recall_at_10") or 0.0)
            + 0.15 * float(item.get("precision_at_5") or 0.0)
            + 0.10 * float(item.get("hit_rate_at_10") or 0.0)
        )
        item["benchmark_score"] = round(quality_score, 2)
        item["recommended"] = False
        item["recommendation_reasons"] = []
    if not available:
        return

    ranked = sorted(
        available,
        key=lambda item: (
            -(float(item.get("benchmark_score") or 0.0)),
            float(item.get("avg_latency_ms") or float("inf")),
        ),
    )
    winner = ranked[0]
    # A zero-signal benchmark has no defensible winner.  Do not label the
    # fastest zero-score strategy as recommended merely because latency is the
    # tie-breaker.
    if float(winner.get("benchmark_score") or 0.0) <= 0.0:
        return

    top_values = {
        "nDCG@10": winner.get("ndcg_at_10"),
        "MRR": winner.get("mrr"),
        "Recall@10": winner.get("recall_at_10"),
        "Precision@5": winner.get("precision_at_5"),
        "Hit@10": winner.get("hit_rate_at_10"),
    }
    reasons = [
        f"Score composite: {winner['benchmark_score']:.1f}/100",
        "Qualité: 30% nDCG@10 + 25% MRR + 20% Recall@10 + 15% Precision@5 + 10% Hit@10.",
    ]
    best_metric = max(
        ((name, float(value)) for name, value in top_values.items() if value is not None),
        key=lambda pair: pair[1],
        default=None,
    )
    if best_metric is not None:
        reasons.append(f"Point fort: {best_metric[0]} = {best_metric[1]:.1f}%.")
    if winner.get("avg_latency_ms") is not None:
        reasons.append(f"Latence moyenne: {float(winner['avg_latency_ms']):.0f} ms; utilisée seulement pour départager des scores proches.")
    winner["recommended"] = True
    winner["recommendation_reasons"] = reasons


def _benchmark_retrieval(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    cases: list[EvaluationCaseRequest],
    top_k: int,
    candidate_k: int,
    include_rerank: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    strategy_acc: dict[str, dict[str, Any]] = {}
    details = [
        {
            "id": case.id,
            "query": case.query,
            "source_label": case.source_label,
            "category": case.category,
            "difficulty": case.difficulty,
            "answerable": case.answerable,
            "expected_filenames": list(case.expected_filenames),
            "relevance_unit": "chunk" if case.relevant_chunk_ids else ("document" if case.answerable else "no_answer"),
            "relevant_document_ids": [str(value) for value in case.relevant_document_ids],
            "relevant_chunk_ids": [str(value) for value in case.relevant_chunk_ids],
            "strategies": {},
        }
        for case in cases
    ]

    for strategy, label, mode, rerank in _STRATEGIES:
        if rerank and not include_rerank:
            strategy_acc[strategy] = {
                "strategy": strategy,
                "label": label,
                "available": False,
                "note": "Reranking disabled for this evaluation run.",
                "case_count": 0,
            }
            continue

        effective_settings = settings
        if rerank and not reranker_is_configured(settings):
            effective_settings = settings.model_copy(
                update={"rerank_provider": "local_overlap", "rerank_model": "local-overlap-v1"}
            )

        rows: list[dict[str, float]] = []
        latencies: list[float] = []
        documents_covered: list[float] = []
        rerank_provider: str | None = None
        rerank_model: str | None = None
        unavailable_note: str | None = None

        for case_index, case in enumerate(cases):
            if not case.answerable:
                details[case_index]["strategies"][strategy] = {
                    "excluded_from_retrieval_metrics": True,
                    "reason": "No-answer control reserved for answerability/factuality review.",
                }
                continue
            try:
                outcome = search_project(
                    db,
                    settings=effective_settings,
                    actor=actor,
                    project_id=project_id,
                    query=case.query,
                    mode=mode,
                    top_k=top_k,
                    candidate_k=candidate_k,
                    document_ids=[],
                    document_types=[],
                    source_kinds=[],
                    rerank=rerank,
                )
            except (RetrievalServiceError, EmbeddingProviderError, RerankerError) as exc:
                unavailable_note = getattr(exc, "safe_message", str(exc))
                break

            metric = _case_metrics(outcome.results, case)
            rows.append(metric)
            latencies.append(outcome.elapsed_ms)
            documents_covered.append(float(len({item.context.document.id for item in outcome.results})))
            rerank_provider = outcome.rerank_provider
            rerank_model = outcome.rerank_model
            details[case_index]["strategies"][strategy] = {
                **{key: round(value * 100, 2) for key, value in metric.items() if key != "hit_at_10"},
                "hit_at_10": bool(metric["hit_at_10"]),
                "elapsed_ms": outcome.elapsed_ms,
                "top_results": [
                    {
                        "rank": rank,
                        "chunk_id": str(item.context.chunk.id),
                        "document_id": str(item.context.document.id),
                        "filename": item.context.document.original_filename,
                        "page_number": item.context.chunk.page_number,
                        "relevance_grade": _grade_result(item, case),
                    }
                    for rank, item in enumerate(outcome.results[:10], start=1)
                ],
            }

        if unavailable_note is not None:
            strategy_acc[strategy] = {
                "strategy": strategy,
                "label": label,
                "available": False,
                "note": unavailable_note,
                "case_count": len(rows),
            }
            continue

        def avg(key: str) -> float | None:
            return None if not rows else round(statistics.fmean(row[key] for row in rows) * 100, 2)

        strategy_acc[strategy] = {
            "strategy": strategy,
            "label": label,
            "available": True,
            "note": (
                "Deterministic local-overlap reranker used as a reproducible baseline."
                if rerank and rerank_provider == "local_overlap"
                else None
            ),
            "case_count": len(rows),
            "precision_at_5": avg("precision_at_5"),
            "recall_at_5": avg("recall_at_5"),
            "recall_at_10": avg("recall_at_10"),
            "mrr": avg("mrr"),
            "ndcg_at_10": avg("ndcg_at_10"),
            "hit_rate_at_10": avg("hit_at_10"),
            "avg_latency_ms": round(statistics.fmean(latencies), 3) if latencies else None,
            "p95_latency_ms": _p95(latencies),
            "avg_documents_covered": round(statistics.fmean(documents_covered), 2) if documents_covered else None,
            "rerank_provider": rerank_provider,
            "rerank_model": rerank_model,
        }

    metrics = [strategy_acc[key] for key, *_ in _STRATEGIES]
    _apply_strategy_recommendation(metrics)
    return metrics, details


def _llm_metrics(db: Session, *, settings: Settings, project_id: uuid.UUID, window_days: int) -> dict[str, Any]:
    since = utcnow() - timedelta(days=window_days)
    messages = list(
        db.execute(
            select(ChatMessage).where(
                ChatMessage.project_id == project_id,
                ChatMessage.role == ChatMessageRole.ASSISTANT,
                ChatMessage.created_at >= since,
            )
        ).scalars()
    )
    message_ids = [message.id for message in messages]
    citations = list(
        db.execute(select(ChatCitation).where(ChatCitation.message_id.in_(message_ids))).scalars()
    ) if message_ids else []
    citations_by_message: dict[uuid.UUID, int] = defaultdict(int)
    for citation in citations:
        citations_by_message[citation.message_id] += 1

    grounded = sum(1 for message in messages if message.grounded is True)
    ungrounded = sum(1 for message in messages if message.grounded is False)
    with_citations = sum(1 for message in messages if citations_by_message.get(message.id, 0) > 0)
    citation_integrity = _percentage(sum(1 for citation in citations if citation.chunk_id is not None), len(citations))

    events = list(
        db.execute(
            select(LLMCallEvent).where(
                LLMCallEvent.project_id == project_id,
                LLMCallEvent.created_at >= since,
            )
        ).scalars()
    )
    # Chat telemetry persists statuses such as completed, ungrounded and
    # cache_hit; only failed represents an unsuccessful generation/provider
    # event.  "succeeded" is not a persisted status in this release.
    successful = [event for event in events if event.status != "failed"]
    latencies = [float(event.latency_ms) for event in successful if event.latency_ms is not None]
    total_tokens = sum(event.total_tokens or 0 for event in events)
    provider_models = sorted({f"{event.provider} / {event.model}" for event in events})
    input_price = settings.evaluation_llm_input_cost_per_million
    output_price = settings.evaluation_llm_output_cost_per_million
    if input_price is not None and output_price is not None:
        estimated_cost = round(
            sum(((event.prompt_tokens or 0) / 1_000_000) * input_price + ((event.completion_tokens or 0) / 1_000_000) * output_price for event in events),
            6,
        )
        cost_methodology = "Configured USD per-million-token rates applied to persisted prompt/completion telemetry."
    else:
        estimated_cost = None
        cost_methodology = "Not configured. Set EVALUATION_LLM_INPUT_COST_PER_MILLION and EVALUATION_LLM_OUTPUT_COST_PER_MILLION to estimate spend."

    return {
        "window_days": window_days,
        "assistant_messages": len(messages),
        "messages_with_citations": with_citations,
        "grounded_messages": grounded,
        "ungrounded_messages": ungrounded,
        "grounded_rate_pct": _percentage(grounded, grounded + ungrounded),
        "citation_coverage_pct": _percentage(with_citations, len(messages)),
        "citation_integrity_pct": citation_integrity,
        "hallucination_proxy_pct": _percentage(ungrounded, grounded + ungrounded),
        "llm_calls": len(events),
        "successful_calls": len(successful),
        "avg_latency_ms": round(statistics.fmean(latencies), 3) if latencies else None,
        "p95_latency_ms": _p95(latencies),
        "total_tokens": total_tokens,
        "avg_tokens_per_call": round(total_tokens / len(events), 2) if events else None,
        "cache_hit_rate_pct": _percentage(sum(1 for event in events if event.cache_hit), len(events)),
        "fallback_rate_pct": _percentage(sum(1 for event in events if event.fallback_used), len(events)),
        "citation_repair_rate_pct": _percentage(sum(1 for event in events if event.citation_repaired), len(events)),
        "provider_models": provider_models,
        "estimated_cost_usd": estimated_cost,
        "cost_methodology": cost_methodology,
        "methodology_note": (
            "Groundedness and hallucination are operational proxies derived from the existing citation validator; "
            "they are not a human factuality judgment. Citation integrity measures citations whose chunk still exists."
        ),
    }


def _documentary_score(findings: list[DataQualityFinding]) -> tuple[float | None, list[str]]:
    document_findings = [finding for finding in findings if finding.document_id is not None]
    if not document_findings:
        return None, []
    points: list[float] = []
    drivers: list[str] = []
    for finding in document_findings:
        if finding.status == DataQualityFindingStatus.PASSED:
            point = 100.0
        elif finding.status == DataQualityFindingStatus.WARNING:
            point = 65.0
        else:
            severity = str(finding.severity.value)
            point = {"critical": 0.0, "high": 15.0, "medium": 30.0, "low": 45.0, "info": 55.0}.get(severity, 30.0)
            if len(drivers) < 4:
                drivers.append(finding.message[:180])
        points.append(point)
    return round(statistics.fmean(points), 2), drivers


def build_quality_intelligence(db: Session, *, actor: User, project_id: uuid.UUID) -> dict[str, Any]:
    get_project(db, actor=actor, project_id=project_id)
    now = utcnow()
    quality_run = _latest_quality_run(db, project_id)
    agent_run = _latest_agent_run(db, project_id)

    quality_findings = list(
        db.execute(select(DataQualityFinding).where(DataQualityFinding.run_id == quality_run.id)).scalars()
    ) if quality_run else []
    documentary_score, documentary_drivers = _documentary_score(quality_findings)

    agent_findings = list(
        db.execute(select(AgentFinding).where(AgentFinding.run_id == agent_run.id)).scalars()
    ) if agent_run else []

    grouped: dict[str, list[AgentFinding]] = defaultdict(list)
    for finding in agent_findings:
        grouped[finding.category.casefold()].append(finding)

    dimensions: list[dict[str, Any]] = []
    technical_score = float(quality_run.technical_score) if quality_run and quality_run.technical_score is not None else None
    dimensions.append({
        "key": "technical",
        "label": "Technique",
        "score": technical_score,
        "status": _status_for_score(technical_score),
        "evidence_count": len(quality_findings),
        "explanation": "Score déterministe du pipeline d'ingestion, traitement et fiabilité technique.",
        "drivers": [finding.message[:180] for finding in quality_findings if finding.status != DataQualityFindingStatus.PASSED][:4],
    })
    dimensions.append({
        "key": "documentary",
        "label": "Documentaire",
        "score": documentary_score,
        "status": _status_for_score(documentary_score),
        "evidence_count": sum(1 for finding in quality_findings if finding.document_id is not None),
        "explanation": "Synthèse des contrôles portant directement sur les documents actifs et leurs versions.",
        "drivers": documentary_drivers,
    })

    business_scores: list[float] = []
    for key, (label, aliases) in _BUSINESS_DIMENSIONS.items():
        relevant = [finding for category, items in grouped.items() if category in aliases for finding in items]
        if not relevant:
            score = None
            explanation = "Non évalué : aucun constat Agent sourcé n'est disponible pour cette dimension."
            drivers: list[str] = []
            evidence_count = 0
        else:
            penalties = [_SEVERITY_PENALTY[finding.severity] for finding in relevant]
            score = round(max(0.0, 100.0 - statistics.fmean(penalties)), 2)
            business_scores.append(score)
            evidence_count = sum(len(finding.evidence or []) for finding in relevant)
            drivers = [finding.title for finding in relevant[:4]]
            explanation = "Score explicable dérivé de la sévérité des constats Agent et uniquement lorsque des preuves existent."
        dimensions.append({
            "key": key,
            "label": label,
            "score": score,
            "status": _status_for_score(score),
            "evidence_count": evidence_count,
            "explanation": explanation,
            "drivers": drivers,
        })

    business_score = round(statistics.fmean(business_scores), 2) if business_scores else None
    if technical_score is not None and documentary_score is not None and business_score is not None:
        decision_readiness = round(technical_score * 0.30 + documentary_score * 0.25 + business_score * 0.45, 2)
    elif technical_score is not None and documentary_score is not None:
        decision_readiness = round(technical_score * 0.55 + documentary_score * 0.45, 2)
    else:
        # Preserve legitimate 0/100 scores. Boolean ``or`` would incorrectly
        # treat a real zero as missing and could surface another component (or
        # None) instead.
        decision_readiness = next(
            (score for score in (technical_score, documentary_score, business_score) if score is not None),
            None,
        )

    return {
        "technical_score": _round_pct(technical_score),
        "documentary_score": _round_pct(documentary_score),
        "business_score": _round_pct(business_score),
        "decision_readiness_score": _round_pct(decision_readiness),
        "latest_quality_run_id": str(quality_run.id) if quality_run else None,
        "latest_agent_run_id": str(agent_run.id) if agent_run else None,
        "assessed_at": now.isoformat(),
        "dimensions": dimensions,
        "methodology": [
            "Technique: score déterministe existant de Data Quality; aucune métrique LLM n'est injectée.",
            "Documentaire: agrégation des contrôles appliqués aux documents et versions du dernier snapshot.",
            "Métier: uniquement les dimensions couvertes par des constats Agent sourcés; absence de constat = non évalué, jamais 100/100.",
            "Decision readiness: 30% technique, 25% documentaire, 45% métier lorsqu'ils sont tous disponibles.",
        ],
    }


def run_evaluation(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    request: EvaluationRunRequest,
) -> EvaluationRun:
    get_project(db, actor=actor, project_id=project_id)
    cases = list(request.cases)
    suite_source = "manual"
    resolved_suite_kind = "manual"

    if not cases and request.suite_kind in {"auto", "gold"}:
        gold_cases = _resolve_pacc_gold_cases(db, project_id)
        if gold_cases:
            cases = gold_cases
            suite_source = "pacc_gold_v1"
            resolved_suite_kind = "gold"
        elif request.suite_kind == "gold":
            raise EvaluationSuiteEmptyError(
                "The PACC gold suite requires every reference document declared by the Gold suite."
            )

    if not cases and request.bootstrap_from_latest_agent and request.suite_kind in {"auto", "regression", "smoke"}:
        cases = _bootstrap_cases(db, project_id)

        is_document_fallback = bool(
            cases
            and cases[0].source_label.startswith(
                "Document evidence fallback"
            )
        )

        if request.suite_kind == "smoke":
            cases = cases[:5]
            suite_source = (
                "document_evidence_smoke"
                if is_document_fallback
                else "agent_evidence_smoke"
            )
            resolved_suite_kind = "smoke"
        else:
            suite_source = (
                "document_evidence_regression"
                if is_document_fallback
                else "agent_evidence_regression"
            )
            resolved_suite_kind = "regression"

    if not cases:
        raise EvaluationSuiteEmptyError()

    started = utcnow()
    run = EvaluationRun(
        project_id=project_id,
        initiated_by=actor.id,
        status=EvaluationRunStatus.COMPLETED,
        suite_name=request.suite_name,
        suite_source=suite_source,
        case_count=len(cases),
        configuration={
            "top_k": request.top_k,
            "candidate_k": request.candidate_k,
            "include_rerank": request.include_rerank,
            "llm_window_days": request.llm_window_days,
            "suite_kind": resolved_suite_kind,
            "gold_suite_id": request.gold_suite_id if resolved_suite_kind == "gold" else None,
            "answerable_cases": sum(1 for case in cases if case.answerable),
            "no_answer_cases": sum(1 for case in cases if not case.answerable),
            "metric_definition_version": (
                  "007K.3-document-relevance-v1"
                  if suite_source.startswith("document_evidence_")
                  else (
                      "007K.2-agent-document-relevance-v1"
                      if suite_source.startswith("agent_evidence_")
                      else "007K.1-binary-relevance-v1"
                  )
              ),
            "embedding_provider": settings.embedding_provider,
            "embedding_model": settings.embedding_model,
            "rrf_k": settings.retrieval_rrf_k,
        },
        started_at=started,
    )
    repo = EvaluationRepository(db)
    try:
        retrieval_metrics, case_details = _benchmark_retrieval(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            cases=cases,
            top_k=request.top_k,
            candidate_k=request.candidate_k,
            include_rerank=request.include_rerank,
        )
        run.cases = case_details
        run.retrieval_metrics = retrieval_metrics
        run.llm_metrics = _llm_metrics(db, settings=settings, project_id=project_id, window_days=request.llm_window_days)
        run.quality_intelligence = build_quality_intelligence(db, actor=actor, project_id=project_id)
        run.completed_at = utcnow()
        repo.add(run)
        db.commit()
        db.refresh(run)
        return run
    except (ProjectNotFoundError, EvaluationServiceError):
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise EvaluationServiceError() from exc


def latest_evaluation(db: Session, *, actor: User, project_id: uuid.UUID) -> EvaluationRun:
    get_project(db, actor=actor, project_id=project_id)
    run = EvaluationRepository(db).latest(project_id=project_id)
    if run is None:
        raise EvaluationRunNotFoundError()
    return run


def get_evaluation(db: Session, *, actor: User, project_id: uuid.UUID, run_id: uuid.UUID) -> EvaluationRun:
    get_project(db, actor=actor, project_id=project_id)
    run = EvaluationRepository(db).get(project_id=project_id, run_id=run_id)
    if run is None:
        raise EvaluationRunNotFoundError()
    return run


def delete_evaluation(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
) -> None:
    """Soft-delete an evaluation run while preserving its persisted data."""

    get_project(db, actor=actor, project_id=project_id)

    repo = EvaluationRepository(db)
    run = repo.get(project_id=project_id, run_id=run_id)

    if run is None:
        raise EvaluationRunNotFoundError()

    try:
        configuration = dict(run.configuration or {})
        configuration["deleted_at"] = utcnow().isoformat()
        configuration["deleted_by"] = str(actor.id)
        configuration["delete_mode"] = "soft_delete"

        run.configuration = configuration
        run.status = EvaluationRunStatus.DELETED

        db.add(run)
        db.commit()

    except Exception:
        db.rollback()
        raise


def list_evaluations(
    db: Session, *, actor: User, project_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[EvaluationRun], int]:
    get_project(db, actor=actor, project_id=project_id)
    return EvaluationRepository(db).list(project_id=project_id, page=page, page_size=page_size)
