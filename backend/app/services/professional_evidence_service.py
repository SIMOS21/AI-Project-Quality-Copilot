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
from dataclasses import dataclass, replace

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.document import ChunkSourceKind, DocumentChunk, DocumentType
from app.models.user import User
from app.models.document import (
    Document,
    DocumentOrigin,
    DocumentVersion,
    ProcessingStatus,
)
from app.repositories.retrieval_repository import ChunkContext
from app.retrieval.evidence_analysis import infer_document_year
from app.schemas.retrieval import RetrievalMode
from app.services.retrieval_service import (
    RetrievalOutcome,
    ScoredRetrievalResult,
    search_project,
)

_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_WHITESPACE_RE = re.compile(r"\s+")

# A retrieval hit below this score is still useful for raw Search inspection,
# but it is too weak to count as professional evidence for an Agent mission.
# Keeping this threshold separate from finding confidence avoids conflating
# chunk ranking with confidence in a business conclusion.
PROFESSIONAL_EVIDENCE_MIN_RELEVANCE = 0.18
PROFESSIONAL_STATUS_EVIDENCE_MIN_RELEVANCE = 0.15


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


def _contains_any(value: str, markers: tuple[str, ...]) -> bool:
    return any(marker in value for marker in markers)


def _business_topics(normalized: str) -> set[str]:
    """Return explicit business topics present in the user's question.

    The professional retriever must not automatically broaden every temporal
    comparison into planning, scope, risk and performance. That behaviour is
    useful for a broad audit mission but adds unrelated evidence to focused
    questions such as a longitudinal comparison of fiduciary reporting.
    """

    topics: set[str] = set()
    if _contains_any(
        normalized,
        (
            "budget", "coût", "cout", "financ", "fiduc", "décaisse", "decaisse",
            "financial", "financial statement", "état financier", "etat financier",
            "igf", "tgr", "procurement", "achat public",
        ),
    ):
        topics.add("finance")

    # Financial execution is distinct from fiduciary reporting.
    # Disbursement questions must prioritize actual financial
    # performance, ratios and DLI/DLR evidence.
    if _contains_any(
        normalized,
        (
            "financial execution",
            "financial progress",
            "execution financière",
            "execution financiere",
            "décaissement",
            "decaissement",
            "décaisse",
            "decaisse",
            "disbursement",
            "disbursed",
            "undisbursed",
            "% disbursed",
            "dli",
            "dlr",
            "disbursement linked result",
            "disbursement-linked result",
        ),
    ):
        topics.add("finance_execution")
    if _contains_any(
        normalized,
        ("risque", "risk", "incident", "blocage", "anomal", "substantiel", "critical"),
    ):
        topics.add("risk")
    if _contains_any(
        normalized,
        (
            "retard", "delay", "delayed", "overdue", "late", "échéance", "echeance",
            "planning", "jalon", "calendrier", "soumission", "submit", "submission",
        ),
    ):
        topics.add("schedule")
    if _contains_any(
        normalized,
        ("restructuration", "réallocation", "reallocation", "scope", "périmètre", "perimetre", "annulation"),
    ):
        topics.add("scope")
    if _contains_any(
        normalized,
        ("gouvernance", "responsab", "pilotage", "organigramme", "governance", "committee"),
    ):
        topics.add("governance")
    if _contains_any(
        normalized,
        ("résultat", "resultat", "result", "results", "performance", "indicateur", "indicator", "atteint", "achieved", "achievement", "avancement"),
    ):
        topics.add("performance")
    return topics


