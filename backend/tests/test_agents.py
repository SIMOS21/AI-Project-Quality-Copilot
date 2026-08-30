"""Controlled quality-agent API tests."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.main import app
from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentType,
    DocumentVersion,
    ProcessingStatus,
)
from app.models.user import User, UserRole
from app.services.agent_service import AGENT_FINDING_MIN_CONFIDENCE
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _project(
    client: TestClient,
    make_user: MakeUser,
    *,
    email: str = "agent-pm@example.com",
) -> tuple[User, str, uuid.UUID]:
    user, password = make_user(email=email, role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Agent Quality Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return user, token, uuid.UUID(response.json()["data"]["id"])




def _seed_document(
    db: Session,
    *,
    project_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    filename: str,
    content: str,
) -> None:
    document = Document(
        project_id=project_id,
        uploaded_by=uploaded_by,
        original_filename=filename,
        document_type=DocumentType.OTHER,
        current_version=1,
        is_active=True,
    )
    db.add(document)
    db.flush()
    checksum = hashlib.sha256(content.encode()).hexdigest()
    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        stored_filename=filename,
        mime_type="text/plain",
        file_extension=".txt",
        file_size_bytes=len(content.encode()),
        storage_path=f"{project_id}/{document.id}/v0001/{filename}",
        checksum_sha256=checksum,
        processing_status=ProcessingStatus.PROCESSED,
        extracted_text=content,
        extraction_metadata={"format": "txt"},
        extractor_version="txt:1",
        content_sha256=checksum,
        chunk_count=1,
    )
    db.add(version)
    db.flush()
    db.add(
        DocumentChunk(
            project_id=project_id,
            document_id=document.id,
            document_version_id=version.id,
            chunk_index=0,
            content=content,
            source_kind=ChunkSourceKind.PAGE,
            page_number=1,
            section_title="Suivi longitudinal",
            character_count=len(content),
            token_estimate=max(1, len(content) // 4),
        )
    )
    db.commit()


@pytest.fixture
def agent_settings() -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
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


def test_project_manager_can_run_read_only_agent(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user)

    response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={"objective": "Analyser les risques et proposer des actions sourcées."},
    )

    assert response.status_code == 201, response.text
    detail = response.json()["data"]
    assert detail["run"]["status"] == "completed"
    assert detail["run"]["provider"] in {"local_grounded", "deterministic_fallback"}
    assert len(detail["tool_calls"]) == 4
    assert any(item["event_type"] == "run_completed" for item in detail["audit_events"])
    assert any(item["status"] == "pending" for item in detail["actions"])


def test_quality_manager_cannot_start_agent_without_project_membership_model(
    client: TestClient,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    _owner, owner_token, project_id = _project(
        client, make_user, email="owner-agent-quality-rbac@example.com"
    )
    quality, password = make_user(
        email="quality-agent-rbac@example.com", role=UserRole.QUALITY_MANAGER
    )
    token = _login(client, quality.email, password)

    response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={"objective": "Analyser les risques du projet."},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"
    assert owner_token


def test_project_member_cannot_start_agent(
    client: TestClient,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    _owner, owner_token, project_id = _project(client, make_user, email="owner-agent@example.com")
    member, password = make_user(email="member-agent@example.com", role=UserRole.PROJECT_MEMBER)
    token = _login(client, member.email, password)

    response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={"objective": "Analyser ce projet sans modifier les données."},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"
    assert owner_token


def test_action_decision_is_human_audited_and_not_repeatable(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="decision-agent@example.com")
    run_response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={"objective": "Identifier les écarts et proposer des actions prioritaires."},
    )
    assert run_response.status_code == 201, run_response.text
    detail = run_response.json()["data"]
    run_id = detail["run"]["id"]
    action_id = detail["actions"][0]["id"]

    decision = client.patch(
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/decision",
        headers=auth_headers(token),
        json={"decision": "approved", "comment": "Validé pour la prochaine revue."},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["data"]["status"] == "approved"
    assert decision.json()["data"]["decided_by"] is not None

    repeated = client.patch(
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/decision",
        headers=auth_headers(token),
        json={"decision": "rejected"},
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "AGENT_ACTION_ALREADY_DECIDED"

    loaded = client.get(
        f"/api/v1/projects/{project_id}/agents/runs/{run_id}",
        headers=auth_headers(token),
    )
    assert loaded.status_code == 200
    audit = loaded.json()["data"]["audit_events"]
    assert any(
        event["event_type"] == "action_decided"
        and event["event_data"]["execution_performed"] is False
        for event in audit
    )


def test_agent_run_is_project_scoped(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    _owner_a, token_a, project_a = _project(client, make_user, email="scope-agent-a@example.com")
    _owner_b, token_b, project_b = _project(client, make_user, email="scope-agent-b@example.com")

    run_response = client.post(
        f"/api/v1/projects/{project_a}/agents/runs",
        headers=auth_headers(token_a),
        json={"objective": "Analyser les risques documentaires du projet A."},
    )
    assert run_response.status_code == 201
    run_id = run_response.json()["data"]["run"]["id"]

    response = client.get(
        f"/api/v1/projects/{project_b}/agents/runs/{run_id}",
        headers=auth_headers(token_b),
    )
    assert response.status_code == 404


def test_longitudinal_agent_covers_multiple_project_periods(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    agent_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="longitudinal-agent@example.com",
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="programme-initial-2017.txt",
        content=(
            "En 2017, la cible initiale prévoit une notation de crédit et un "
            "organigramme entièrement opérationnel."
        ),
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="aide-memoire-2025.txt",
        content=(
            "En 2025, la notation de crédit est retardée et plusieurs postes "
            "de décision restent vacants."
        ),
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="restructuration-2026.txt",
        content=(
            "En 2026, une restructuration annule un résultat et réalloue le "
            "budget; un plan de rattrapage est requis."
        ),
    )

    response = client.post(
        f"/api/v1/projects/{project_id}/agents/runs",
        headers=auth_headers(token),
        json={
            "objective": (
                "Comparer les engagements initiaux de 2017 à la situation de "
                "2026, identifier les retards et restructurations."
            )
        },
    )

    assert response.status_code == 201, response.text
    detail = response.json()["data"]
    evidence_tool = next(
        item
        for item in detail["tool_calls"]
        if item["tool_name"] == "document_evidence_search"
    )
    assert evidence_tool["output_summary"]["documents_covered"] >= 3
    expected_documents = {
        "programme-initial-2017.txt",
        "aide-memoire-2025.txt",
        "restructuration-2026.txt",
    }
    assert expected_documents.issubset(
        set(evidence_tool["output_summary"]["document_names"])
    )

    # Task 008 confidence hardening deliberately separates retrieval coverage
    # from publication: weak or non-corroborated evidence may be retrieved but
    # must not be promoted merely to make every period appear in a finding.
    published_filenames = {
        evidence["filename"]
        for finding in detail["findings"]
        for evidence in finding["evidence"]
        if evidence.get("kind") == "document_chunk"
    }
    assert published_filenames.issubset(expected_documents)
    for finding in detail["findings"]:
        confidence = (finding.get("analysis") or {}).get("confidence")
        if confidence is not None:
            assert confidence >= AGENT_FINDING_MIN_CONFIDENCE
