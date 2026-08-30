"""Task 007O acceptance/readiness tests."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from app.models.user import User, UserRole
from app.schemas.acceptance import AcceptanceCheckPublic
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def test_acceptance_empty_project_is_blocked(
    client: TestClient,
    make_user: MakeUser,
    monkeypatch,
) -> None:
    pm, password = make_user(
        email="acceptance-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, password)
    created = client.post(
        "/api/v1/projects",
        json={"name": "Acceptance project", "status": "active"},
        headers=auth_headers(token),
    )
    project_id = created.json()["data"]["id"]

    monkeypatch.setattr(
        "app.services.acceptance_service._redis_worker_checks",
        lambda settings: [
            AcceptanceCheckPublic(
                key="redis",
                category="platform",
                label="Redis",
                status="passed",
                blocking=True,
                detail="test",
            )
        ],
    )

    response = client.get(
        f"/api/v1/projects/{project_id}/acceptance/readiness",
        headers=auth_headers(token),
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["release"] == "008"
    assert data["status"] == "blocked"
    assert data["blocking_failures"] >= 1
    assert data["evidence"]["active_documents"] == 0
    assert any(item["key"] == "documents" and item["status"] == "failed" for item in data["checks"])


def test_acceptance_masks_foreign_project_as_404(
    client: TestClient,
    make_user: MakeUser,
) -> None:
    owner, owner_password = make_user(
        email="acceptance-owner@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    owner_token = _login(client, owner.email, owner_password)
    created = client.post(
        "/api/v1/projects",
        json={"name": "Private readiness", "status": "active"},
        headers=auth_headers(owner_token),
    )
    project_id = created.json()["data"]["id"]

    outsider, outsider_password = make_user(
        email="acceptance-outsider@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    outsider_token = _login(client, outsider.email, outsider_password)

    response = client.get(
        f"/api/v1/projects/{project_id}/acceptance/readiness",
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_acceptance_requires_authentication(client: TestClient) -> None:
    response = client.get(
        "/api/v1/projects/00000000-0000-0000-0000-000000000001/acceptance/readiness"
    )
    assert response.status_code == 401


def test_worker_heartbeat_publish_uses_ttl(monkeypatch) -> None:
    from app.workers import agent_worker

    captured: dict[str, object] = {}

    class FakeRedis:
        def set(self, key, value, ex):  # noqa: ANN001
            captured["key"] = key
            captured["value"] = value
            captured["ex"] = ex
            return True

    monkeypatch.setattr(agent_worker, "get_redis_client", lambda: FakeRedis())
    agent_worker._publish_worker_heartbeat()

    assert captured["key"] == agent_worker.settings.agent_worker_heartbeat_key
    assert captured["ex"] == agent_worker.settings.agent_worker_heartbeat_ttl_seconds
    assert float(str(captured["value"])) > 0
