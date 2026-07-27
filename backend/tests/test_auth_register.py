"""Tests for POST /api/v1/auth/register."""

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.user import User, UserRole

_VALID_PAYLOAD = {
    "full_name": "Mohamed En-Nasiri",
    "email": "mohamed@example.com",
    "password": "StrongPassword123",
}


def test_register_returns_201(client: TestClient, db_session: Session) -> None:
    """Successful registration returns 201."""
    response = client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)
    assert response.status_code == 201


def test_register_role_is_always_project_member(client: TestClient, db_session: Session) -> None:
    """Role is always project_member, and the account starts active."""
    response = client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)
    data = response.json()["data"]
    assert data["role"] == UserRole.PROJECT_MEMBER.value
    assert data["is_active"] is True


def test_register_stores_role_as_lowercase_value_not_member_name(
    client: TestClient, db_session: Session
) -> None:
    """The raw stored role is the enum VALUE ("project_member"), not its
    NAME ("PROJECT_MEMBER").

    SQLAlchemy's Enum type stores the member name by default; without
    `values_callable` on the model column, this would silently disagree
    with the Alembic migration's lowercase-value CHECK constraint and
    fail against a real (migration-created) database, even though it
    would pass against a test schema created via `create_all()` from
    the same (mismatched) model. Checking the raw column value here —
    not just the API response — is what actually catches that class of
    bug.
    """
    client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)

    raw_role = db_session.execute(
        text("SELECT role FROM users WHERE email = 'mohamed@example.com'")
    ).scalar_one()
    assert raw_role == "project_member"


def test_register_password_is_stored_hashed(client: TestClient, db_session: Session) -> None:
    """Password is stored hashed, never in plaintext."""
    client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)

    stored = db_session.execute(
        select(User).where(User.email == "mohamed@example.com")
    ).scalar_one()
    assert stored.password_hash != _VALID_PAYLOAD["password"]
    assert stored.password_hash.startswith("$argon2")


def test_register_password_hash_never_returned(client: TestClient, db_session: Session) -> None:
    """Password hash is never returned in the response."""
    response = client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)
    assert "password_hash" not in response.text
    assert "password" not in response.json()["data"]


def test_register_duplicate_email_different_casing_returns_409(
    client: TestClient, db_session: Session
) -> None:
    """Duplicate email with different casing returns 409."""
    client.post("/api/v1/auth/register", json=_VALID_PAYLOAD)

    duplicate = dict(_VALID_PAYLOAD, email="MOHAMED@EXAMPLE.COM", full_name="Someone Else")
    response = client.post("/api/v1/auth/register", json=duplicate)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_register_weak_password_returns_422(client: TestClient, db_session: Session) -> None:
    """A weak password returns 422."""
    payload = dict(_VALID_PAYLOAD, password="weak")
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422


def test_register_rejects_role_field(client: TestClient, db_session: Session) -> None:
    """A request containing `role` is rejected as an unknown field."""
    payload = dict(_VALID_PAYLOAD, role="administrator")
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
