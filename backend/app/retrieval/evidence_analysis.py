"""Deterministic evidence-quality analysis for enterprise retrieval.

This module deliberately avoids LLM calls. It enriches retrieved chunks with
business-oriented metadata that remains auditable: extractive summaries,
matched query terms, document year, evidence category, lifecycle signals,
noise estimation and a bounded relevance score.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from app.models.document import ChunkSourceKind
from app.repositories.retrieval_repository import ChunkContext

_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_WORD_RE = re.compile(r"[\w'-]+", flags=re.UNICODE)
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+|\n{2,}", flags=re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_MARKDOWN_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)+\s*\|?\s*$"
)

_STOPWORDS = {
    "a", "au", "aux", "avec", "ce", "ces", "dans", "de", "des", "du",
    "en", "et", "la", "le", "les", "ou", "pour", "que", "qui", "sur",
    "un", "une", "est", "sont", "reste", "restent", "quel", "quels",
    "quelle", "quelles", "the", "of", "and", "to", "in", "for", "with",
    "what", "which", "how",
}

_CATEGORY_TERMS: dict[str, tuple[str, ...]] = {
    "procurement": (
        "passation des marchés", "marché", "marchés", "procurement", "achat",
        "achats", "contrat", "contrats", "appel d'offres", "appel offre",
    ),
    "finance": (
        "budget", "budgétaire", "comptable", "financier", "financement",
        "décaissement", "coût", "trésorerie", "revenu", "recette",
        "financial", "financing", "disbursement", "disbursements",
        "disbursed", "undisbursed", "fiduciary", "expenditure",
        "loan", "credit", "treasury",
    ),
    "schedule": (
        "retard", "retardé", "retardée", "délai", "échéance", "jalon",
        "calendrier", "reporté", "reportée", "postponed", "overdue",
        "late", "delayed", "deadline", "milestone", "schedule",
        "implementation delay",
    ),
    "governance": (
        "gouvernance", "responsable", "responsabilité", "organigramme",
        "pilotage", "comité", "poste vacant", "non pourvu", "raci",
        "governance", "responsibility", "responsibilities", "responsible",
        "steering committee", "committee", "coordination",
        "institutional framework", "institutional arrangement",
        "implementation unit",
    ),
    "risk": (
        "risque", "risques", "incident", "anomalie", "critique",
        "substantiel", "blocage", "menace", "atténuation",
        "risk", "risks", "risk rating", "substantial", "critical",
        "mitigation", "mitigating",
    ),
    "scope_change": (
        "restructuration", "restructuré", "restructurée", "réallocation",
        "annulation", "annulé", "périmètre", "scope change", "cancelled",
        "restructured", "reallocation", "cancellation",
    ),
    "climate": (
        "climat", "climatique", "résilience", "environnement",
        "environnemental", "carbon", "adaptation", "climate",
        "environment", "environmental", "resilience",
    ),
    "objective": (
        "objectif", "cible", "indicateur", "résultat", "performance",
        "atteint", "réalisé", "baseline", "target", "achieved",
        "objective", "indicator", "result", "results", "achievement",
        "progress", "output", "outcome",
    ),
    "action": (
        "action", "recommandation", "mesure", "décision", "plan d'action",
        "preuve de clôture", "corrective", "remediation", "recommendation",
        "decision", "action plan", "corrective action",
    ),
}

_STATUS_TERMS: dict[str, tuple[str, ...]] = {
    "planned": (
        "prévu", "prévue", "cible", "objectif initial", "attendu",
        "expected", "planned", "baseline", "devrait", "sera",
    ),
    "achieved": (
        "achevé", "achevée", "atteint", "atteinte", "réalisé", "réalisée",
        "finalisé", "finalisée", "completed", "achieved", "opérationnel",
    ),
    "not_achieved": (
        "non atteint", "non atteinte", "pas atteint", "pas atteinte",
        "non réalisé", "non réalisée", "pas réalisé", "pas réalisée",
        "non achevé", "non achevée", "not achieved", "not completed",
    ),
    "ongoing": (
        "en cours", "in progress", "ongoing", "progression", "mise en œuvre",
        "déploiement",
    ),
    "not_yet_due": (
        "not yet due",
        "not-yet-due",
        "pas encore exigible",
        "non encore exigible",
        "pas encore du",
        "pas encore due",
    ),
    "delayed": (
        "retard", "retards", "retardé", "retardée", "delayed", "delays",
        "reporté", "reportée", "postponed", "overdue", "late",
    ),
    "cancelled": (
        "annulé", "annulée", "cancelled", "supprimé", "supprimée",
    ),
    "restructured": (
        "restructuration", "restructuré", "restructurée", "reallocation",
        "réallocation", "restructured",
    ),
    "risk": (
        "risque", "risques", "risk", "risks", "substantiel", "critique",
        "high risk", "incident",
    ),
}

_STATUS_LABELS = {
    "planned": "Prévu",
    "achieved": "Atteint",
    "not_achieved": "Non atteint",
    "ongoing": "En cours",
    "not_yet_due": "Pas encore exigible",
    "delayed": "Retardé",
    "cancelled": "Annulé",
    "restructured": "Restructuré",
    "risk": "Risque signalé",
}

_CATEGORY_LABELS = {
    "procurement": "Marchés et contrats",
    "finance": "Budget et finances",
    "schedule": "Délais et jalons",
    "governance": "Gouvernance",
    "risk": "Risques",
    "scope_change": "Périmètre et restructuration",
    "climate": "Climat et environnement",
    "objective": "Objectifs et résultats",
    "action": "Actions et décisions",
    "other": "Autre preuve",
}


@dataclass(frozen=True)
class EvidenceAnalysis:
    summary: str
    matched_terms: tuple[str, ...]
    category: str
    category_label: str
    status_signals: tuple[str, ...]
    status_labels: tuple[str, ...]
    document_year: int | None
    business_relevance: float
    noise_score: float


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(
        character for character in normalized if not unicodedata.combining(character)
    ).casefold()


def meaningful_terms(value: str, *, limit: int = 24) -> tuple[str, ...]:
    output: list[str] = []
    seen: set[str] = set()
    for token in _WORD_RE.findall(_fold(value)):
        token = token.strip("'-_")
        if len(token) < 2 or token in _STOPWORDS or token in seen:
            continue
        seen.add(token)
        output.append(token)
        if len(output) >= limit:
            break
    return tuple(output)


def _metadata_year(context: ChunkContext) -> int | None:
    metadata = context.version.extraction_metadata or {}
    candidates: list[object] = []
    for key in (
        "document_year", "year", "publication_year", "report_year",
        "document_date", "publication_date", "created", "creation_date",
    ):
        if key in metadata:
            candidates.append(metadata[key])
    for value in candidates:
        if isinstance(value, int) and 1900 <= value <= 2100:
            return value
        if isinstance(value, datetime):
            return value.year
        if isinstance(value, str):
            match = _YEAR_RE.search(value)
            if match:
                return int(match.group(0))
    return None


def infer_document_year(context: ChunkContext) -> int | None:
    """Infer a document year without using arbitrary dates from the chunk body.

    Priority is filename -> extraction metadata -> first-page/heading content.
    Regular chunk content is intentionally not used because it often contains
    historical dates unrelated to the document publication year.
    """

    years = [int(item) for item in _YEAR_RE.findall(context.document.original_filename)]
    if years:
        return years[-1]
    metadata_year = _metadata_year(context)
    if metadata_year is not None:
        return metadata_year
    if context.chunk.chunk_index <= 1 or context.chunk.page_number in {1, 2}:
        heading_material = " ".join(
            filter(None, (context.chunk.section_title, context.chunk.content[:500]))
        )
        heading_years = [int(item) for item in _YEAR_RE.findall(heading_material)]
        if heading_years:
            return heading_years[-1]
    return None


def _normalized_lines(value: str) -> list[str]:
    lines: list[str] = []
    for raw in value.replace("\u00a0", " ").splitlines():
        line = _WHITESPACE_RE.sub(" ", raw).strip()
        if not line or _MARKDOWN_SEPARATOR_RE.match(line):
            continue
        line = line.replace("\ufffd", "")
        line = re.sub(r"\|{3,}", " | ", line)
        line = _WHITESPACE_RE.sub(" ", line).strip(" |")
        if line:
            lines.append(line)
    return lines


def clean_evidence_text(value: str) -> str:
    lines = _normalized_lines(value)
    if not lines:
        return ""
    return "\n".join(lines)


def estimate_noise(value: str, *, source_kind: ChunkSourceKind) -> float:
    if not value.strip():
        return 1.0
    visible = [character for character in value if not character.isspace()]
    if not visible:
        return 1.0
    alpha = sum(character.isalpha() for character in visible) / len(visible)
    replacement = value.count("\ufffd") / max(1, len(value))
    pipe_ratio = value.count("|") / max(1, len(value))
    repeated = len(re.findall(r"(?:[-_=|.]\s*){8,}", value))
    very_short = len(_WHITESPACE_RE.sub(" ", value).strip()) < 45

    score = 0.0
    if alpha < 0.18:
        score += 0.55
    elif alpha < 0.32:
        score += 0.25
    score += min(0.25, replacement * 25)
    if source_kind != ChunkSourceKind.TABLE:
        score += min(0.18, pipe_ratio * 6)
    score += min(0.18, repeated * 0.06)
    if very_short:
        score += 0.12
    return round(min(1.0, score), 6)


def classify_evidence(value: str) -> str:
    normalized = _fold(value)
    scores = {
        category: sum(2 if " " in term and _fold(term) in normalized else 1
                      for term in terms if _fold(term) in normalized)
        for category, terms in _CATEGORY_TERMS.items()
    }
    best = max(scores, key=scores.get, default="other")
    return best if scores.get(best, 0) > 0 else "other"


_NEGATION_PREFIX_RE = re.compile(
    r"(?:^|\b)(?:not|no|without|non|pas|aucun|aucune|sans)\b"
    r"(?:\s+[\w'-]+){0,5}\s*$"
)


def _contains_non_negated_term(value: str, terms: tuple[str, ...]) -> bool:
    """Return True when a lifecycle term occurs outside a local negation.

    Status signals feed Agent direct-support gates, so false positives such as
    ``not delayed``, ``no risk`` or ``not achieved`` must not become positive
    business evidence. The check is intentionally local: a sentence may state
    that one item has no delay while another item is explicitly delayed.
    """

    for term in terms:
        folded_term = _fold(term).strip()
        if not folded_term:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(folded_term)}(?!\w)")
        for match in pattern.finditer(value):
            prefix = value[max(0, match.start() - 72) : match.start()]
            # Restrict the negation check to the current clause. This avoids a
            # negation at the start of a long sentence suppressing a later,
            # independently asserted status after punctuation/conjunctions.
            clause_prefix = re.split(r"[.;:!?]|\b(?:but|however|mais|pourtant)\b", prefix)[-1]
            if _NEGATION_PREFIX_RE.search(clause_prefix.strip()):
                continue
            return True
    return False


def detect_status_signals(value: str) -> tuple[str, ...]:
    normalized = _fold(value)
    signals: list[str] = []

    # Explicit negative-outcome phrases are useful business evidence but must
    # never simultaneously make the text look "achieved".
    if _contains_non_negated_term(normalized, _STATUS_TERMS["not_achieved"]):
        signals.append("not_achieved")

    for status, terms in _STATUS_TERMS.items():
        if status == "not_achieved":
            continue
        if _contains_non_negated_term(normalized, terms):
            signals.append(status)

    return tuple(signals)


def _sentence_candidates(value: str) -> list[str]:
    lines = _normalized_lines(value)
    candidates: list[str] = []
    for line in lines:
        # Tables are kept row-wise; prose is split into sentences.
        pieces = [item.strip() for item in _SENTENCE_RE.split(line) if item.strip()]
        candidates.extend(pieces or [line])
    return candidates


def extractive_summary(value: str, query: str, *, max_chars: int = 480) -> str:
    query_terms = set(meaningful_terms(query))
    candidates = _sentence_candidates(value)
    if not candidates:
        return ""

    def sentence_score(sentence: str) -> tuple[float, int]:
        folded = _fold(sentence)
        tokens = set(meaningful_terms(sentence, limit=80))
        overlap = len(tokens & query_terms)
        category_bonus = sum(
            1 for terms in _CATEGORY_TERMS.values() if any(_fold(term) in folded for term in terms)
        )
        status_bonus = sum(
            1 for terms in _STATUS_TERMS.values() if any(_fold(term) in folded for term in terms)
        )
        return (overlap * 3.0 + category_bonus * 0.35 + status_bonus * 0.6, -len(sentence))

    ranked = sorted(enumerate(candidates), key=lambda item: sentence_score(item[1]), reverse=True)
    selected_indexes: list[int] = []
    used = 0
    for index, sentence in ranked:
        if sentence_score(sentence)[0] <= 0 and selected_indexes:
            continue
        projected = used + len(sentence) + (1 if selected_indexes else 0)
        if selected_indexes and projected > max_chars:
            continue
        selected_indexes.append(index)
        used = projected
        if len(selected_indexes) >= 3 or used >= max_chars * 0.75:
            break
    if not selected_indexes:
        selected_indexes = [0]
    summary = " ".join(candidates[index] for index in sorted(selected_indexes))
    summary = _WHITESPACE_RE.sub(" ", summary).strip()
    return summary if len(summary) <= max_chars else summary[: max_chars - 1].rstrip() + "…"


def analyze_evidence(
    *,
    query: str,
    context: ChunkContext,
    fusion_score: float,
    rerank_score: float | None,
) -> EvidenceAnalysis:
    content = context.chunk.content
    normalized_content = _fold(content)
    terms = meaningful_terms(query)
    matched = tuple(term for term in terms if term in normalized_content)
    coverage = len(matched) / max(1, min(len(terms), 10))
    phrase = 1.0 if _fold(query) in normalized_content else 0.0
    category = classify_evidence(content)
    query_category = classify_evidence(query)
    category_alignment = 1.0 if query_category != "other" and query_category == category else 0.0
    provenance = 1.0 if (
        context.chunk.page_number is not None
        or context.chunk.sheet_name
        or context.chunk.section_title
    ) else 0.0
    noise = estimate_noise(content, source_kind=context.chunk.source_kind)
    base = rerank_score if rerank_score is not None else fusion_score
    relevance = (
        0.42 * max(0.0, min(1.0, base))
        + 0.37 * min(1.0, coverage)
        + 0.08 * phrase
        + 0.08 * category_alignment
        + 0.05 * provenance
        - 0.24 * noise
    )
    relevance = round(max(0.0, min(1.0, relevance)), 8)
    statuses = detect_status_signals(content)
    return EvidenceAnalysis(
        summary=extractive_summary(content, query),
        matched_terms=matched,
        category=category,
        category_label=_CATEGORY_LABELS[category],
        status_signals=statuses,
        status_labels=tuple(_STATUS_LABELS[item] for item in statuses),
        document_year=infer_document_year(context),
        business_relevance=relevance,
        noise_score=noise,
    )


def token_shingles(value: str, *, size: int = 3) -> set[tuple[str, ...]]:
    tokens = meaningful_terms(value, limit=300)
    if not tokens:
        return set()
    if len(tokens) < size:
        return {tuple(tokens)}
    return {tuple(tokens[index : index + size]) for index in range(len(tokens) - size + 1)}


def jaccard_similarity(left: Iterable[tuple[str, ...]], right: Iterable[tuple[str, ...]]) -> float:
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)
