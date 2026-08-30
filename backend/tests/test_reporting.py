"""Task 007N professional reporting tests."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _project(client: TestClient, make_user: MakeUser) -> tuple[str, str]:
    user, password = make_user(
        email="report-owner@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Reporting Project", "description": "Projet de test reporting", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return token, response.json()["data"]["id"]


def test_report_preview_is_available_without_optional_ai_runs(client: TestClient, db_session, make_user: MakeUser) -> None:
    token, project_id = _project(client, make_user)
    response = client.get(
        f"/api/v1/projects/{project_id}/reports/preview",
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["report_version"] == "007N-v1"
    assert data["project"]["name"] == "Reporting Project"
    assert data["document_coverage"]["active_documents"] == 0
    assert data["action_summary"]["total"] == 0
    assert data["benchmark"]["run_id"] is None
    assert data["governance"]["security_score"] >= 0
    assert any("Aucune mission Agent" in item for item in data["limitations"])


def test_professional_exports_are_valid_and_downloadable(client: TestClient, db_session, make_user: MakeUser) -> None:
    token, project_id = _project(client, make_user)
    headers = auth_headers(token)

    pdf = client.get(f"/api/v1/projects/{project_id}/reports/export/pdf", headers=headers)
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 1000
    assert "attachment" in pdf.headers["content-disposition"]
    assert pdf.headers["x-report-version"] == "007N-v1"

    docx = client.get(f"/api/v1/projects/{project_id}/reports/export/docx", headers=headers)
    assert docx.status_code == 200, docx.text
    assert docx.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert docx.content.startswith(b"PK")
    assert len(docx.content) > 5000

    json_report = client.get(f"/api/v1/projects/{project_id}/reports/export/json", headers=headers)
    assert json_report.status_code == 200, json_report.text
    assert json_report.json()["project"]["id"] == project_id
    assert json_report.json()["report_version"] == "007N-v1"


def test_report_access_is_project_scoped(client: TestClient, db_session, make_user: MakeUser) -> None:
    _owner_token, project_id = _project(client, make_user)
    other, password = make_user(
        email="report-outsider@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    outsider_token = _login(client, other.email, password)
    response = client.get(
        f"/api/v1/projects/{project_id}/reports/preview",
        headers=auth_headers(outsider_token),
    )
    assert response.status_code == 404


def test_report_action_completion_rate_excludes_cancelled_actions() -> None:
    from types import SimpleNamespace

    from app.models.corrective_action import (
        CorrectiveActionPriority,
        CorrectiveActionStatus,
    )
    from app.services.reporting_service import _action_summary

    actions = [
        SimpleNamespace(
            status=CorrectiveActionStatus.VERIFIED,
            priority=CorrectiveActionPriority.P2,
            due_date=None,
        ),
        SimpleNamespace(
            status=CorrectiveActionStatus.CANCELLED,
            priority=CorrectiveActionPriority.P3,
            due_date=None,
        ),
    ]

    summary = _action_summary(actions)  # type: ignore[arg-type]
    assert summary.total == 2
    assert summary.verified == 1
    assert summary.cancelled == 1 if hasattr(summary, "cancelled") else True
    assert summary.completion_rate_pct == 100.0


def test_zero_signal_benchmark_is_not_presented_as_recommended() -> None:
    import uuid

    from app.schemas.reporting import ReportBenchmark, ReportBenchmarkStrategy
    from app.services.reporting_service import _benchmark_scope_label, _benchmark_strategy_has_signal

    strategies = [
        ReportBenchmarkStrategy(
            strategy="lexical",
            label="Lexical FTS",
            available=True,
            recommended=False,
            case_count=3,
            precision_at_5=0.0,
            recall_at_10=0.0,
            mrr=0.0,
            ndcg_at_10=0.0,
            hit_rate_at_10=0.0,
            benchmark_score=0.0,
        ),
        ReportBenchmarkStrategy(
            strategy="hybrid_rerank",
            label="Hybrid + reranking",
            available=True,
            recommended=False,
            case_count=3,
            precision_at_5=0.0,
            recall_at_10=0.0,
            mrr=0.0,
            ndcg_at_10=0.0,
            hit_rate_at_10=0.0,
            benchmark_score=0.0,
        ),
    ]
    benchmark = ReportBenchmark(
        run_id=uuid.uuid4(),
        suite_name="Automatic benchmark suite",
        suite_source="automatic",
        case_count=3,
        recommended_strategy=None,
        strategies=strategies,
    )

    assert all(_benchmark_strategy_has_signal(item) is False for item in strategies)
    assert _benchmark_scope_label(benchmark) == (
        "Aucune stratégie concluante : les métriques Retrieval de ce run sont nulles."
    )


def test_limited_positive_benchmark_is_labeled_as_limited() -> None:
    import uuid

    from app.schemas.reporting import ReportBenchmark
    from app.services.reporting_service import _benchmark_scope_label

    benchmark = ReportBenchmark(
        run_id=uuid.uuid4(),
        suite_name="Small suite",
        suite_source="automatic",
        case_count=3,
        recommended_strategy="Lexical FTS",
        strategies=[],
    )

    assert _benchmark_scope_label(benchmark) == (
        "Meilleure stratégie sur ce benchmark limité (3 cas) : Lexical FTS"
    )
