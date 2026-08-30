"""Task 007M governance posture and API tests."""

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


def test_governance_posture_for_project_owner(client: TestClient, make_user: MakeUser) -> None:
    pm, password = make_user(
        email="governance-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, password)
    created = client.post(
        "/api/v1/projects",
        json={"name": "Governed project", "status": "active"},
        headers=auth_headers(token),
    )
    project_id = created.json()["data"]["id"]

    response = client.get(
        f"/api/v1/projects/{project_id}/governance",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["actor_role"] == "project_manager"
    assert data["access_scope"] == "owner"
    assert 0 <= data["security_score"] <= 100
    assert any(control["key"] == "audit_trail" for control in data["controls"])
    assert len(data["role_matrix"]) == 4


def test_security_headers_present(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers.get("x-request-id")