def build_evidence_queries(question: str) -> tuple[EvidenceQuery, ...]:
    """Build a bounded, topic-aware and auditable business-analysis plan."""

    cleaned = _clean(question)
    normalized = cleaned.casefold()
    years = _years(cleaned)
    earliest = years[0] if years else ""
    latest = years[-1] if years else ""

    timeline_years = ""
    if len(years) >= 2:
        try:
            start_year = int(earliest)
            end_year = int(latest)
            if 0 <= end_year - start_year <= 8:
                timeline_years = " ".join(
                    str(year)
                    for year in range(start_year, end_year + 1)
                )
        except ValueError:
            timeline_years = ""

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
                "evolution",
                "longitudinal",
                "initial",
                "situation actuelle",
                "situation récente",
                "situation recente",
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
            "decision",
            "prioritaire",
            "plan",
            "corriger",
        )
    )
    topics = _business_topics(normalized)

    # A broad audit explicitly spans several business dimensions. Focused
    # temporal questions stay focused on their subject instead of receiving
    # unrelated scope/risk/performance evidence merely because dates appear.
    broad_audit = (
        len(topics - {"finance_execution"}) >= 3
        or _contains_any(
            normalized,
            (
                "audit longitudinal",
                "audit global",
                "analyse globale",
                "analyse complète",
                "analyse complete",
            ),
        )
    )

    if temporal and (broad_audit or not topics):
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
                    "retard échéance jalon blocage reporté reportée "
                    "postponed delayed overdue late délai action",
                ),
                EvidenceQuery(
                    "scope_changes",
                    "Changements de périmètre",
                    "restructuration réallocation annulation modification de périmètre "
                    "scope change indicateur",
                ),
                EvidenceQuery(
                    "risk_evolution",
                    "Évolution des risques",
                    "risque critique substantiel évolution mise en œuvre "
                    "gouvernance capacité responsabilité",
                ),
            ]
        )
        # Broad executive/audit requests still need explicit coverage for
        # business topics that are not represented by the generic temporal
        # dimensions above. In particular, fiduciary/financial evidence was
        # previously left to the main-question query and could disappear from
        # the bounded evidence set. Keep one dedicated finance dimension when
        # the user explicitly asks for it.
        if "finance_execution" in topics:
            queries.append(
                EvidenceQuery(
                    "finance_execution",
                    "Exécution financière et décaissements",
                    _clean(
                        f"Data on Financial Performance Disbursements by loan "
                        f"Disbursed Undisbursed percent disbursed financial progress "
                        f"DLI DLR Disbursement Linked Results {earliest} {latest}"
                    ),
                )
            )
        if "finance" in topics and "finance_execution" not in topics:
            queries.append(
                EvidenceQuery(
                    "finance_fiduciary",
                    "Aspects financiers et fiduciaires",
                    _clean(
                        f"financial statements fiduciary reporting budget execution "
                        f"IGF TGR audit submission delayed current {latest}"
                    ),
                )
            )
    elif temporal:
        # Topic-aware longitudinal decomposition. Each query remains close to
        # the user's business subject while still covering baseline/current
        # evidence across the requested years.
        if "finance_execution" in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "finance_execution_baseline",
                        "Exécution financière initiale",
                        _clean(
                            f"Data on Financial Performance Disbursements by loan "
                            f"Disbursed Undisbursed percent disbursed loan financial "
                            f"performance baseline initial {earliest}"
                        ),
                    ),
                    EvidenceQuery(
                        "finance_execution_current",
                        "Exécution financière récente",
                        _clean(
                            f"Data on Financial Performance Disbursements by loan "
                            f"Disbursed Undisbursed percent disbursed loan financial "
                            f"performance current recent {latest}"
                        ),
                    ),
                    EvidenceQuery(
                        "finance_execution_timeline",
                        "Trajectoire des décaissements",
                        _clean(
                            f"Data on Financial Performance Disbursements by loan "
                            f"Disbursed Undisbursed percent disbursed financial performance "
                            f"{timeline_years or (earliest + ' ' + latest)}"
                        ),
                    ),
                    EvidenceQuery(
                        "finance_dli_dlr",
                        "DLI/DLR et décaissements liés aux résultats",
                        _clean(
                            "DLI DLR Disbursement Linked Indicator "
                            "Disbursement Linked Result verified verification "
                            "disbursement request amount results achieved"
                        ),
                    ),
                ]
            )
        if "finance" in topics and "finance_execution" not in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "finance_baseline",
                        "Situation financière / fiduciaire initiale",
                        _clean(
                            f"financial statements fiduciary reporting budget execution "
                            f"IGF TGR reporting arrangements baseline initial {earliest}"
                        ),
                    ),
                    EvidenceQuery(
                        "finance_current",
                        "Situation financière / fiduciaire récente",
                        _clean(
                            f"financial statements fiduciary reports submission status "
                            f"IGF TGR current recent {latest}"
                        ),
                    ),
                ]
            )
            if "schedule" in topics or _contains_any(
                normalized,
                ("soumission", "submission", "submit", "on time", "timely"),
            ):
                queries.append(
                    EvidenceQuery(
                        "finance_reporting_schedule",
                        "Délais de reporting fiduciaire",
                        "fiduciary reports financial statements submit submission timely "
                        "on time semi-annually delayed IGF TGR",
                    )
                )
        if "risk" in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "risk_baseline",
                        "Risques initiaux",
                        _clean(f"risks initial baseline rating mitigation {earliest}"),
                    ),
                    EvidenceQuery(
                        "risk_current",
                        "Risques récents",
                        _clean(f"risks current recent rating mitigation status {latest}"),
                    ),
                ]
            )
        if "schedule" in topics and "finance" not in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "schedule_baseline",
                        "Planning initial",
                        _clean(f"planning milestones deadlines schedule initial {earliest}"),
                    ),
                    EvidenceQuery(
                        "schedule_current",
                        "Planning récent et retards",
                        _clean(f"planning milestones delayed overdue late current {latest}"),
                    ),
                ]
            )
        if "scope" in topics:
            queries.append(
                EvidenceQuery(
                    "scope_changes",
                    "Changements de périmètre",
                    "restructuration réallocation annulation modification de périmètre scope change",
                )
            )
        if "governance" in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "governance_baseline",
                        "Gouvernance initiale",
                        _clean(f"governance responsibilities committee initial {earliest}"),
                    ),
                    EvidenceQuery(
                        "governance_current",
                        "Gouvernance récente",
                        _clean(f"governance responsibilities committee current {latest}"),
                    ),
                ]
            )
        if "performance" in topics:
            queries.extend(
                [
                    EvidenceQuery(
                        "performance_baseline",
                        "Cibles et référence initiale",
                        _clean(f"indicators targets baseline expected results {earliest}"),
                    ),
                    EvidenceQuery(
                        "performance_current",
                        "Résultats récents",
                        _clean(f"indicators achieved actual results current {latest}"),
                    ),
                ]
            )
    else:
        if "risk" in topics:
            queries.append(
                EvidenceQuery(
                    "risks",
                    "Risques et incidents",
                    "risque incident anomalie blocage impact probabilité mesure atténuation",
                )
            )
        if "finance_execution" in topics:
            queries.append(
                EvidenceQuery(
                    "finance_execution",
                    "Exécution financière et décaissements",
                    "Data on Financial Performance Disbursements by loan Disbursed "
                    "Undisbursed percent disbursed DLI DLR Disbursement Linked Results",
                )
            )
        if "finance" in topics and "finance_execution" not in topics:
            queries.append(
                EvidenceQuery(
                    "finance",
                    "Budget et finances",
                    "budget coût financement décaissement financial statements fiduciary reporting IGF TGR",
                )
            )
        if "governance" in topics:
            queries.append(
                EvidenceQuery(
                    "governance",
                    "Gouvernance et responsabilités",
                    "gouvernance responsabilité propriétaire organigramme comité pilotage poste vacant",
                )
            )
        if "schedule" in topics:
            queries.append(
                EvidenceQuery(
                    "schedule",
                    "Planning et échéances",
                    "retard délai échéance jalon calendrier reporté reportée postponed delayed overdue late",
                )
            )

    if decision:
        queries.append(
            EvidenceQuery(
                "actions",
                "Actions, décisions et contrôles",
                "action corrective recommandation responsable échéance décision contrôle preuve clôture",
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


def _filter_professional_results(
    results: list[ScoredRetrievalResult],
    *,
    period_start_year: int | None,
    period_end_year: int | None,
    min_relevance: float = PROFESSIONAL_EVIDENCE_MIN_RELEVANCE,
) -> list[ScoredRetrievalResult]:
    """Keep only evidence credible enough and inside the requested period.

    The temporal scope is applied *before* diversity selection so out-of-period
    hits cannot consume the bounded top-k budget. A weak retrieval hit is not
    treated as evidence coverage merely because the search engine returned it.
    """

    filtered: list[ScoredRetrievalResult] = []
    strong_status_signals = {
        "achieved",
        "not_achieved",
        "ongoing",
        "delayed",
        "cancelled",
        "restructured",
        "risk",
    }

    for result in results:
        if result.business_relevance < min_relevance:
            statuses = {
                str(item)
                for item in (getattr(result, "status_signals", ()) or ())
            }
            # A narrowly lower floor is allowed only for explicit lifecycle
            # evidence (delay, restructuring, achievement, risk, etc.). This
            # preserves longitudinal coverage without admitting weak generic
            # semantic matches into professional findings.
            if (
                result.business_relevance
                < PROFESSIONAL_STATUS_EVIDENCE_MIN_RELEVANCE
                or not (statuses & strong_status_signals)
            ):
                continue
        year = result.document_year
        if period_start_year is not None:
            if year is None or year < period_start_year:
                continue
        if period_end_year is not None:
            if year is None or year > period_end_year:
                continue
        filtered.append(result)
    return filtered



def _financial_numeric_row(content: str) -> bool:
    """Detect a value row belonging to a loan-disbursement table."""

    folded = content.casefold()
    tokens = folded.replace("\n", " ").split()

    numeric_tokens = sum(
        1
        for token in tokens
        if any(char.isdigit() for char in token)
    )

    return (
        numeric_tokens >= 5
        and "%" in folded
        and (
            "effective" in folded
            or "ibrd" in folded
            or "loan" in folded
        )
    )


def _financial_table_anchor(content: str) -> bool:
    folded = content.casefold()

    return any(
        marker in folded
        for marker in (
            "disbursements (by loan)",
            "disbursements by loan",
            "data on financial performance",
            "disbursed undisbursed",
            "% disbursed",
        )
    )


def _expand_financial_table_neighbors(
    db: Session,
    results: list[ScoredRetrievalResult],
) -> list[ScoredRetrievalResult]:
    """Recover numeric rows from fragmented financial tables.

    A retrieved result may be anywhere in an ISR document. For every
    represented document/version, inspect its chunks and recover numeric
    disbursement rows only when a nearby preceding chunk identifies the
    financial-disbursement table.
    """

    expanded = list(results)
    seen_ids = {
        result.context.chunk.id
        for result in results
    }

    # One representative retrieval result per document/version is enough
    # to reconstruct the fragmented financial table from that document.
    representatives: dict[
        tuple[uuid.UUID, uuid.UUID], ScoredRetrievalResult
    ] = {}

    for result in results:
        chunk = result.context.chunk
        key = (
            chunk.document_id,
            chunk.document_version_id,
        )
        representatives.setdefault(key, result)

    for (
        document_id,
        document_version_id,
    ), representative in representatives.items():

        chunks = db.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.project_id
                == representative.context.chunk.project_id,
                DocumentChunk.document_id == document_id,
                DocumentChunk.document_version_id
                == document_version_id,
            )
            .order_by(DocumentChunk.chunk_index)
        ).scalars().all()

        if not chunks:
            continue

        by_index = {
            chunk.chunk_index: chunk
            for chunk in chunks
        }

        for candidate in chunks:
            content = candidate.content or ""

            if not _financial_numeric_row(content):
                continue

            # The numeric row is accepted only if one of the preceding
            # chunks belongs to the "Data on Financial Performance /
            # Disbursements (by loan)" table. This prevents unrelated
            # percentage-heavy result tables from being injected.
            preceding = [
                by_index[index]
                for index in range(
                    max(0, candidate.chunk_index - 6),
                    candidate.chunk_index,
                )
                if index in by_index
            ]

            if not any(
                _financial_table_anchor(chunk.content or "")
                for chunk in preceding
            ):
                continue

            if candidate.id in seen_ids:
                continue

            candidate_context = type(representative.context)(
                chunk=candidate,
                document=representative.context.document,
                version=representative.context.version,
            )

            reporting_year = representative.document_year

            summary = (
                "Numeric row from the adjacent "
                "'Disbursements (by loan)' table. "
                "Column order: Original, Revised, Cancelled, "
                "Disbursed, Undisbursed, % Disbursed."
            )

            if reporting_year is not None:
                summary = (
                    f"Financial snapshot for reporting year "
                    f"{reporting_year}. "
                    + summary
                )

            expanded_result = replace(
                representative,
                context=candidate_context,
                business_relevance=max(
                    representative.business_relevance,
                    1.0,
                ),
                evidence_summary=summary,
                matched_terms=tuple(
                    dict.fromkeys(
                        (
                            *representative.matched_terms,
                            "financial performance",
                            "disbursements by loan",
                            "disbursed",
                            "undisbursed",
                            "% disbursed",
                        )
                    )
                ),
            )

            expanded.append(expanded_result)
            seen_ids.add(candidate.id)

    return expanded



