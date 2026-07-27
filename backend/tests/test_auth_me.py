"""Tests for GET /api/v1/auth/me."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.user import User
from tests.utils import auth_headers


def _make_token(overrides: dict[str, Any] | None = None) -> str:
    """Build a JWT directly (bypassing the app) to test edge cases the
    normal login flow cannot easily produce, such as an expired or
    malformed-subject token."""
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=60)).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    if overrides:
        payload.update(overrides)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def test_me_valid_token_returns_current_user(
    client: TestClient, make_user: Callable[..., tuple[User, str]]
) -> None:
    """A valid token returns the current user, without the password hash."""
    user, password = make_user(email="me@example.com", password="StrongPassword123")
    login = client.post("/api/v1/auth/login", json={"email": user.email, "password": password})
    token = login.json()["data"]["access_token"]

    response = client.get("/api/v1/auth/me", headers=auth_headers(token))

    assert response.status_code == 200
    assert response.json()["data"]["email"] == user.email
    assert "password_hash" not in response.text


def test_me_missing_token_returns_401(client: TestClient, db_session: Session) -> None:
    """A missing token returns 401 NOT_AUTHENTICATED."""
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_me_invalid_token_returns_401(client: TestClient, db_session: Session) -> None:
    """An invalid (unparseable) token returns 401 INVALID_TOKEN."""
    response = client.get("/api/v1/auth/me", headers=auth_headers("not-a-real-jwt"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_me_expired_token_returns_401(client: TestClient, db_session: Session) -> None:
    """An expired token returns 401 INVALID_TOKEN."""
    now = datetime.now(UTC)
    expired_token = _make_token(
        {
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
        }
    )
    response = client.get("/api/v1/auth/me", headers=auth_headers(expired_token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_me_malformed_uuid_subject_returns_401(client: TestClient, db_session: Session) -> None:
    """A token whose subject is not a valid UUID returns 401 INVALID_TOKEN."""
    token = _make_token({"sub": "not-a-uuid"})
    response = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_me_token_for_missing_user_returns_401(client: TestClient, db_session: Session) -> None:
    """A structurally valid token for a user that does not exist returns 401."""
    token = _make_token({"sub": str(uuid.uuid4())})
    response = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_me_token_for_inactive_user_returns_401(
    client: TestClient, make_user: Callable[..., tuple[User, str]], db_session: Session
) -> None:
    """A token for a user deactivated after issuance returns 401."""
    user, password = make_user(email="inactiveme@example.com", password="StrongPassword123")
    login = client.post("/api/v1/auth/login", json={"email": user.email, "password": password})
    token = login.json()["data"]["access_token"]

    user.is_active = False
    db_session.add(user)
    db_session.commit()

    response = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"
