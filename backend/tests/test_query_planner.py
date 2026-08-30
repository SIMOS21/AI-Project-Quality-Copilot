"""Deterministic query planning and French enterprise-language expansion."""

from app.retrieval.query_planner import plan_query


def test_enterprise_query_expands_terms_without_unbounded_generation() -> None:
    plan = plan_query(
        "module passation des marchés système budgétaire comptable",
        max_variants=6,
    )

    assert 2 <= len(plan.variants) <= 6
    assert any("procurement" in value or "achats" in value for value in plan.expanded_terms)
    assert any("budget" in value or "financier" in value for value in plan.expanded_terms)
    assert any(" OR " in variant for variant in plan.variants)


def test_longitudinal_query_detects_years_and_complexity() -> None:
    plan = plan_query(
        "Compare les engagements initiaux en 2017 avec la situation observée en 2026, "
        "les retards, résultats atteints et restructurations."
    )

    assert plan.temporal_query is True
    assert plan.complex_query is True
    assert plan.temporal_anchors == ("2017", "2026")


def test_delay_expansion_never_uses_generic_report_or_in_progress_as_synonyms() -> None:
    plan = plan_query("retard délais", max_variants=6)
    folded = {value.casefold() for value in plan.expanded_terms}

    assert "report" not in folded
    assert "reports" not in folded
    assert "en cours" not in folded
    assert "postponed" in folded
    assert "overdue" in folded