def _filename_date_key(filename: str) -> tuple[int, int, int]:
    """Return the latest YYYY-MM-DD-like date encoded in a filename."""

    matches = re.findall(
        r"((?:19|20)\d{2})[-_](\d{2})[-_](\d{2})",
        filename,
    )

    if not matches:
        years = _years(filename)
        if years:
            return (int(years[-1]), 0, 0)
        return (0, 0, 0)

    year, month, day = matches[-1]
    return (int(year), int(month), int(day))


def _inject_annual_financial_snapshots(
    db: Session,
    *,
    project_id: uuid.UUID,
    question: str,
    results: list[ScoredRetrievalResult],
    document_ids: list[uuid.UUID],
    visible_chat_document_ids: list[uuid.UUID] | None,
    document_types: list[DocumentType],
    source_kinds: list[ChunkSourceKind],
) -> list[ScoredRetrievalResult]:
    """Inject the latest factual loan-disbursement row for each requested year.

    This solves fragmented PDF tables where:
      chunk N   = "Disbursements (by loan)"
      chunk N+1 = table header
      chunk N+2 = actual numeric values

    The numeric chunk itself remains the cited evidence.
    """

    if not results:
        return results

    explicit_years = [int(value) for value in _years(question)]

    if len(explicit_years) < 2:
        return results

    start_year = explicit_years[0]
    end_year = explicit_years[-1]

    if start_year > end_year or end_year - start_year > 8:
        return results

    requested_years = set(range(start_year, end_year + 1))

    statement = (
        select(DocumentChunk, Document, DocumentVersion)
        .join(
            Document,
            Document.id == DocumentChunk.document_id,
        )
        .join(
            DocumentVersion,
            DocumentVersion.id
            == DocumentChunk.document_version_id,
        )
        .where(
            DocumentChunk.project_id == project_id,
            Document.project_id == project_id,
            Document.is_active.is_(True),
            DocumentVersion.document_id == Document.id,
            DocumentVersion.processing_status
            == ProcessingStatus.PROCESSED,
            DocumentVersion.version_number
            == Document.current_version,
        )
    )

    if document_ids:
        statement = statement.where(
            Document.id.in_(document_ids)
        )

    if visible_chat_document_ids is not None:
        visibility = (
            Document.origin == DocumentOrigin.PROJECT_UPLOAD
        )

        if visible_chat_document_ids:
            visibility = or_(
                visibility,
                Document.id.in_(visible_chat_document_ids),
            )

        statement = statement.where(visibility)

    if document_types:
        statement = statement.where(
            Document.document_type.in_(document_types)
        )

    if source_kinds:
        statement = statement.where(
            DocumentChunk.source_kind.in_(source_kinds)
        )

    rows = db.execute(
        statement.order_by(
            Document.id,
            DocumentVersion.id,
            DocumentChunk.chunk_index,
        )
    ).all()

    grouped: dict[
        tuple[uuid.UUID, uuid.UUID],
        list[tuple[DocumentChunk, Document, DocumentVersion]],
    ] = {}

    for chunk, document, version in rows:
        grouped.setdefault(
            (document.id, version.id),
            [],
        ).append((chunk, document, version))

    best_by_year: dict[
        int,
        tuple[
            tuple[int, int, int],
            ChunkContext,
        ],
    ] = {}

    for grouped_rows in grouped.values():
        by_index = {
            chunk.chunk_index: (chunk, document, version)
            for chunk, document, version in grouped_rows
        }

        for chunk, document, version in grouped_rows:
            if not _financial_numeric_row(chunk.content or ""):
                continue

            preceding_contents = []

            for index in range(
                max(0, chunk.chunk_index - 6),
                chunk.chunk_index,
            ):
                previous = by_index.get(index)

                if previous is not None:
                    preceding_contents.append(
                        previous[0].content or ""
                    )

            if not any(
                _financial_table_anchor(content)
                for content in preceding_contents
            ):
                continue

            context = ChunkContext(
                chunk=chunk,
                document=document,
                version=version,
            )

            year = infer_document_year(context)

            if year is None or year not in requested_years:
                continue

            date_key = _filename_date_key(
                document.original_filename
            )

            existing = best_by_year.get(year)

            if existing is None or date_key > existing[0]:
                best_by_year[year] = (
                    date_key,
                    context,
                )

    if not best_by_year:
        return results

    template = results[0]

    injected: list[ScoredRetrievalResult] = []

    for year in sorted(best_by_year):
        _date_key, context = best_by_year[year]

        injected.append(
            replace(
                template,
                context=context,
                vector_similarity=None,
                lexical_score=None,
                fusion_score=0.0,
                rerank_score=None,
                business_relevance=1.0,
                evidence_summary=(
                    f"Verified financial snapshot for reporting "
                    f"year {year}. Numeric row from the adjacent "
                    f"'Disbursements (by loan)' table. "
                    f"Column order: Original, Revised, Cancelled, "
                    f"Disbursed, Undisbursed, % Disbursed."
                ),
                matched_terms=(
                    "financial performance",
                    "disbursements by loan",
                    "disbursed",
                    "undisbursed",
                    "% disbursed",
                ),
                status_signals=(),
                status_labels=(),
                document_year=year,
                noise_score=0.0,
            )
        )

    injected_ids = {
        result.context.chunk.id
        for result in injected
    }

    return injected + [
        result
        for result in results
        if result.context.chunk.id not in injected_ids
    ]


