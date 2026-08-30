"""Deterministic Chat grounding and business-semantic hardening tests."""

from types import SimpleNamespace

from app.services.chat_service import (
    _ensure_requested_section_completeness,
    _fallback_preferred_results,
    _normalize_citation_ranges,
    _semantic_guard_answer,
    _strip_generated_sources_section,
    _validated_source_ranks,
)


def _result(content: str, *, status_signals: tuple[str, ...] = ()):
    return SimpleNamespace(
        status_signals=status_signals,
        context=SimpleNamespace(chunk=SimpleNamespace(content=content)),
    )


def test_citation_ranges_are_normalized_before_validation() -> None:
    answer = "Constat documenté. [S2–S4]"
    normalized = _normalize_citation_ranges(answer, 4)
    assert normalized == "Constat documenté. [S2][S3][S4]"
    assert _validated_source_ranks(normalized, 4) == [2, 3, 4]


def test_delay_only_guard_rejects_in_progress_inference_and_on_time_metric() -> None:
    evidence = [
        _result("Action Description: notification process. Status: In Progress."),
        _result("Payment KPI: 90% of invoices were paid within the legal deadline."),
        _result("Fiduciary report submission status: Delayed.", status_signals=("delayed",)),
    ]
    answer = (
        "## Retards explicitement documentés\n"
        "- La notification est en retard car son statut est In Progress. [S1]\n"
        "- Le respect des délais de paiement à 90 % constitue un retard. [S2]\n"
        "- La soumission du rapport fiduciaire est indiquée comme Delayed. [S3]"
    )
    guarded, changed = _semantic_guard_answer(
        question=(
            "Dresse uniquement la liste des retards explicitement documentés. "
            "N'inclus pas In Progress, Not Yet Due ni les indicateurs respectés."
        ),
        answer_text=answer,
        included_results=evidence,
    )
    assert changed is True
    assert "In Progress" not in guarded
    assert "90 %" not in guarded
    assert "rapport fiduciaire" in guarded
    assert "[S3]" in guarded


def test_delay_only_guard_keeps_explicit_delayed_evidence() -> None:
    evidence = [
        _result("The semi-annual fiduciary report is Delayed.", status_signals=("delayed",))
    ]
    answer = "- Le rapport fiduciaire est explicitement retardé. [S1]"
    guarded, changed = _semantic_guard_answer(
        question="Dresse uniquement la liste des retards explicitement documentés.",
        answer_text=answer,
        included_results=evidence,
    )
    assert guarded == answer
    assert changed is False


def test_requested_sections_are_never_left_empty() -> None:
    question = (
        "Structure obligatoirement la réponse en : "
        "1. Contexte et objectifs ; 2. Résultats observés ; "
        "3. Éléments non établis dans les sources ; 4. Conclusion exécutive."
    )
    answer = (
        "## 1. Contexte et objectifs\n"
        "Le projet porte sur la gestion intégrée. [S1]\n\n"
        "## 2. Résultats observés\n"
        "Un résultat est documenté. [S2]\n\n"
        "## 3. Éléments non établis dans les sources\n\n"
        "## 4. Conclusion exécutive"
    )
    completed, changed = _ensure_requested_section_completeness(
        question=question,
        answer_text=answer,
    )
    assert changed is True
    assert "## 3. Éléments non établis dans les sources\nNon établi dans les sources disponibles." in completed
    assert "## 4. Conclusion exécutive\nConclusion limitée aux éléments vérifiables ci-dessus" in completed
    assert _validated_source_ranks(completed, 2) == [1, 2]


def test_missing_requested_section_is_appended_with_safe_gap() -> None:
    question = "Structure en : 1. Contexte ; 2. Risques ; 3. Conclusion exécutive."
    answer = "## 1. Contexte\nContexte établi. [S1]"
    completed, changed = _ensure_requested_section_completeness(
        question=question,
        answer_text=answer,
    )
    assert changed is True
    assert "## 2. Risques" in completed
    assert "Non établi dans les sources disponibles." in completed
    assert "## 3. Conclusion exécutive" in completed
    assert _validated_source_ranks(completed, 1) == [1]


def test_explicit_phone_gap_is_resolved_without_calling_the_llm() -> None:
    from app.services.chat_service import _explicit_information_gap

    evidence = [
        _result("The financial management section names the institution but no direct contact details."),
        _result("Governance roles and responsibilities are described in this report."),
    ]
    resolved = _explicit_information_gap(
        "Quel est le numéro de téléphone du directeur financier du projet ?",
        evidence,
    )

    assert resolved is not None
    answer, ranks = resolved
    assert "numéro de téléphone" in answer
    assert "n’est pas explicitement présent" in answer
    assert ranks == [1, 2]


