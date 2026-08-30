"""Regression tests for Task 008 evidence-to-finding confidence hardening."""

from types import SimpleNamespace
import uuid

from app.services.agent_service import (
    AGENT_ACTION_MIN_CONFIDENCE,
    AGENT_FINDING_MIN_CONFIDENCE,
    _category_has_direct_support,
    _finding_confidence,
)
from app.services.professional_evidence_service import (
    PROFESSIONAL_EVIDENCE_MIN_RELEVANCE,
    _filter_professional_results,
)


def _citation(
    score: float,
    *,
    document: str,
    year: int,
    statuses: list[str] | None = None,
    matched_terms: list[str] | None = None,
    summary: str = "",
) -> dict:
    return {
        "score": score,
        "document_id": document,
        "year": year,
        "status_signals": statuses or [],
        "matched_terms": matched_terms or [],
        "summary": summary,
        "quote": summary,
    }


def _result(score: float, year: int | None):
    return SimpleNamespace(
        business_relevance=score,
        document_year=year,
        context=SimpleNamespace(
            chunk=SimpleNamespace(id=uuid.uuid4()),
            document=SimpleNamespace(id=uuid.uuid4()),
        ),
    )


def test_single_weak_chunk_is_not_promoted_to_a_finding() -> None:
    confidence, components = _finding_confidence(
        "planning",
        [_citation(0.24, document="doc-a", year=2022)],
    )

    assert confidence is not None
    assert confidence < AGENT_FINDING_MIN_CONFIDENCE
    assert components["single_source_penalty"] > 0


def test_corroborated_multidocument_longitudinal_evidence_gains_confidence() -> None:
    citations = [
        _citation(
            0.27, document="doc-a", year=2022, statuses=["delayed"],
            matched_terms=["indicator", "training", "women"],
            summary="Indicator 11 training of women is delayed.",
        ),
        _citation(
            0.26, document="doc-b", year=2023, statuses=["delayed"],
            matched_terms=["indicator", "training", "women"],
            summary="Indicator 11 training of women remains delayed.",
        ),
        _citation(
            0.27, document="doc-c", year=2024, statuses=["delayed"],
            matched_terms=["indicator", "training", "women"],
            summary="Indicator 11 training of women is still delayed.",
        ),
        _citation(
            0.26, document="doc-d", year=2025, statuses=["delayed"],
            matched_terms=["indicator", "training", "women"],
            summary="Indicator 11 training of women remains delayed in 2025.",
        ),
    ]

    confidence, components = _finding_confidence("performance", citations)

    assert confidence is not None
    assert confidence >= AGENT_ACTION_MIN_CONFIDENCE
    assert components["document_count"] == 4
    assert components["year_count"] == 4
    assert components["dominant_status_count"] == 4


def test_scope_change_requires_direct_lifecycle_support_when_relevance_is_modest() -> None:
    generic = [_citation(0.27, document="doc-a", year=2022, statuses=[])]
    direct = [
        _citation(0.27, document="doc-a", year=2022, statuses=["restructured"]),
        _citation(0.26, document="doc-b", year=2024, statuses=["restructured"]),
    ]

    assert _category_has_direct_support("scope_change", generic) is False
    assert _category_has_direct_support("scope_change", direct) is True


def test_professional_filter_applies_quality_and_period_before_selection() -> None:
    results = [
        _result(PROFESSIONAL_EVIDENCE_MIN_RELEVANCE - 0.01, 2024),
        _result(PROFESSIONAL_EVIDENCE_MIN_RELEVANCE + 0.05, 2021),
        _result(PROFESSIONAL_EVIDENCE_MIN_RELEVANCE + 0.05, 2024),
        _result(PROFESSIONAL_EVIDENCE_MIN_RELEVANCE + 0.05, None),
    ]

    filtered = _filter_professional_results(
        results,
        period_start_year=2022,
        period_end_year=2025,
    )

    assert len(filtered) == 1
    assert filtered[0].document_year == 2024


def test_high_relevance_alone_does_not_create_direct_lifecycle_support() -> None:
    high_relevance_without_status = [
        _citation(0.99, document="doc-a", year=2024, statuses=[]),
    ]

    assert _category_has_direct_support("scope_change", high_relevance_without_status) is False
    assert _category_has_direct_support("schedule", high_relevance_without_status) is False
    assert _category_has_direct_support("risk", high_relevance_without_status) is False


def test_in_progress_alone_is_not_medium_severity() -> None:
    from app.models.agent import AgentSeverity
    from app.services.agent_service import _evidence_severity

    assert _evidence_severity("Status: In Progress") == AgentSeverity.LOW
    assert _evidence_severity("Statut : en cours") == AgentSeverity.LOW
    assert _evidence_severity("Status: Delayed") == AgentSeverity.MEDIUM


def _professional_result_for_publication(
    content: str,
    *,
    page_number: int = 1,
    chunk_index: int = 0,
    statuses: list[str] | None = None,
):
    return SimpleNamespace(
        status_signals=statuses or [],
        context=SimpleNamespace(
            chunk=SimpleNamespace(
                content=content,
                page_number=page_number,
                chunk_index=chunk_index,
            )
        ),
    )


