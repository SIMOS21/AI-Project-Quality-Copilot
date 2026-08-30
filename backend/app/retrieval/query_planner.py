"""Deterministic multilingual query expansion for project knowledge retrieval."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[\w'-]+", flags=re.UNICODE)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_OR_RE = re.compile(r"\s+OR\s+", flags=re.IGNORECASE)

_STOPWORDS = {
    "a",
    "au",
    "aux",
    "avec",
    "ce",
    "ces",
    "dans",
    "de",
    "des",
    "du",
    "en",
    "et",
    "la",
    "le",
    "les",
    "ou",
    "pour",
    "que",
    "qui",
    "sur",
    "un",
    "une",
    "the",
    "of",
    "and",
    "to",
    "in",
    "for",
    "with",
}

# Keep this vocabulary compact and auditable. It deliberately covers common
# project-quality language rather than attempting open-ended query rewriting.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "action": ("mesure", "recommandation", "plan d'action", "décision", "corrective action"),
    "actions": ("mesures", "recommandations", "plan d'action", "décisions", "corrective actions"),
    "budget": (
        "budgétaire",
        "financier",
        "financement",
        "comptable",
        "trésorerie",
        "exécution budgétaire",
    ),
    "budgétaire": ("budget", "financier", "comptable", "système budgétaire", "exécution du budget"),
    "comptable": ("comptabilité", "financier", "système comptable", "reporting financier"),
    "climat": ("climatique", "résilience", "environnement", "plan d'action climat", "adaptation"),
    "climatique": ("climat", "résilience climatique", "environnement", "adaptation"),
    "crédit": ("cote de crédit", "notation de crédit", "credit rating"),
    "délai": ("retard", "échéance", "calendrier", "postponed", "overdue"),
    "délais": ("retards", "échéances", "calendrier", "postponed", "overdue"),
    "gouvernance": ("responsabilité", "pilotage", "organisation"),
    "marché": ("passation des marchés", "achats", "procurement", "contrat", "appel d'offres"),
    "marchés": (
        "passation des marchés",
        "achats",
        "procurement",
        "contrats",
        "gestion des contrats",
    ),
    "passation": ("passation des marchés", "procurement", "achats", "appel d'offres"),
    "module": ("composant", "fonctionnalité", "sous-système", "intégration"),
    "modules": ("composants", "fonctionnalités", "sous-systèmes", "intégration"),
    "incomplet": ("non finalisé", "partiel", "en cours", "non intégré", "manquant"),
    "incomplets": ("non finalisés", "partiels", "en cours", "non intégrés", "manquants"),
    "impact": ("conséquence", "effet", "risque", "incidence"),
    "impacts": ("conséquences", "effets", "risques", "incidences"),
    "organigramme": ("organisation", "structure", "postes"),
    "retard": ("retardé", "retardée", "délai", "échéance", "postponed", "overdue", "late"),
    "retards": ("retardés", "retardées", "délais", "échéances", "postponed", "overdue", "late"),
    "risque": ("incident", "anomalie", "menace", "blocage"),
    "risques": ("incidents", "anomalies", "menaces", "blocages"),
    "restructuration": (
        "réallocation",
        "annulation",
        "modification de périmètre",
        "révision de périmètre",
        "scope change",
    ),
    "responsable": ("propriétaire", "owner", "redevable", "raci"),
    "responsables": ("propriétaires", "owners", "redevables", "raci"),
    "vacant": ("vacance", "non pourvu", "poste vide"),
    "vacants": ("vacance", "non pourvus", "postes vides"),
}

_TEMPORAL_MARKERS = {
    "initial",
    "initiale",
    "évolution",
    "historique",
    "longitudinal",
    "compare",
    "comparaison",
    "actuel",
    "actuelle",
    "récent",
    "récente",
    "dernier",
    "dernière",
    "situation",
    "restructuration",
}


@dataclass(frozen=True)
class QueryPlan:
    original_query: str
    normalized_query: str
    variants: tuple[str, ...]
    expanded_terms: tuple[str, ...]
    temporal_anchors: tuple[str, ...]
    complex_query: bool
    temporal_query: bool


def _fold(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(character for character in normalized if not unicodedata.combining(character))


def _tokens(value: str) -> list[str]:
    return [token.casefold() for token in _TOKEN_RE.findall(value)]


def _unique(values: list[str], *, limit: int | None = None) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = " ".join(value.split()).strip()
        key = _fold(cleaned).casefold()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        output.append(cleaned)
        if limit is not None and len(output) >= limit:
            break
    return output


def _meaningful_tokens(query: str) -> list[str]:
    return [
        token
        for token in _tokens(query)
        if len(token) > 1 and token not in _STOPWORDS and token != "or"
    ]


def plan_query(query: str, *, max_variants: int = 6) -> QueryPlan:
    """Create bounded deterministic variants without calling an LLM."""

    original = " ".join(query.strip().split())
    normalized = _fold(original).casefold()
    meaningful = _meaningful_tokens(original)
    years = _unique(_YEAR_RE.findall(original))

    expanded: list[str] = []
    for token in meaningful:
        expanded.extend(_SYNONYMS.get(token, ()))
    expanded = _unique(expanded, limit=16)

    variants: list[str] = [original]
    or_parts = _unique(_OR_RE.split(original), limit=max_variants)
    if len(or_parts) > 1:
        variants.extend(or_parts)

    if meaningful:
        # Broad lexical recall: PostgreSQL websearch interprets explicit ORs,
        # avoiding the overly strict implicit AND of long enterprise queries.
        variants.append(" OR ".join(meaningful[:14]))

    if expanded:
        # Prioritize the auditable synonym variant before focused groups so it
        # remains present even when a long query reaches the variant limit.
        variants.append(" OR ".join([*meaningful[:8], *expanded[:10]]))

    if meaningful:
        # Short focused variants improve deterministic local embeddings and
        # retrieve facts whose terms are split across different chunks.
        for index in range(0, min(len(meaningful), 12), 3):
            group = meaningful[index : index + 3]
            if len(group) >= 2:
                variants.append(" ".join(group))

    temporal_words = {
        token for token in meaningful if _fold(token).casefold() in _TEMPORAL_MARKERS
    }
    temporal_query = len(years) >= 2 or bool(temporal_words)
    complex_query = (
        len(original) >= 180
        or len(meaningful) >= 12
        or original.count("\n") >= 2
        or len(or_parts) >= 4
        or temporal_query
    )

    return QueryPlan(
        original_query=original,
        normalized_query=normalized,
        variants=tuple(_unique(variants, limit=max_variants)),
        expanded_terms=tuple(expanded),
        temporal_anchors=tuple(years),
        complex_query=complex_query,
        temporal_query=temporal_query,
    )
