from app.schemas.agent import AgentRunRequest
from app.schemas.chat import ChatAnswerMode, ChatMessageCreateRequest
from app.services.professional_evidence_service import build_evidence_queries


def test_longitudinal_question_builds_auditable_evidence_dimensions() -> None:
    queries = build_evidence_queries(
        "Compare les engagements initiaux de 2017 avec la situation en 2026, "
        "les retards, les risques et les restructurations."
    )

    keys = {item.key for item in queries}
    assert {
        "question",
        "baseline",
        "current_state",
        "delays",
        "scope_changes",
        "risk_evolution",
    }.issubset(keys)
    assert len(queries) <= 7
    assert any("2017" in item.query for item in queries)
    assert any("2026" in item.query for item in queries)


def test_decision_question_adds_action_evidence_dimension() -> None:
    queries = build_evidence_queries(
        "Quels risques doivent être corrigés et quel plan d'action prioritaire faut-il décider ?"
    )

    assert any(item.key == "actions" for item in queries)


def test_chat_accepts_professional_answer_modes() -> None:
    payload = ChatMessageCreateRequest(
        question="Comparer la référence initiale à la situation actuelle.",
        answer_mode=ChatAnswerMode.COMPARISON,
    )

    assert payload.answer_mode == ChatAnswerMode.COMPARISON


def test_agent_objective_accepts_a_detailed_business_mission() -> None:
    objective = (
        "Réalise un audit longitudinal, distingue les engagements, les résultats, "
        "les retards, les risques et les changements de périmètre, puis produis "
        "un dossier de décision sourcé avec des actions priorisées."
    )

    payload = AgentRunRequest(objective=objective)

    assert payload.objective == objective


def test_focused_financial_comparison_stays_on_financial_topic() -> None:
    queries = build_evidence_queries(
        "Que disent les documents sur la préparation et la soumission des états "
        "financiers ? Compare les informations disponibles entre 2022 et 2025."
    )

    keys = {item.key for item in queries}
    assert "question" in keys
    assert "finance_baseline" in keys
    assert "finance_current" in keys
    assert "finance_reporting_schedule" in keys
    assert "scope_changes" not in keys
    assert "risk_evolution" not in keys
    assert "current_state" not in keys
    assert all(
        any(
            marker in item.query.casefold()
            for marker in ("financial", "fiduci", "igf", "tgr", "états financiers")
        )
        for item in queries
        if item.key != "question"
    )