def test_cover_page_is_rejected_as_business_evidence() -> None:
    from app.services.agent_service import _category_result_is_publishable

    result = _professional_result_for_publication(
        "FOR OFFICIAL USE ONLY Report No: PAD4632 INTERNATIONAL BANK FOR RECONSTRUCTION "
        "AND DEVELOPMENT PROGRAM APPRAISAL DOCUMENT ON A PROPOSED LOAN",
        statuses=[],
    )

    assert _category_result_is_publishable("achievement", result) is False


def test_future_target_claim_is_removed_from_agent_summary() -> None:
    from app.services.agent_service import _sanitize_future_target_claims

    summary = (
        "## Constats\n"
        "- Le nombre de fermes dirigées par des femmes est passé de 0 à 4 entre 2022 et mai 2027. [S3]\n"
        "- Le statut fiduciaire est explicitement Delayed en 2024. [S4]"
    )

    cleaned = _sanitize_future_target_claims(summary, period_end_year=2025)

    assert "passé de 0 à 4" not in cleaned
    assert "Delayed en 2024" in cleaned


def test_agent_summary_recommendations_are_replaced_by_published_actions() -> None:
    from app.services.agent_service import _replace_summary_recommendations

    summary = (
        "## Constats\n- Retard fiduciaire documenté. [S1]\n\n"
        "## Recommandations\n- Modifier immédiatement la baseline.\n"
        "- Lancer une formation."
    )

    cleaned = _replace_summary_recommendations(
        summary,
        published_action_titles=["Faire valider le dossier de décision par les responsables métier"],
    )

    assert "Modifier immédiatement" not in cleaned
    assert "Lancer une formation" not in cleaned
    assert "Faire valider le dossier de décision par les responsables métier" in cleaned


def test_agent_maps_retrieval_objective_to_achievement() -> None:
    from app.services.agent_service import _agent_category_from_result

    result = SimpleNamespace(
        evidence_category="objective",
        context=SimpleNamespace(
            chunk=SimpleNamespace(content="Indicator 9 was achieved.")
        ),
    )

    assert _agent_category_from_result(result) == "achievement"


def test_agent_fallback_classifier_supports_english_finance_and_risk() -> None:
    from app.services.agent_service import _evidence_category

    assert _evidence_category(
        "Financial performance shows cumulative disbursement under the IBRD loan."
    ) == "finance"
    assert _evidence_category(
        "The overall project risk remains Substantial and mitigation is ongoing."
    ) == "risk"


def test_agent_grounding_allows_headings_and_explicit_evidence_gaps() -> None:
    from app.services.agent_service import _grounded_summary_validation_details

    summary = (
        "## Constats documentés\n"
        "- Le rapport fiduciaire est explicitement retardé. [S1]\n\n"
        "## Limites\n"
        "Les sources ne précisent pas la cause du retard.\n\n"
        "## Recommandations\n"
        "- Faire valider le constat par le responsable métier. [S1]"
    )

    details = _grounded_summary_validation_details(summary, 1)

    assert details["valid"] is True
    assert details["uncited_count"] == 0


def test_english_financial_evidence_is_promoted_to_agent_finding() -> None:
    """Regression: English ISR evidence must not collapse to documentation."""
    import uuid

    from app.services.agent_service import _record_professional_document_findings

    class RecordingRepo:
        def __init__(self) -> None:
            self.findings: list[dict] = []

        def add_finding(self, **kwargs):
            self.findings.append(kwargs)
            return SimpleNamespace(**kwargs)

    def result(filename: str, year: int, score: float):
        document_id = uuid.uuid4()
        return SimpleNamespace(
            evidence_category="finance",
            business_relevance=score,
            fusion_score=score,
            rerank_score=score,
            noise_score=0.0,
            document_year=year,
            status_signals=(),
            matched_terms=("financial", "disbursement", "loan"),
            evidence_summary=(
                f"Financial performance in {year}: cumulative IBRD loan "
                f"disbursement is documented in the reporting period."
            ),
            context=SimpleNamespace(
                document=SimpleNamespace(
                    id=document_id,
                    original_filename=filename,
                ),
                version=SimpleNamespace(id=uuid.uuid4()),
                chunk=SimpleNamespace(
                    id=uuid.uuid4(),
                    content=(
                        f"Data on Financial Performance {year}. IBRD loan "
                        "disbursement and undisbursed balance are reported."
                    ),
                    page_number=2,
                    sheet_name=None,
                    section_title="Data on Financial Performance",
                    source_kind=SimpleNamespace(value="page"),
                    chunk_index=10,
                ),
            ),
        )

    repo = RecordingRepo()
    evidence: list[dict] = []
    results = [
        result("ISR-2024.pdf", 2024, 0.62),
        result("ISR-2025.pdf", 2025, 0.58),
    ]

    categories, confidences, _severities, evidence_texts = (
        _record_professional_document_findings(
            repo,
            run_id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            results=results,
            evidence=evidence,
        )
    )

    assert "finance" in categories
    assert confidences["finance"] >= 0.35
    assert len(repo.findings) == 1
    assert len(repo.findings[0]["evidence"]) == 2
    assert len(evidence) == 2
    assert len(evidence_texts) == 2
