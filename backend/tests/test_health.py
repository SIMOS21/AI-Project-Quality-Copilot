"""Tests for the /api/v1/health endpoint.

Dependency checks are mocked throughout; these tests never require a
real PostgreSQL or Redis server.
"""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient


def test_health_healthy_dependencies_return_200(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PostgreSQL healthy + Redis healthy must return HTTP 200."""
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: True)

    response = client.get("/api/v1/health")

    assert response.status_code == 200


def test_health_response_reports_database_and_redis_ok(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The success envelope must report database: ok and redis: ok."""
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: True)

    response = client.get("/api/v1/health")
    body = response.json()

    assert body["success"] is True
    assert body["data"] == {
        "status": "ok",
        "service": "backend",
        "release": "008",
        "database": "ok",
        "redis": "ok",
    }
    assert body["meta"] == {}


def test_health_database_unavailable_returns_503(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PostgreSQL unavailable must return HTTP 503."""
    override_db.execute.side_effect = Exception(
        "connection failed: password authentication failed for user 'postgres'"
    )
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: True)

    response = client.get("/api/v1/health")

    assert response.status_code == 503


def test_health_redis_unavailable_returns_503(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Redis unavailable must return HTTP 503."""
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: False)

    response = client.get("/api/v1/health")

    assert response.status_code == 503


def test_health_error_response_does_not_expose_internal_details(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error body must never leak exception text, hosts, or credentials."""
    sensitive_text = "password authentication failed for user 'postgres' host=db port=5432"
    override_db.execute.side_effect = Exception(sensitive_text)
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: True)

    response = client.get("/api/v1/health")
    body = response.json()

    assert response.status_code == 503
    assert body == {
        "success": False,
        "error": {
            "code": "DEPENDENCY_UNAVAILABLE",
            "message": "A required service is temporarily unavailable.",
            "details": {},
        },
    }
    assert sensitive_text not in response.text
    assert "postgres" not in response.text
    assert "Exception" not in response.text


def test_root_route_returns_service_name(client: TestClient) -> None:
    """The unversioned root route returns basic service info."""
    response = client.get("/")
    assert response.status_code == 200
    assert "service" in response.json()


def test_not_found_route_returns_404(client: TestClient) -> None:
    """An unknown route must return 404, not a stack trace."""
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404


def test_liveness_does_not_require_dependencies(client: TestClient) -> None:
    """Liveness reports the API process even when no dependency check is performed."""
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["data"] == {
        "status": "ok",
        "service": "backend",
        "release": "008",
    }


def test_readiness_alias_reports_dependencies(
    client: TestClient,
    override_db: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.health_service.check_redis", lambda: True)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["data"]["database"] == "ok"
    assert response.json()["data"]["redis"] == "ok"


def test_unhandled_exception_returns_safe_500(client: TestClient) -> None:
    """Unhandled failures must never leak internal exception text to the client."""
    from app.main import app

    route_path = "/__test_007o_unhandled"
    if not any(getattr(route, "path", None) == route_path for route in app.routes):
        @app.get(route_path)
        def _raise_for_test() -> None:
            raise RuntimeError("super-secret-internal-error")

    response = client.get(route_path)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "super-secret-internal-error" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers.get("x-request-id")
