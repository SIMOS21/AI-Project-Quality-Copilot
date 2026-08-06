"""Controlled execution tests for approved agent actions."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.main import app
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _project_and_approved_action(
    client: TestClient,
    make_user: MakeUser,
) -> tuple[str, uuid.UUID, str, str]:
    user, password = make_user(
        email="execute-agent@example.com",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, user.email, password)
    project = client.post(
        "/api/v1/projects",
        json={"name": "Execution Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert project.status_code == 201, project.text
    project_id = uuid.UUID(project.json()["data"]["id"])
    run = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        json={
            "objective": (
                "Analyser les risques et proposer une action de suivi."
            )
        },
        headers=auth_headers(token),
    )
    assert run.status_code == 201, run.text
    detail = run.json()["data"]
    run_id = detail["run"]["id"]
    action_id = detail["actions"][0]["id"]
    decision = client.patch(
        (
            f"/api/v1/projects/{project_id}/agents/runs/{run_id}"
            f"/actions/{action_id}/decision"
        ),
        json={"decision": "approved"},
        headers=auth_headers(token),
    )
    assert decision.status_code == 200, decision.text
    return token, project_id, run_id, action_id


@pytest.fixture
def execution_settings() -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key=(
            "test-only-secret-key-do-not-use-in-production-1234567890"
        ),
        database_url="sqlite:///:memory:",
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        rerank_provider="none",
        llm_provider="local_grounded",
        llm_model="local-grounded-v1",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def test_approved_action_requires_second_confirmation_and_can_rollback(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    execution_settings: Settings,
) -> None:
    token, project_id, run_id, action_id = _project_and_approved_action(
        client,
        make_user,
    )
    base_path = (
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}"
        f"/actions/{action_id}/execution"
    )

    prepared = client.post(
        f"{base_path}/prepare",
        headers=auth_headers(token),
    )
    assert prepared.status_code == 200, prepared.text
    challenge = prepared.json()["data"]
    assert challenge["execution"]["status"] == "prepared"
    assert challenge["confirmation_token"]

    invalid = client.post(
        f"{base_path}/confirm",
        headers=auth_headers(token),
        json={
            "confirmation_token": challenge["confirmation_token"],
            "confirmation_phrase": "WRONG",
        },
    )
    assert invalid.status_code == 422

    confirmed = client.post(
        f"{base_path}/confirm",
        headers=auth_headers(token),
        json={
            "confirmation_token": challenge["confirmation_token"],
            "confirmation_phrase": challenge["confirmation_phrase"],
            "comment": "Créer la tâche de suivi.",
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["status"] == "succeeded"

    loaded = client.get(
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}",
        headers=auth_headers(token),
    )
    detail = loaded.json()["data"]
    assert detail["follow_up_tasks"][0]["status"] == "open"
    assert any(
        event["event_type"] == "action_executed"
        for event in detail["audit_events"]
    )

    rolled_back = client.post(
        f"{base_path}/rollback",
        headers=auth_headers(token),
        json={"comment": "Retour arrière demandé pendant le test."},
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["data"]["status"] == "rolled_back"

    loaded = client.get(
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}",
        headers=auth_headers(token),
    )
    detail = loaded.json()["data"]
    assert detail["follow_up_tasks"][0]["status"] == "cancelled"
    assert any(
        event["event_type"] == "action_rolled_back"
        for event in detail["audit_events"]
    )


def test_quality_manager_can_approve_but_not_execute(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    execution_settings: Settings,
) -> None:
    owner_token, project_id, run_id, action_id = (
        _project_and_approved_action(client, make_user)
    )
    quality, password = make_user(
        email="execute-quality@example.com",
        role=UserRole.QUALITY_MANAGER,
    )
    token = _login(client, quality.email, password)
    response = client.post(
        (
            f"/api/v1/projects/{project_id}/agents/runs/{run_id}"
            f"/actions/{action_id}/execution/prepare"
        ),
        headers=auth_headers(token),
    )
    assert response.status_code == 403
    assert owner_token


def test_pending_action_cannot_be_prepared(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    execution_settings: Settings,
) -> None:
    user, password = make_user(
        email="pending-execution@example.com",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, user.email, password)
    project = client.post(
        "/api/v1/projects",
        json={"name": "Pending Execution", "status": "active"},
        headers=auth_headers(token),
    )
    project_id = project.json()["data"]["id"]
    run = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        json={"objective": "Proposer une action sans l'approuver."},
        headers=auth_headers(token),
    )
    detail = run.json()["data"]
    run_id = detail["run"]["id"]
    action_id = detail["actions"][0]["id"]

    response = client.post(
        (
            f"/api/v1/projects/{project_id}/agents/runs/{run_id}"
            f"/actions/{action_id}/execution/prepare"
        ),
        headers=auth_headers(token),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "AGENT_ACTION_NOT_APPROVED"


def test_successful_execution_is_not_repeatable(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    execution_settings: Settings,
) -> None:
    token, project_id, run_id, action_id = _project_and_approved_action(
        client,
        make_user,
    )
    base_path = (
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}"
        f"/actions/{action_id}/execution"
    )
    prepared = client.post(
        f"{base_path}/prepare",
        headers=auth_headers(token),
    ).json()["data"]
    confirmed = client.post(
        f"{base_path}/confirm",
        headers=auth_headers(token),
        json={
            "confirmation_token": prepared["confirmation_token"],
            "confirmation_phrase": prepared["confirmation_phrase"],
        },
    )
    assert confirmed.status_code == 200

    repeated_prepare = client.post(
        f"{base_path}/prepare",
        headers=auth_headers(token),
    )
    assert repeated_prepare.status_code == 409
    assert repeated_prepare.json()["error"]["code"] == (
        "AGENT_EXECUTION_CONFLICT"
    )
