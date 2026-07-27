"""Tests for administrator-only user management endpoints (RBAC).

A note on "last active administrator" testing: reaching that guard
through the live HTTP + RBAC stack with a *different* acting admin is
not actually possible to construct deterministically — `require_administrator`
only lets an active administrator through, so whenever the acting
admin differs from the target, the acting admin is themselves counted
as a second active administrator, meaning the count can never be `<= 1`
in that scenario. The only single-admin scenario reachable via the API
is a sole administrator targeting *themselves*, which the separate
`CANNOT_MODIFY_SELF` check already blocks first. The guard therefore
exists as defense-in-depth (e.g. against future removal of the
self-check, or a race between concurrent requests) and is tested
directly against the service layer, which is where the logic lives.
"""

import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.user import User, UserRole
from app.services.user_service import (
    LastActiveAdministratorError,
    change_role,
    change_status,
)
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["data"]["access_token"]
    return token


def test_administrator_can_list_users(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can list users."""
    admin, admin_password = make_user(
        email="admin1@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    make_user(email="member1@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.get("/api/v1/users", headers=auth_headers(token))

    assert response.status_code == 200
    assert response.json()["meta"]["total"] >= 2


def test_project_member_cannot_list_users(client: TestClient, make_user: MakeUser) -> None:
    """A project member cannot list users."""
    member, password = make_user(email="member2@example.com", password="StrongPassword123")

    token = _login(client, member.email, password)
    response = client.get("/api/v1/users", headers=auth_headers(token))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"


def test_administrator_can_get_single_user(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can fetch a single user by id."""
    admin, admin_password = make_user(
        email="admin1b@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    target, _ = make_user(email="target0@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.get(f"/api/v1/users/{target.id}", headers=auth_headers(token))

    assert response.status_code == 200
    assert response.json()["data"]["email"] == target.email


def test_get_single_user_not_found_returns_404(client: TestClient, make_user: MakeUser) -> None:
    """A non-existent user id returns 404 USER_NOT_FOUND."""
    admin, admin_password = make_user(
        email="admin1c@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )

    token = _login(client, admin.email, admin_password)
    response = client.get(f"/api/v1/users/{uuid.uuid4()}", headers=auth_headers(token))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "USER_NOT_FOUND"


def test_administrator_can_change_another_users_role(
    client: TestClient, make_user: MakeUser
) -> None:
    """An administrator can change another user's role."""
    admin, admin_password = make_user(
        email="admin2@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    target, _ = make_user(email="target1@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.patch(
        f"/api/v1/users/{target.id}/role",
        json={"role": "quality_manager"},
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["data"]["role"] == "quality_manager"


def test_administrator_cannot_change_own_role(client: TestClient, make_user: MakeUser) -> None:
    """An administrator cannot change their own role through this endpoint."""
    admin, admin_password = make_user(
        email="admin3@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    # A second administrator exists purely so this test isolates the
    # self-modification rule from the separate last-admin rule.
    make_user(
        email="admin3b@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )

    token = _login(client, admin.email, admin_password)
    response = client.patch(
        f"/api/v1/users/{admin.id}/role",
        json={"role": "quality_manager"},
        headers=auth_headers(token),
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CANNOT_MODIFY_SELF"


def test_unsupported_role_returns_422(client: TestClient, make_user: MakeUser) -> None:
    """An unsupported role value is rejected with 422."""
    admin, admin_password = make_user(
        email="admin3c@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    target, _ = make_user(email="target1b@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.patch(
        f"/api/v1/users/{target.id}/role",
        json={"role": "super_admin"},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_administrator_can_deactivate_another_user(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can deactivate another user."""
    admin, admin_password = make_user(
        email="admin4@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    target, _ = make_user(email="target2@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.patch(
        f"/api/v1/users/{target.id}/status",
        json={"is_active": False},
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["data"]["is_active"] is False


def test_administrator_cannot_deactivate_self(client: TestClient, make_user: MakeUser) -> None:
    """An administrator cannot deactivate their own account."""
    admin, admin_password = make_user(
        email="admin5@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    make_user(
        email="admin5b@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )

    token = _login(client, admin.email, admin_password)
    response = client.patch(
        f"/api/v1/users/{admin.id}/status",
        json={"is_active": False},
        headers=auth_headers(token),
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CANNOT_MODIFY_SELF"


def test_inactive_user_fails_future_authenticated_requests(
    client: TestClient, make_user: MakeUser
) -> None:
    """A deactivated user's existing session can no longer authenticate."""
    admin, admin_password = make_user(
        email="admin5c@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    target, target_password = make_user(email="target2b@example.com", password="StrongPassword123")

    target_token = _login(client, target.email, target_password)

    admin_token = _login(client, admin.email, admin_password)
    deactivate = client.patch(
        f"/api/v1/users/{target.id}/status",
        json={"is_active": False},
        headers=auth_headers(admin_token),
    )
    assert deactivate.status_code == 200

    response = client.get("/api/v1/auth/me", headers=auth_headers(target_token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_pagination_metadata_is_correct(client: TestClient, make_user: MakeUser) -> None:
    """Pagination metadata (page, page_size, total, pages) is correct."""
    admin, admin_password = make_user(
        email="paginator@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    for i in range(5):
        make_user(email=f"paged{i}@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.get("/api/v1/users?page=1&page_size=3", headers=auth_headers(token))

    body = response.json()
    meta = body["meta"]
    assert meta["page"] == 1
    assert meta["page_size"] == 3
    assert meta["total"] >= 6  # admin + 5 members
    assert meta["pages"] >= 2
    assert len(body["data"]) == 3


def test_user_list_response_never_exposes_password_hash(
    client: TestClient, make_user: MakeUser
) -> None:
    """The user list response never exposes password_hash."""
    admin, admin_password = make_user(
        email="nohash@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    make_user(email="nohash2@example.com", password="StrongPassword123")

    token = _login(client, admin.email, admin_password)
    response = client.get("/api/v1/users", headers=auth_headers(token))

    assert response.status_code == 200
    assert "password_hash" not in response.text


# --- Administrator mutation hardening ---


def test_inactive_actor_is_rejected_after_lock(make_user: MakeUser, db_session: Session) -> None:
    """A stale actor that lost administrator access cannot mutate users."""
    from app.services.user_service import AdministratorAuthorizationChangedError

    actor, _ = make_user(
        email="stale-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
        is_active=False,
    )
    target, _ = make_user(email="stale-target@example.com", password="StrongPassword123")

    with pytest.raises(AdministratorAuthorizationChangedError):
        change_status(db_session, actor=actor, target_user_id=target.id, is_active=False)


def test_demoted_actor_is_rejected_after_lock(make_user: MakeUser, db_session: Session) -> None:
    """A stale actor whose role changed cannot continue an admin mutation."""
    from app.services.user_service import AdministratorAuthorizationChangedError

    actor, _ = make_user(
        email="demoted-admin@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MEMBER,
    )
    target, _ = make_user(email="demoted-target@example.com", password="StrongPassword123")

    with pytest.raises(AdministratorAuthorizationChangedError):
        change_role(
            db_session,
            actor=actor,
            target_user_id=target.id,
            new_role=UserRole.QUALITY_MANAGER,
        )


def test_last_active_administrator_guard_branch(
    make_user: MakeUser, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The defense-in-depth last-admin branch still rejects the mutation."""
    from unittest.mock import MagicMock

    import app.services.user_service as service

    actor, _ = make_user(
        email="guard-actor@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    target, _ = make_user(
        email="guard-target@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    repo = MagicMock()
    repo.count_active_administrators.return_value = 1
    monkeypatch.setattr(
        service, "_load_locked_users", lambda *args, **kwargs: (repo, actor, target)
    )

    with pytest.raises(LastActiveAdministratorError):
        change_role(
            db_session,
            actor=actor,
            target_user_id=target.id,
            new_role=UserRole.PROJECT_MEMBER,
        )


def test_demoting_one_of_two_active_administrators_is_allowed(
    client: TestClient, make_user: MakeUser
) -> None:
    """With two active administrators, demoting one (not self) is allowed."""
    admin_a, admin_a_password = make_user(
        email="two-admins-a@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    admin_b, _ = make_user(
        email="two-admins-b@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )

    token = _login(client, admin_a.email, admin_a_password)
    response = client.patch(
        f"/api/v1/users/{admin_b.id}/role",
        json={"role": "project_manager"},
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["data"]["role"] == "project_manager"
