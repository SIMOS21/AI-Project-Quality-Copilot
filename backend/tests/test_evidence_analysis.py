"""Deterministic evidence enrichment tests for Task 007H."""

from types import SimpleNamespace

from app.models.document import ChunkSourceKind
from app.retrieval.evidence_analysis import (
    analyze_evidence,
    detect_status_signals,
    estimate_noise,
    infer_document_year,
)


def _context(*, filename: str, content: str, page: int = 14):
    return SimpleNamespace(
        document=SimpleNamespace(original_filename=filename),
        version=SimpleNamespace(extraction_metadata={"format": "pdf"}),
        chunk=SimpleNamespace(
            content=content,
            source_kind=ChunkSourceKind.PAGE,
            page_number=page,
            sheet_name=None,
            section_title="Plan d'action",
            chunk_index=3,
        ),
    )


def test_filename_year_has_priority_over_historical_dates_in_body() -> None:
    context = _context(
        filename="07_Aide_Memoire_Mai_2025_FR.pdf",
        content="Une action lancée en 2019 reste en cours.",
    )

    assert infer_document_year(context) == 2025


def test_evidence_analysis_produces_extractive_business_metadata() -> None:
    context = _context(
        filename="rapport-2026.pdf",
        content=(
            "Le module de passation des marchés reste incomplet et retardé. "
            "La gestion des contrats doit être accélérée avant la clôture."
        ),
    )

    result = analyze_evidence(
        query="Quels modules de passation des marchés restent incomplets ?",
        context=context,
        fusion_score=0.45,
        rerank_score=None,
    )

    assert result.category == "procurement"
    assert result.document_year == 2026
    assert {"ongoing", "delayed"} & set(result.status_signals)
    assert result.matched_terms
    assert result.summary.startswith("Le module")
    assert result.business_relevance > 0.3


def test_noise_estimator_penalizes_corrupted_non_table_fragments() -> None:
    noisy = "||||| ---- ===== \ufffd\ufffd 123 456 |||||| -----"
    clean = "Le registre des risques contient un responsable et une échéance."

    assert estimate_noise(noisy, source_kind=ChunkSourceKind.PAGE) > 0.7
    assert estimate_noise(clean, source_kind=ChunkSourceKind.PAGE) < 0.2


def test_report_noun_does_not_imply_schedule_delay() -> None:
    from app.retrieval.evidence_analysis import classify_evidence

    category = classify_evidence(
        "Implementation Status and Results Report describing marine outcomes."
    )

    assert category != "schedule"


def test_status_detection_does_not_promote_ongoing_or_incomplete_to_delay() -> None:
    from app.retrieval.evidence_analysis import detect_status_signals

    ongoing = set(detect_status_signals("Action Description: notification process. Status: In Progress."))
    incomplete = set(detect_status_signals("The activity remains incomplete and should be accelerated."))

    assert "ongoing" in ongoing
    assert "delayed" not in ongoing
    assert "delayed" not in incomplete


def test_status_detection_handles_not_yet_due_and_negative_statuses() -> None:
    from app.retrieval.evidence_analysis import detect_status_signals

    not_due = set(detect_status_signals("Status: Not Yet Due. Final target is expected in 2027."))
    not_delayed = set(detect_status_signals("The submission is not delayed and remains on schedule."))
    no_risk = set(detect_status_signals("No risk has been identified for this activity."))

    assert "not_yet_due" in not_due
    assert "delayed" not in not_due
    assert "delayed" not in not_delayed
    assert "risk" not in no_risk


def test_status_detection_distinguishes_not_achieved_from_achieved() -> None:
    from app.retrieval.evidence_analysis import detect_status_signals

    signals = set(detect_status_signals("Indicator 9 was not achieved by the reporting date."))

    assert "not_achieved" in signals
    assert "achieved" not in signals


def test_status_detection_keeps_positive_status_after_negated_other_clause() -> None:
    from app.retrieval.evidence_analysis import detect_status_signals

    signals = set(
        detect_status_signals(
            "There was no delay in procurement; however, the fiduciary report was delayed."
        )
    )

    assert "delayed" in signals


def test_status_detection_does_not_treat_generic_revision_or_extension_as_restructure() -> None:
    from app.retrieval.evidence_analysis import classify_evidence, detect_status_signals

    revised_target = set(detect_status_signals("The indicator target was revised from 80 to 90."))
    extended_date = set(detect_status_signals("The closing date received a six-month extension."))

    assert "restructured" not in revised_target
    assert "restructured" not in extended_date
    assert classify_evidence("The indicator target was revised from 80 to 90.") != "scope_change"


def test_status_detection_keeps_explicit_restructuring_and_reallocation() -> None:
    from app.retrieval.evidence_analysis import detect_status_signals

    restructured = set(detect_status_signals("The project was restructured and funds were reallocated."))

    assert "restructured" in restructured


def test_status_detection_handles_generic_local_negation_words() -> None:
    assert "delayed" not in detect_status_signals("No significant implementation delay was observed.")
    assert "risk" not in detect_status_signals("There is no material project risk at this stage.")
    assert "delayed" not in detect_status_signals("Pas de retard significatif dans la soumission.")
    assert "risk" not in detect_status_signals("Aucun risque matériel n'est signalé.")


def test_status_detection_recognizes_plural_risk_terms() -> None:
    assert "risk" in detect_status_signals("The project risks remain under active monitoring.")
    assert "risk" in detect_status_signals("Les risques sont documentés dans le registre.")


def test_english_world_bank_finance_language_is_classified_as_finance() -> None:
    from app.retrieval.evidence_analysis import classify_evidence

    category = classify_evidence(
        "Data on Financial Performance. Disbursements by loan: "
        "USD 350.00 million, disbursed 106.40, undisbursed 236.23."
    )

    assert category == "finance"


def test_english_world_bank_risk_and_governance_language_is_classified() -> None:
    from app.retrieval.evidence_analysis import classify_evidence

    assert classify_evidence(
        "Overall implementation risk remains Substantial and mitigation measures are monitored."
    ) == "risk"
    assert classify_evidence(
        "The governance framework assigns responsibilities to the steering committee."
    ) == "governance"


def test_english_results_language_is_classified_as_objective() -> None:
    from app.retrieval.evidence_analysis import classify_evidence

    assert classify_evidence(
        "Implementation results show progress toward the target and an achieved indicator."
    ) == "objective"