def _select_diverse_results(
    per_query_results: list[tuple[EvidenceQuery, list[ScoredRetrievalResult]]],
    *,
    top_k: int,
) -> tuple[list[ScoredRetrievalResult], dict[uuid.UUID, tuple[str, ...]]]:
    by_chunk: dict[uuid.UUID, ScoredRetrievalResult] = {}
    dimensions: dict[uuid.UUID, list[str]] = {}
    query_order: list[uuid.UUID] = []
    requested_timeline_years: list[str] = []
    timeline_results_by_year: dict[
        str, list[ScoredRetrievalResult]
    ] = {}

    for query, results in per_query_results:
        # finance_execution_timeline carries the complete requested temporal
        # interval (for example 2022 2023 2024 2025). Preserve it so the
        # bounded evidence bundle cannot collapse onto only recent reports.
        if query.key == "finance_execution_timeline":
            timeline_years = _years(query.query)

            if len(timeline_years) >= 2:
                try:
                    start_year = int(timeline_years[0])
                    end_year = int(timeline_years[-1])

                    if 0 <= end_year - start_year <= 8:
                        requested_timeline_years = [
                            str(year)
                            for year in range(
                                start_year,
                                end_year + 1,
                            )
                        ]
                except ValueError:
                    requested_timeline_years = timeline_years

            for timeline_result in results:
                timeline_year = _result_year(timeline_result)
                if timeline_year:
                    timeline_results_by_year.setdefault(
                        timeline_year, []
                    ).append(timeline_result)

        for result in results:
            chunk_id = result.context.chunk.id
            dimensions.setdefault(chunk_id, []).append(query.label)

            existing = by_chunk.get(chunk_id)
            existing_score = (
                existing.business_relevance
                if existing is not None
                else -1.0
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

    def add(
        result: ScoredRetrievalResult,
        *,
        force: bool = False,
    ) -> bool:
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

        per_document[document_id] = (
            per_document.get(document_id, 0) + 1
        )

        if year:
            per_year[year] = per_year.get(year, 0) + 1

        return True

    def finance_timeline_signal(
        result: ScoredRetrievalResult,
    ) -> tuple[float, float, int]:
        """Prefer substantive financial evidence over headings."""

        content = result.context.chunk.content.casefold()
        signal = 0.0

        if "disbursements (by loan)" in content:
            signal += 120.0

        if "disbursement by loan" in content:
            signal += 100.0

        if "disbursed" in content:
            signal += 35.0

        if "undisbursed" in content:
            signal += 30.0

        if "percent disbursed" in content:
            signal += 35.0

        if "financial performance" in content:
            signal += 15.0

        has_digit = any(char.isdigit() for char in content)

        numeric_token_count = sum(
            1
            for token in content.replace("\n", " ").split()
            if any(char.isdigit() for char in token)
        )

        if has_digit and "%" in content:
            signal += 30.0

        # A real value row from a loan-disbursement table must beat
        # a short title/header such as "Disbursements (by loan)".
        if (
            numeric_token_count >= 5
            and "%" in content
            and (
                "effective" in content
                or "ibrd" in content
                or "loan" in content
            )
        ):
            signal += 180.0

        money_markers = (
            "million",
            "millions",
            "usd",
            "eur",
            "mad",
            "us$",
            "\u20ac",
        )

        if has_digit and any(
            marker in content
            for marker in money_markers
        ):
            signal += 20.0

        source_kind = getattr(
            result.context.chunk.source_kind,
            "value",
            str(result.context.chunk.source_kind),
        )

        if source_kind == "table":
            signal += 50.0

        content_length = len(content.strip())

        if content_length < 120:
            signal -= 80.0
        elif content_length < 250:
            signal -= 20.0

        return (
            signal,
            result.business_relevance,
            content_length,
        )

    # --------------------------------------------------------
    # 1. Temporal coverage has priority for longitudinal
    #    financial execution questions.
    #
    # Prefer candidates produced specifically by the
    # finance_execution_timeline query. Only fall back to the
    # global annual candidates if that query returned none.
    # --------------------------------------------------------
    for requested_year in requested_timeline_years:
        candidates = list(
            timeline_results_by_year.get(requested_year, [])
        )

        if not candidates:
            candidates = [
                result
                for result in ranked
                if _result_year(result) == requested_year
            ]

        candidates.sort(
            key=finance_timeline_signal,
            reverse=True,
        )

        if candidates:
            add(candidates[0], force=True)

    # --------------------------------------------------------
    # 2. Then guarantee evidence-dimension coverage.
    # --------------------------------------------------------
    for chunk_id in query_order:
        result = by_chunk.get(chunk_id)

        if result is not None:
            add(result, force=True)

    # --------------------------------------------------------
    # 3. Fill remaining capacity by professional relevance,
    #    respecting normal diversity constraints.
    # --------------------------------------------------------
    for result in ranked:
        add(result)

    # Last bounded pass if constraints prevented top_k fill.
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
        effective_query_top_k = (
            max(per_query_top_k, 16)
            if analysis_query.key == "finance_execution_timeline"
            else per_query_top_k
        )

        outcome = search_project(
            db,
            settings=settings,
            actor=actor,
            project_id=project_id,
            query=analysis_query.query,
            mode=mode,
            top_k=effective_query_top_k,
            candidate_k=max(
                per_query_candidate_k,
                effective_query_top_k,
            ),
            document_ids=document_ids,
            visible_chat_document_ids=visible_chat_document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
            rerank=rerank,
        )
        outcomes.append(outcome)
        credible_results = _filter_professional_results(
            outcome.results,
            period_start_year=period_start_year,
            period_end_year=period_end_year,
        )

        if analysis_query.key == "finance_execution_timeline":
            credible_results = _expand_financial_table_neighbors(
                db,
                credible_results,
            )

            credible_results = _inject_annual_financial_snapshots(
                db,
                project_id=project_id,
                question=question,
                results=credible_results,
                document_ids=document_ids,
                visible_chat_document_ids=visible_chat_document_ids,
                document_types=document_types,
                source_kinds=source_kinds,
            )

        per_query_results.append(
            (analysis_query, credible_results)
        )

    selected, result_dimensions = _select_diverse_results(
        per_query_results,
        top_k=top_k,
    )

    # Final deterministic reservation for longitudinal financial analysis.
    # Semantic/rerank selection remains responsible for the general evidence
    # bundle, but verified annual "Disbursements (by loan)" rows must not be
    # displaced by narrative chunks from the same reporting year.
    timeline_query = next(
        (
            item
            for item in analysis_queries
            if item.key == "finance_execution_timeline"
        ),
        None,
    )

    if timeline_query is not None and selected:
        expanded_selected = _inject_annual_financial_snapshots(
            db,
            project_id=project_id,
            question=question,
            results=selected,
            document_ids=document_ids,
            visible_chat_document_ids=visible_chat_document_ids,
            document_types=document_types,
            source_kinds=source_kinds,
        )

        explicit_years = [
            int(value)
            for value in _years(question)
        ]

        requested_years: list[int] = []

        if len(explicit_years) >= 2:
            start_year = explicit_years[0]
            end_year = explicit_years[-1]

            if 0 <= end_year - start_year <= 8:
                requested_years = list(
                    range(start_year, end_year + 1)
                )

        annual_snapshots: list[
            ScoredRetrievalResult
        ] = []

        for requested_year in requested_years:
            candidates = [
                result
                for result in expanded_selected
                if (
                    result.document_year == requested_year
                    and _financial_numeric_row(
                        result.context.chunk.content or ""
                    )
                )
            ]

            candidates.sort(
                key=lambda result: (
                    _filename_date_key(
                        result.context.document.original_filename
                    ),
                    result.business_relevance,
                ),
                reverse=True,
            )

            if candidates:
                annual_snapshots.append(
                    candidates[0]
                )

        if annual_snapshots:
            snapshot_ids = {
                result.context.chunk.id
                for result in annual_snapshots
            }

            remainder = [
                result
                for result in selected
                if result.context.chunk.id
                not in snapshot_ids
            ]

            selected = (
                annual_snapshots + remainder
            )[:top_k]

            mutable_dimensions = {
                chunk_id: list(labels)
                for chunk_id, labels
                in result_dimensions.items()
            }

            for snapshot in annual_snapshots:
                labels = mutable_dimensions.setdefault(
                    snapshot.context.chunk.id,
                    [],
                )

                if timeline_query.label not in labels:
                    labels.append(
                        timeline_query.label
                    )

            result_dimensions = {
                chunk_id: tuple(
                    dict.fromkeys(labels)
                )
                for chunk_id, labels
                in mutable_dimensions.items()
            }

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
        embedding_query_strategy=(
            "lexical_prf"
            if any(
                item.embedding_query_fallback_applied
                for item in outcomes
            )
            else first.embedding_query_strategy
        ),
        embedding_query_fallback_applied=any(
            item.embedding_query_fallback_applied
            for item in outcomes
        ),
        elapsed_ms=round(
            (time.perf_counter() - started) * 1000,
            3,
        ),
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
        low_quality_filtered=(
            sum(item.low_quality_filtered for item in outcomes)
            + sum(
                1
                for outcome in outcomes
                for result in outcome.results
                if result.business_relevance < PROFESSIONAL_EVIDENCE_MIN_RELEVANCE
            )
        ),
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
