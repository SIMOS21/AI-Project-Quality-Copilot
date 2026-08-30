"""Task 007K evaluation and quality-intelligence regression tests."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.main import app
from app.models.agent import AgentFinding, AgentRun, AgentRunStatus, AgentSeverity
from app.models.data_quality import (
    DataQualityDimension,
    DataQualityFinding,
    DataQualityFindingStatus,
    DataQualityRun,
    DataQualityRunStatus,
    DataQualitySeverity,
)
from app.models.document import ChunkSourceKind, Document, DocumentChunk, DocumentType, DocumentVersion, ProcessingStatus
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def _project(client: TestClient, make_user: MakeUser, *, email: str) -> tuple[User, str, uuid.UUID]:
    user, password = make_user(email=email, role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Evaluation Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201
    return user, token, uuid.UUID(response.json()["data"]["id"])


@pytest.fixture
def evaluation_settings() -> Generator[Settings, None, None]:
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


def _seed_chunk(db: Session, *, project_id: uuid.UUID, user_id: uuid.UUID) -> tuple[Document, DocumentChunk]:
    document = Document(
        project_id=project_id,
        uploaded_by=user_id,
        original_filename="evidence-2024.txt",
        document_type=DocumentType.AUDIT_REPORT,
        current_version=1,
        is_active=True,
    )
    db.add(document)
    db.flush()
    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        stored_filename="evidence-2024.txt",
        mime_type="text/plain",
        file_extension=".txt",
        file_size_bytes=64,
        storage_path=f"{project_id}/{document.id}/v0001/evidence.txt",
        checksum_sha256="a" * 64,
        processing_status=ProcessingStatus.PROCESSED,
        extracted_text="The project milestone is delayed and requires a recovery plan.",
        extraction_metadata={"format": "txt"},
        extractor_version="txt:1",
        content_sha256="b" * 64,
        chunk_count=1,
    )
    db.add(version)
    db.flush()
    chunk = DocumentChunk(
        project_id=project_id,
        document_id=document.id,
        document_version_id=version.id,
        chunk_index=0,
        content="The project milestone is delayed and requires a recovery plan.",
        source_kind=ChunkSourceKind.TEXT,
        character_count=62,
        token_estimate=15,
    )
    db.add(chunk)
    db.commit()
    db.refresh(chunk)
    return document, chunk


def _seed_agent_finding(db: Session, *, project_id: uuid.UUID, user_id: uuid.UUID, document: Document, chunk: DocumentChunk) -> AgentRun:
    run = AgentRun(
        project_id=project_id,
        initiated_by=user_id,
        status=AgentRunStatus.COMPLETED,
        objective="Audit planning",
        plan=[],
        configuration={},
        progress_pct=100,
        completed_at=utcnow(),
    )
    db.add(run)
    db.flush()
    db.add(
        AgentFinding(
            run_id=run.id,
            project_id=project_id,
            category="planning",
            severity=AgentSeverity.HIGH,
            title="Retards et jalons à sécuriser",
            description="Un jalon est retardé.",
            analysis={"gap": "Écart entre le planning attendu et le jalon observé."},
            evidence=[
                {
                    "chunk_id": str(chunk.id),
                    "document_id": str(document.id),
                    "filename": document.original_filename,
                    "quote": chunk.content,
                }
            ],
        )
    )
    db.commit()
    return run


def test_quality_intelligence_keeps_uncovered_business_dimensions_unassessed(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    evaluation_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="quality-intel@example.com")
    document, chunk = _seed_chunk(db_session, project_id=project_id, user_id=user.id)
    _seed_agent_finding(db_session, project_id=project_id, user_id=user.id, document=document, chunk=chunk)

    quality_run = DataQualityRun(
        project_id=project_id,
        initiated_by=user.id,
        status=DataQualityRunStatus.COMPLETED,
        technical_score=92.0,
        total_checks=1,
        passed_checks=1,
        warning_checks=0,
        failed_checks=0,
        metrics={},
        thresholds={},
        completed_at=utcnow(),
    )
    db_session.add(quality_run)
    db_session.flush()
    db_session.add(
        DataQualityFinding(
            run_id=quality_run.id,
            project_id=project_id,
            document_id=document.id,
            document_version_id=chunk.document_version_id,
            rule_code="DQ_TEST",
            dimension=DataQualityDimension.COMPLETENESS,
            status=DataQualityFindingStatus.PASSED,
            severity=DataQualitySeverity.INFO,
            message="Document complete.",
        )
    )
    db_session.commit()

    response = client.get(
        f"/api/v1/projects/{project_id}/evaluation/quality-intelligence",
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert body["technical_score"] == 92.0
    assert body["documentary_score"] == 100.0
    planning = next(item for item in body["dimensions"] if item["key"] == "planning")
    governance = next(item for item in body["dimensions"] if item["key"] == "governance")
    assert planning["score"] == 40.0
    assert planning["evidence_count"] == 1
    assert governance["score"] is None
    assert governance["status"] == "not_assessed"


def test_evaluation_bootstraps_cases_from_latest_agent_and_persists_metrics(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    evaluation_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(client, make_user, email="benchmark@example.com")
    document, chunk = _seed_chunk(db_session, project_id=project_id, user_id=user.id)
    _seed_agent_finding(db_session, project_id=project_id, user_id=user.id, document=document, chunk=chunk)

    context = SimpleNamespace(chunk=chunk, document=document)
    result = SimpleNamespace(context=context)

    def fake_search_project(*_args, mode, rerank, **_kwargs):
        return SimpleNamespace(
            results=[result],
            elapsed_ms=12.0 if mode.value == "lexical" else 18.0,
            rerank_provider="local_overlap" if rerank else None,
            rerank_model="local-overlap-v1" if rerank else None,
        )

    monkeypatch.setattr("app.services.evaluation_service.search_project", fake_search_project)

    response = client.post(
        f"/api/v1/projects/{project_id}/evaluation/runs",
        headers=auth_headers(token),
        json={"bootstrap_from_latest_agent": True, "top_k": 10, "candidate_k": 20},
    )
    assert response.status_code == 201, response.text
    body = response.json()["data"]
    assert body["suite_source"] == "agent_evidence_regression"
    assert body["case_count"] == 1
    assert body["configuration"]["metric_definition_version"] == "007K.2-agent-document-relevance-v1"
    assert body["cases"][0]["relevance_unit"] == "document"
    assert body["cases"][0]["relevant_chunk_ids"] == []
    assert body["cases"][0]["relevant_document_ids"] == [str(document.id)]
    assert len(body["retrieval_metrics"]) == 4
    assert body["retrieval_metrics"][0]["hit_rate_at_10"] == 100.0
    assert body["retrieval_metrics"][0]["recall_at_10"] == 100.0

    latest = client.get(
        f"/api/v1/projects/{project_id}/evaluation/runs/latest",
        headers=auth_headers(token),
    )
    assert latest.status_code == 200
    assert latest.json()["data"]["id"] == body["id"]

    report = client.get(
        f"/api/v1/projects/{project_id}/evaluation/runs/{body['id']}/report",
        headers=auth_headers(token),
    )
    assert report.status_code == 200
    assert "attachment" in report.headers["content-disposition"]


def test_empty_bootstrap_suite_is_explicit(
    client: TestClient,
    make_user: MakeUser,
    evaluation_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="empty-benchmark@example.com")
    response = client.post(
        f"/api/v1/projects/{project_id}/evaluation/runs",
        headers=auth_headers(token),
        json={"bootstrap_from_latest_agent": True},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EVALUATION_SUITE_EMPTY"