def test_unnumbered_requested_heading_is_not_duplicated() -> None:
    question = "Structure en : 1. Contexte ; 2. Risques ; 3. Conclusion exécutive."
    answer = (
        "## Contexte\nContexte établi. [S1]\n\n"
        "## Risques\nNon établi dans les sources disponibles.\n\n"
        "## Conclusion exécutive\nConclusion limitée aux éléments vérifiables ci-dessus ; "
        "aucun fait supplémentaire n’est ajouté."
    )
    completed, changed = _ensure_requested_section_completeness(
        question=question,
        answer_text=answer,
    )
    assert changed is False
    assert completed.count("## Contexte") == 1
    assert completed.count("## Risques") == 1
    assert completed.count("## Conclusion exécutive") == 1
    assert _validated_source_ranks(completed, 1) == [1]


def test_delay_only_guard_rejects_ambiguous_non_completion_language() -> None:
    evidence = [
        _result("Activity remains incomplete but its contractual deadline is next year."),
        _result("Implementation should be accelerated; no delayed status is stated."),
    ]
    answer = (
        "## Retards\n"
        "- L’activité est en retard car elle reste non achevée. [S1]\n"
        "- La mise en œuvre est en retard car elle doit être accélérée. [S2]"
    )
    guarded, changed = _semantic_guard_answer(
        question="Dresse uniquement la liste des retards explicitement documentés.",
        answer_text=answer,
        included_results=evidence,
    )
    assert changed is True
    assert "non achevée" not in guarded
    assert "accélérée" not in guarded


def test_fallback_prefers_evidence_from_main_question_dimension() -> None:
    primary_chunk = SimpleNamespace(id="primary")
    unrelated_chunk = SimpleNamespace(id="unrelated")
    primary = SimpleNamespace(context=SimpleNamespace(chunk=primary_chunk))
    unrelated = SimpleNamespace(context=SimpleNamespace(chunk=unrelated_chunk))
    bundle = SimpleNamespace(
        result_dimensions={
            "primary": ("Question principale", "Situation financière / fiduciaire récente"),
            "unrelated": ("Résultats observés et situation récente",),
        }
    )

    selected = _fallback_preferred_results(
        included_results=[primary, unrelated],
        bundle=bundle,
    )

    assert selected[0] == (1, primary)



def test_mixed_delayed_and_not_yet_due_statuses_are_separated_safely() -> None:
    evidence = [
        _result("Status: Not Yet Due. Final deadline is in a later period.", status_signals=("not_yet_due",)),
        _result("Status: Delayed. Fiduciary report submission is late.", status_signals=("delayed",)),
    ]
    answer = (
        "## Comparaison\n"
        "- Les actions sont ‘Delayed’ ou ‘Not Yet Due’, indiquant des retards "
        "ou des échéances non atteintes. [S1][S2]"
    )
    guarded, changed = _semantic_guard_answer(
        question="Compare la situation entre 2023 et 2025 et cite les sources.",
        answer_text=answer,
        included_results=evidence,
    )
    assert changed is True
    assert "échéances non atteintes" not in guarded
    assert "statut « Delayed »" in guarded
    assert "Not Yet Due" in guarded
    assert "ne sont pas classés comme retards" in guarded
    assert "[S1]" in guarded and "[S2]" in guarded


def test_generated_sources_bibliography_is_removed_when_not_requested() -> None:
    answer = (
        "## Résultat\n"
        "Le reporting est explicitement marqué Delayed. [S1]\n\n"
        "## Sources\n"
        "[S1] report.pdf, page 6. [S2]"
    )
    cleaned, changed = _strip_generated_sources_section(
        "Compare le reporting et cite les sources.", answer
    )
    assert changed is True
    assert "## Sources" not in cleaned
    assert cleaned.endswith("[S1]")


def test_requested_sources_section_is_preserved() -> None:
    answer = (
        "## Résultat\nConstat sourcé. [S1]\n\n"
        "## Sources\n[S1] report.pdf, page 6."
    )
    cleaned, changed = _strip_generated_sources_section(
        "Ajoute une section Sources à la fin.", answer
    )
    assert changed is False
    assert "## Sources" in cleaned


def test_provider_citation_variants_are_canonicalized() -> None:
    answer = "A (S1) B [SOURCE: 2] C [S2, S3] D 【S4】 E ［S1］"
    normalized = _normalize_citation_ranges(answer, 4)
    assert "(S1)" not in normalized
    assert "[SOURCE: 2]" not in normalized
    assert "【S4】" not in normalized
    assert "［S1］" not in normalized
    assert normalized.count("[S1]") == 2
    assert "[S2]" in normalized
    assert "[S3]" in normalized
    assert "[S4]" in normalized
