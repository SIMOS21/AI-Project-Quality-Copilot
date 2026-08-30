"""Task 007J mission lifecycle and long-objective regression tests."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import agents as agents_api
from app.core.config import Settings, get_settings
from app.main import app
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _project(client: TestClient, make_user: MakeUser) -> tuple[str, uuid.UUID]:
    user, password = make_user(email="lifecycle-agent@example.com", role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        headers=auth_headers(token),
        json={"name": "Lifecycle Agent Project", "status": "active"},
    )
    assert response.status_code == 201, response.text
    return token, uuid.UUID(response.json()["data"]["id"])


@pytest.fixture
def async_agent_settings(monkeypatch: pytest.MonkeyPatch) -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        rerank_provider="none",
        llm_provider="local_grounded",
        llm_model="local-grounded-v1",
        agent_async_enabled=True,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(agents_api, "enqueue_agent_run", lambda _settings, _run_id: None)
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def test_async_mission_accepts_long_chat_handoff_and_can_cancel_retry(
    client: TestClient,
    db_session,
    make_user: MakeUser,
    async_agent_settings: Settings,
) -> None:
    token, project_id = _project(client, make_user)
    objective = "Audit longitudinal sourcé. " + ("Comparer engagements, risques et résultats. " * 55)
    assert len(objective) > 500

    created = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={
            "objective": objective,
            "mission_type": "longitudinal",
            "analysis_depth": "deep",
            "period_start_year": 2017,
            "period_end_year": 2026,
        },
    )
    assert created.status_code == 202, created.text
    run = created.json()["data"]["run"]
    assert run["status"] == "queued"
    assert run["objective"] == objective.strip()
    assert run["mission_type"] == "longitudinal"
    assert run["analysis_depth"] == "deep"
    assert run["configuration"]["period_start_year"] == 2017
    assert run["configuration"]["period_end_year"] == 2026

    duplicate = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={"objective": "Deuxième mission qui doit être bloquée tant que la première est active."},
    )
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["error"]["code"] == "AGENT_RUN_ALREADY_ACTIVE"

    cancelled = client.post(
        f"/api/v1/projects/{project_id}/agents/runs/{run['id']}/cancel",
        headers=auth_headers(token),
        json={"reason": "Test de l’annulation contrôlée."},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == "cancelled"

    retried = client.post(
        f"/api/v1/projects/{project_id}/agents/runs/{run['id']}/retry",
        headers=auth_headers(token),
    )
    assert retried.status_code == 202, retried.text
    retry_run = retried.json()["data"]["run"]
    assert retry_run["status"] == "queued"
    assert retry_run["configuration"]["retry_of"] == run["id"]


def test_mission_period_must_be_ordered(
    client: TestClient,
    db_session,
    make_user: MakeUser,
    async_agent_settings: Settings,
) -> None:
    token, project_id = _project(client, make_user)
    response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={
            "objective": "Analyser une période invalide pour vérifier la validation API.",
            "period_start_year": 2026,
            "period_end_year": 2017,
        },
    )
    assert response.status_code == 422
