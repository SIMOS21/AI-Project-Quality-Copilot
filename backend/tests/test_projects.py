"""Tests for /api/v1/projects — creation, authorization, listing, updates, archiving."""

import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["data"]["access_token"]
    return token


def _create_project(
    client: TestClient,
    token: str,
    *,
    name: str = "Automotive Alpha",
    description: str | None = "Quality review project",
    status: str | None = None,
) -> dict:
    body: dict = {"name": name}
    if description is not None:
        body["description"] = description
    if status is not None:
        body["status"] = status
    response = client.post("/api/v1/projects", json=body, headers=auth_headers(token))
    return response


# --- Creation (items 1-9) ---


def test_project_defaults(client: TestClient, make_user: MakeUser) -> None:
    """A newly created project has the expected defaults."""
    pm, pm_password = make_user(
        email="defaults-pm@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    token = _login(client, pm.email, pm_password)

    response = _create_project(client, token, description=None)

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["status"] == "draft"
    assert data["knowledge_base_version"] == 1
    assert data.get("description") is None


def test_invalid_status_rejected(client: TestClient, make_user: MakeUser) -> None:
    """An unsupported status value is rejected with 422."""
    pm, pm_password = make_user(
        email="badstatus-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)

    response = client.post(
        "/api/v1/projects",
        json={"name": "Bad Status Project", "status": "not_a_real_status"},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_administrator_can_create(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can create a project."""
    admin, admin_password = make_user(
        email="create-admin@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    token = _login(client, admin.email, admin_password)

    response = _create_project(client, token)

    assert response.status_code == 201


def test_project_manager_can_create(client: TestClient, make_user: MakeUser) -> None:
    """A project manager can create a project."""
    pm, pm_password = make_user(
        email="create-pm@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    token = _login(client, pm.email, pm_password)

    response = _create_project(client, token)

    assert response.status_code == 201


def test_quality_manager_cannot_create(client: TestClient, make_user: MakeUser) -> None:
    """A quality manager cannot create a project."""
    qm, qm_password = make_user(
        email="create-qm@example.com", password="StrongPassword123", role=UserRole.QUALITY_MANAGER
    )
    token = _login(client, qm.email, qm_password)

    response = _create_project(client, token)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"


def test_project_member_cannot_create(client: TestClient, make_user: MakeUser) -> None:
    """A project member cannot create a project."""
    member, member_password = make_user(
        email="create-member@example.com", password="StrongPassword123"
    )
    token = _login(client, member.email, member_password)

    response = _create_project(client, token)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"


def test_owner_comes_from_authenticated_user(client: TestClient, make_user: MakeUser) -> None:
    """The project owner is always the authenticated caller."""
    pm, pm_password = make_user(
        email="owner-pm@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    token = _login(client, pm.email, pm_password)

    response = _create_project(client, token)

    assert response.json()["data"]["owner_id"] == str(pm.id)


def test_client_supplied_owner_rejected(client: TestClient, make_user: MakeUser) -> None:
    """A client-supplied owner_id is rejected as an unknown field."""
    pm, pm_password = make_user(
        email="owner-reject-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)

    response = client.post(
        "/api/v1/projects",
        json={"name": "Sneaky Project", "owner_id": "11111111-1111-1111-1111-111111111111"},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_archived_create_rejected(client: TestClient, make_user: MakeUser) -> None:
    """A project cannot be created with status=archived."""
    pm, pm_password = make_user(
        email="archived-create-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)

    response = _create_project(client, token, status="archived")

    assert response.status_code == 422


# --- Listing (items 10-15) ---


def test_administrator_sees_all_projects(client: TestClient, make_user: MakeUser) -> None:
    """An administrator sees every project, regardless of owner."""
    admin, admin_password = make_user(
        email="list-admin@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    pm_a, pm_a_password = make_user(
        email="list-pm-a@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    pm_b, pm_b_password = make_user(
        email="list-pm-b@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    _create_project(client, _login(client, pm_a.email, pm_a_password), name="PM A Project")
    _create_project(client, _login(client, pm_b.email, pm_b_password), name="PM B Project")

    token = _login(client, admin.email, admin_password)
    response = client.get("/api/v1/projects", headers=auth_headers(token))

    assert response.status_code == 200
    assert response.json()["meta"]["total"] == 2


def test_project_manager_sees_only_owned_projects(client: TestClient, make_user: MakeUser) -> None:
    """A project manager sees only their own projects."""
    pm_a, pm_a_password = make_user(
        email="scoped-pm-a@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    pm_b, pm_b_password = make_user(
        email="scoped-pm-b@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    _create_project(client, _login(client, pm_a.email, pm_a_password), name="A's Project")
    _create_project(client, _login(client, pm_b.email, pm_b_password), name="B's Project")

    token = _login(client, pm_a.email, pm_a_password)
    response = client.get("/api/v1/projects", headers=auth_headers(token))

    body = response.json()
    assert body["meta"]["total"] == 1
    assert body["data"][0]["name"] == "A's Project"


def test_other_roles_get_empty_lists(client: TestClient, make_user: MakeUser) -> None:
    """Quality managers and project members get an empty list, not 403."""
    pm, pm_password = make_user(
        email="empty-list-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    _create_project(client, _login(client, pm.email, pm_password))

    qm, qm_password = make_user(
        email="empty-list-qm@example.com",
        password="StrongPassword123",
        role=UserRole.QUALITY_MANAGER,
    )
    member, member_password = make_user(
        email="empty-list-member@example.com", password="StrongPassword123"
    )

    for email, password in ((qm.email, qm_password), (member.email, member_password)):
        token = _login(client, email, password)
        response = client.get("/api/v1/projects", headers=auth_headers(token))
        assert response.status_code == 200
        assert response.json()["data"] == []
        assert response.json()["meta"]["total"] == 0


def test_search_works(client: TestClient, make_user: MakeUser) -> None:
    """Search matches project name and description, case-insensitively."""
    admin, admin_password = make_user(
        email="search-admin@example.com", password="StrongPassword123", role=UserRole.ADMINISTRATOR
    )
    token = _login(client, admin.email, admin_password)
    _create_project(client, token, name="Automotive Alpha", description="Brake system review")
    _create_project(client, token, name="Aerospace Beta", description="Fuselage inspection")

    response = client.get("/api/v1/projects?search=brake", headers=auth_headers(token))
    body = response.json()
    assert body["meta"]["total"] == 1
    assert body["data"][0]["name"] == "Automotive Alpha"

    response = client.get("/api/v1/projects?search=AEROSPACE", headers=auth_headers(token))
    body = response.json()
    assert body["meta"]["total"] == 1
    assert body["data"][0]["name"] == "Aerospace Beta"


def test_status_filter_works(client: TestClient, make_user: MakeUser) -> None:
    """The status filter returns only matching projects."""
    admin, admin_password = make_user(
        email="statusfilter-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    token = _login(client, admin.email, admin_password)
    _create_project(client, token, name="Draft Project")
    active_response = _create_project(client, token, name="Active Project", status="active")
    assert active_response.status_code == 201

    response = client.get("/api/v1/projects?status=active", headers=auth_headers(token))
    body = response.json()
    assert body["meta"]["total"] == 1
    assert body["data"][0]["name"] == "Active Project"


def test_pagination_is_correct(client: TestClient, make_user: MakeUser) -> None:
    """Pagination metadata (page, page_size, total, pages) is correct."""
    admin, admin_password = make_user(
        email="paginate-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    token = _login(client, admin.email, admin_password)
    for i in range(5):
        _create_project(client, token, name=f"Project {i}")

    response = client.get("/api/v1/projects?page=1&page_size=2", headers=auth_headers(token))
    meta = response.json()["meta"]
    assert meta["page"] == 1
    assert meta["page_size"] == 2
    assert meta["total"] == 5
    assert meta["pages"] == 3
    assert len(response.json()["data"]) == 2


# --- Read (items 16-18) ---


def test_owner_can_read_own_project(client: TestClient, make_user: MakeUser) -> None:
    """The owner can read their own project."""
    pm, pm_password = make_user(
        email="read-owner-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.get(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 200


def test_administrator_can_read_any_project(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can read any project."""
    pm, pm_password = make_user(
        email="read-any-pm@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    admin, admin_password = make_user(
        email="read-any-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    token = _login(client, admin.email, admin_password)

    response = client.get(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 200


def test_other_user_receives_404_on_read(client: TestClient, make_user: MakeUser) -> None:
    """A user who doesn't own the project (and isn't an administrator) gets 404."""
    pm, pm_password = make_user(
        email="read-404-pm@example.com", password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    other_pm, other_pm_password = make_user(
        email="read-404-other@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, other_pm.email, other_pm_password)

    response = client.get(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


# --- Update (items 19-25) ---


def test_owner_can_update_own_project(client: TestClient, make_user: MakeUser) -> None:
    """The owner can update their own project."""
    pm, pm_password = make_user(
        email="update-owner-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"name": "Renamed Project"},
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Renamed Project"


def test_administrator_can_update_any_project(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can update any project."""
    pm, pm_password = make_user(
        email="update-any-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    admin, admin_password = make_user(
        email="update-any-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    token = _login(client, admin.email, admin_password)

    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"description": "Updated by admin"},
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["data"]["description"] == "Updated by admin"


def test_other_user_receives_404_on_update(client: TestClient, make_user: MakeUser) -> None:
    """A user who doesn't own the project (and isn't an administrator) gets 404 on update."""
    pm, pm_password = make_user(
        email="update-404-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    other_pm, other_pm_password = make_user(
        email="update-404-other@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, other_pm.email, other_pm_password)

    response = client.patch(
        f"/api/v1/projects/{project_id}", json={"name": "Hijacked"}, headers=auth_headers(token)
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_empty_update_rejected(client: TestClient, make_user: MakeUser) -> None:
    """An empty update body is rejected with 422."""
    pm, pm_password = make_user(
        email="empty-update-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.patch(f"/api/v1/projects/{project_id}", json={}, headers=auth_headers(token))

    assert response.status_code == 422


def test_owner_and_kb_version_cannot_be_changed(
    client: TestClient, make_user: MakeUser, db_session: Session
) -> None:
    """owner_id and knowledge_base_version cannot be changed via PATCH."""
    pm, pm_password = make_user(
        email="immutable-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"name": "Still Mine", "knowledge_base_version": 99},
        headers=auth_headers(token),
    )
    assert response.status_code == 422

    stored = db_session.get(Project, uuid.UUID(project_id))
    assert stored is not None
    assert stored.owner_id == pm.id
    assert stored.knowledge_base_version == 1


def test_archived_project_cannot_be_updated(client: TestClient, make_user: MakeUser) -> None:
    """An archived project cannot be updated (409 PROJECT_ARCHIVED)."""
    pm, pm_password = make_user(
        email="archived-update-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]
    client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    response = client.patch(
        f"/api/v1/projects/{project_id}", json={"name": "Too Late"}, headers=auth_headers(token)
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROJECT_ARCHIVED"


def test_patch_cannot_set_archived(client: TestClient, make_user: MakeUser) -> None:
    """PATCH cannot move a project's status to archived."""
    pm, pm_password = make_user(
        email="patch-archive-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.patch(
        f"/api/v1/projects/{project_id}", json={"status": "archived"}, headers=auth_headers(token)
    )

    assert response.status_code == 422


# --- Archive (items 26-30) ---


def test_owner_can_archive(client: TestClient, make_user: MakeUser) -> None:
    """The owner can archive their own project."""
    pm, pm_password = make_user(
        email="archive-owner-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    response = client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 204


def test_administrator_can_archive(client: TestClient, make_user: MakeUser) -> None:
    """An administrator can archive any project."""
    pm, pm_password = make_user(
        email="archive-any-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    admin, admin_password = make_user(
        email="archive-any-admin@example.com",
        password="StrongPassword123",
        role=UserRole.ADMINISTRATOR,
    )
    token = _login(client, admin.email, admin_password)

    response = client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 204


def test_other_user_receives_404_on_archive(client: TestClient, make_user: MakeUser) -> None:
    """A user who doesn't own the project (and isn't an administrator) gets 404 on archive."""
    pm, pm_password = make_user(
        email="archive-404-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    project_id = _create_project(client, _login(client, pm.email, pm_password)).json()["data"]["id"]

    other_pm, other_pm_password = make_user(
        email="archive-404-other@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, other_pm.email, other_pm_password)

    response = client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_archive_is_soft(client: TestClient, make_user: MakeUser, db_session: Session) -> None:
    """Archiving sets status=archived and never deletes the row."""
    pm, pm_password = make_user(
        email="soft-archive-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    stored = db_session.get(Project, uuid.UUID(project_id))
    assert stored is not None
    assert stored.status == ProjectStatus.ARCHIVED


def test_archive_is_idempotent(client: TestClient, make_user: MakeUser) -> None:
    """Archiving an already-archived project succeeds again with 204."""
    pm, pm_password = make_user(
        email="idempotent-archive-pm@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    token = _login(client, pm.email, pm_password)
    project_id = _create_project(client, token).json()["data"]["id"]

    first = client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))
    second = client.delete(f"/api/v1/projects/{project_id}", headers=auth_headers(token))

    assert first.status_code == 204
    assert second.status_code == 204
