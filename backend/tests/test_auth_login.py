"""Tests for POST /api/v1/auth/login."""

import logging
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.user import User


def test_login_valid_credentials_returns_token(
    client: TestClient, make_user: Callable[..., tuple[User, str]]
) -> None:
    """Valid credentials return an access token."""
    user, password = make_user(email="login@example.com", password="StrongPassword123")

    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": password})

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["access_token"]
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0
    assert data["user"]["email"] == user.email


def test_login_wrong_password_returns_generic_401(
    client: TestClient, make_user: Callable[..., tuple[User, str]]
) -> None:
    """Wrong password returns a generic 401."""
    user, _ = make_user(email="wrongpass@example.com", password="StrongPassword123")

    response = client.post(
        "/api/v1/auth/login", json={"email": user.email, "password": "WrongPassword999"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_unknown_email_returns_same_generic_401(
    client: TestClient, db_session: Session
) -> None:
    """Unknown email returns the same generic 401 as a wrong password."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WhateverPassword123"},
    )

    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "INVALID_CREDENTIALS"
    assert body["error"]["message"] == "Invalid email or password."


def test_login_inactive_user_returns_same_generic_401(
    client: TestClient, make_user: Callable[..., tuple[User, str]]
) -> None:
    """An inactive user returns the same generic 401."""
    user, password = make_user(
        email="inactive@example.com", password="StrongPassword123", is_active=False
    )

    response = client.post("/api/v1/auth/login", json={"email": user.email, "password": password})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_password_and_token_not_leaked_in_response_or_logs(
    client: TestClient,
    make_user: Callable[..., tuple[User, str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Password and token are never logged or returned unexpectedly."""
    user, password = make_user(email="quiet@example.com", password="StrongPassword123")

    with caplog.at_level(logging.DEBUG):
        response = client.post(
            "/api/v1/auth/login", json={"email": user.email, "password": password}
        )

    token = response.json()["data"]["access_token"]

    assert "password_hash" not in response.text
    assert password not in response.text
    for record in caplog.records:
        message = record.getMessage()
        assert password not in message
        assert token not in message


def test_login_rejects_password_longer_than_128_characters(
    client: TestClient, db_session: Session
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "A" * 129},
    )
    assert response.status_code == 422
    assert "A" * 129 not in response.text


def test_login_rejects_password_control_characters(client: TestClient, db_session: Session) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "Password123\n"},
    )
    assert response.status_code == 422
    assert "Password123" not in response.text
