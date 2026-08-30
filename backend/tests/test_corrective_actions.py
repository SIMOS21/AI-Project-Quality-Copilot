"""Task 007L corrective action management tests."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.agent import (
    AgentActionProposal,
    AgentActionStatus,
    AgentActionType,
    AgentAnalysisDepth,
    AgentMissionType,
    AgentRun,
    AgentRunStatus,
    AgentSeverity,
)
from app.models.user import UserRole
from tests.utils import auth_headers


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _project(client: TestClient, make_user):
    user, password = make_user(email="actions-owner@example.com", role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Corrective Action Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return user, token, uuid.UUID(response.json()["data"]["id"])


def test_manual_action_requires_evidence_before_completion(client, db_session, make_user) -> None:
    _, token, project_id = _project(client, make_user)
    created = client.post(
        f"/api/v1/projects/{project_id}/actions",
        headers=auth_headers(token),
        json={
            "title": "Mettre à jour le registre des risques",
            "description": "Actualiser les propriétaires et mesures de mitigation.",
            "priority": "p1",
            "owner_label": "Risk owner",
            "due_date": str(date.today() + timedelta(days=7)),
            "expected_result": "Registre validé",
            "closure_requirements": "PV de validation",
        },
    )
    assert created.status_code == 201, created.text
    action = created.json()["data"]
    assert action["status"] == "to_validate"

    for target in ("open", "in_progress"):
        response = client.post(
            f"/api/v1/projects/{project_id}/actions/{action['id']}/transition",
            headers=auth_headers(token),
            json={"status": target},
        )
        assert response.status_code == 200, response.text

    blocked = client.post(
        f"/api/v1/projects/{project_id}/actions/{action['id']}/transition",
        headers=auth_headers(token),
        json={"status": "completed"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "CORRECTIVE_ACTION_CLOSURE_EVIDENCE_REQUIRED"

    evidence = client.post(
        f"/api/v1/projects/{project_id}/actions/{action['id']}/evidence",
        headers=auth_headers(token),
        json={"kind": "note", "label": "PV approuvé", "note": "Validé en COPIL."},
    )
    assert evidence.status_code == 200, evidence.text
    assert len(evidence.json()["data"]["closure_evidence"]) == 1

    completed = client.post(
        f"/api/v1/projects/{project_id}/actions/{action['id']}/transition",
        headers=auth_headers(token),
        json={"status": "completed"},
    )
    assert completed.status_code == 200
    verified = client.post(
        f"/api/v1/projects/{project_id}/actions/{action['id']}/transition",
        headers=auth_headers(token),
        json={"status": "verified"},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["verified_at"]

    dashboard = client.get(
        f"/api/v1/projects/{project_id}/actions/dashboard",
        headers=auth_headers(token),
    )
    assert dashboard.status_code == 200
    assert dashboard.json()["data"]["verified"] == 1
    assert dashboard.json()["data"]["completion_rate_pct"] == 100.0


def test_import_agent_proposals_is_idempotent(client, db_session: Session, make_user) -> None:
    user, token, project_id = _project(client, make_user)
    run = AgentRun(
        project_id=project_id,
        initiated_by=user.id,
        status=AgentRunStatus.COMPLETED,
        mission_type=AgentMissionType.RISKS,
        analysis_depth=AgentAnalysisDepth.STANDARD,
        objective="Créer un plan d'actions correctives à partir des risques.",
        configuration={},
        plan=[],
        progress_pct=100,
    )
    db_session.add(run)
    db_session.flush()
    proposal = AgentActionProposal(
        run_id=run.id,
        project_id=project_id,
        title="Valider les responsabilités et la matrice RACI",
        description="Affecter un propriétaire à chaque action prioritaire.",
        rationale="Responsabilités à clarifier.",
        priority=AgentSeverity.HIGH,
        action_type=AgentActionType.CREATE_FOLLOW_UP_TASK,
        action_payload={
            "recommended_owner": "Sponsor / Chef de projet",
            "recommended_due_days": 14,
            "expected_result": "RACI approuvée",
            "closure_evidence": "Compte rendu de validation",
            "dependencies": ["Sponsor"],
            "risk_if_not_done": "Actions orphelines",
        },
        status=AgentActionStatus.PENDING,
    )
    db_session.add(proposal)
    db_session.commit()

    first = client.post(
        f"/api/v1/projects/{project_id}/actions/import-agent",
        headers=auth_headers(token),
        json={"run_id": str(run.id)},
    )
    assert first.status_code == 201, first.text
    assert first.json()["data"]["created"] == 1
    action = first.json()["data"]["actions"][0]
    assert action["priority"] == "p1"
    assert action["status"] == "to_validate"
    assert action["source_type"] == "agent_proposal"

    second = client.post(
        f"/api/v1/projects/{project_id}/actions/import-agent",
        headers=auth_headers(token),
        json={"run_id": str(run.id)},
    )
    assert second.status_code == 201, second.text
    assert second.json()["data"]["created"] == 0
    assert second.json()["data"]["skipped_existing"] == 1


def test_action_events_capture_human_workflow(client, db_session, make_user) -> None:
    _, token, project_id = _project(client, make_user)
    created = client.post(
        f"/api/v1/projects/{project_id}/actions",
        headers=auth_headers(token),
        json={"title": "Action auditable", "description": "Tester la piste d'audit."},
    ).json()["data"]
    client.post(
        f"/api/v1/projects/{project_id}/actions/{created['id']}/transition",
        headers=auth_headers(token),
        json={"status": "open", "comment": "Approuvée en revue."},
    )
    response = client.get(
        f"/api/v1/projects/{project_id}/actions/{created['id']}/events",
        headers=auth_headers(token),
    )
    assert response.status_code == 200
    event_types = [item["event_type"] for item in response.json()["data"]]
    assert "action_created" in event_types
    assert "status_changed" in event_types


def test_quality_manager_cannot_mutate_actions_without_project_membership_model(
    client: TestClient, make_user
) -> None:
    _, owner_token, project_id = _project(client, make_user)
    quality, password = make_user(
        email="actions-quality-rbac@example.com", role=UserRole.QUALITY_MANAGER
    )
    token = _login(client, quality.email, password)

    response = client.post(
        f"/api/v1/projects/{project_id}/actions",
        headers=auth_headers(token),
        json={
            "title": "Action interdite",
            "description": "Ce rôle n'a pas de projet visible dans le modèle actuel.",
            "priority": "p2",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"
    assert owner_token
