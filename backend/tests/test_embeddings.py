"""Embedding provider abstraction, incremental indexing, and API tests."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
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
from app.models.embedding import ChunkEmbedding, EmbeddingRun, EmbeddingRunStatus
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def _project(
    client: TestClient,
    make_user: MakeUser,
    *,
    email: str,
) -> tuple[User, str, uuid.UUID]:
    user, password = make_user(email=email, role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Embedding Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201
    return user, token, uuid.UUID(response.json()["data"]["id"])


@pytest.fixture
def embedding_settings() -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        embedding_batch_size=2,
        embedding_max_chunks_per_run=50,
        embedding_max_input_chars=20_000,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _seed_document(
    db: Session,
    *,
    project_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    filename: str = "quality.txt",
    contents: tuple[str, ...] = ("Project owner Alice", "Risk mitigation Bob"),
    processing_status: ProcessingStatus = ProcessingStatus.PROCESSED,
    is_active: bool = True,
) -> tuple[Document, DocumentVersion]:
    document = Document(
        project_id=project_id,
        uploaded_by=uploaded_by,
        original_filename=filename,
        document_type=DocumentType.OTHER,
        current_version=1,
        is_active=is_active,
    )
    db.add(document)
    db.flush()
    full_text = "\n".join(contents)
    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        stored_filename="source.txt",
        mime_type="text/plain",
        file_extension=".txt",
        file_size_bytes=max(len(full_text.encode()), 1),
        storage_path=f"{project_id}/{document.id}/v0001/source.txt",
        checksum_sha256=hashlib.sha256(full_text.encode()).hexdigest(),
        processing_status=processing_status,
        extracted_text=full_text if processing_status == ProcessingStatus.PROCESSED else None,
        extraction_metadata={"format": "txt"}
        if processing_status == ProcessingStatus.PROCESSED
        else None,
        extractor_version="txt:1" if processing_status == ProcessingStatus.PROCESSED else None,
        content_sha256=hashlib.sha256(full_text.encode()).hexdigest()
        if processing_status == ProcessingStatus.PROCESSED
        else None,
        chunk_count=len(contents) if processing_status == ProcessingStatus.PROCESSED else 0,
    )
    db.add(version)
    db.flush()
    if processing_status == ProcessingStatus.PROCESSED:
        for index, content in enumerate(contents):
            db.add(
                DocumentChunk(
                    project_id=project_id,
                    document_id=document.id,
                    document_version_id=version.id,
                    chunk_index=index,
                    content=content,
                    source_kind=ChunkSourceKind.TEXT,
                    character_count=len(content),
                    token_estimate=max(1, len(content) // 4),
                )
            )
    db.commit()
    return document, version


def _run(client: TestClient, token: str, project_id: uuid.UUID, payload: dict | None = None):
    return client.post(
        f"/api/v1/projects/{project_id}/embeddings/runs",
        headers=auth_headers(token),
        json=payload or {},
    )


def test_project_indexing_persists_1024_dimension_vectors_and_status(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="embed@example.com")
    _seed_document(db_session, project_id=project_id, uploaded_by=user.id)

    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    run = response.json()["data"]
    assert run["status"] == "completed"
    assert run["total_chunks"] == 2
    assert run["embedded_chunks"] == 2
    assert run["skipped_chunks"] == 0

    rows = list(db_session.scalars(select(ChunkEmbedding)))
    assert len(rows) == 2
    assert all(len(row.embedding) == 1024 for row in rows)

    status = client.get(
        f"/api/v1/projects/{project_id}/embeddings/status",
        headers=auth_headers(token),
    )
    assert status.status_code == 200
    data = status.json()["data"]
    assert data["provider"] == "local_hash"
    assert data["provider_configured"] is True
    assert data["eligible_chunks"] == 2
    assert data["indexed_chunks"] == 2
    assert data["pending_chunks"] == 0
    assert data["coverage_pct"] == 100.0


def test_incremental_run_skips_unchanged_chunks(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="incremental@example.com")
    _seed_document(db_session, project_id=project_id, uploaded_by=user.id)
    first = _run(client, token, project_id)
    assert first.status_code == 201

    second = _run(client, token, project_id)
    assert second.status_code == 201
    data = second.json()["data"]
    assert data["embedded_chunks"] == 0
    assert data["skipped_chunks"] == 2
    assert db_session.query(ChunkEmbedding).count() == 2


def test_force_reindex_reuses_rows_and_updates_run_reference(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="force@example.com")
    _seed_document(db_session, project_id=project_id, uploaded_by=user.id)
    first = _run(client, token, project_id)
    first_run_id = first.json()["data"]["id"]

    forced = _run(client, token, project_id, {"force": True})
    assert forced.status_code == 201
    data = forced.json()["data"]
    assert data["embedded_chunks"] == 2
    assert data["skipped_chunks"] == 0
    assert data["id"] != first_run_id
    rows = list(db_session.scalars(select(ChunkEmbedding)))
    assert len(rows) == 2
    assert all(str(row.run_id) == data["id"] for row in rows)


def test_scoped_unprocessed_document_is_rejected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="unprocessed@example.com")
    document, _ = _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        processing_status=ProcessingStatus.UPLOADED,
    )
    response = _run(client, token, project_id, {"document_id": str(document.id)})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMBEDDING_DOCUMENT_NOT_PROCESSED"


def test_unknown_scoped_document_is_not_found(
    client: TestClient,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="missing-doc@example.com")
    response = _run(client, token, project_id, {"document_id": str(uuid.uuid4())})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "EMBEDDING_DOCUMENT_NOT_FOUND"


def test_archived_project_cannot_be_indexed(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="archive-embed@example.com")
    _seed_document(db_session, project_id=project_id, uploaded_by=user.id)
    project = db_session.get(Project, project_id)
    assert project is not None
    project.status = ProjectStatus.ARCHIVED
    db_session.commit()

    response = _run(client, token, project_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROJECT_ARCHIVED"


def test_misconfigured_external_provider_returns_safe_503(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="provider@example.com")
    _seed_document(db_session, project_id=project_id, uploaded_by=user.id)
    bad_settings = embedding_settings.model_copy(
        update={
            "embedding_provider": "nvidia_nim",
            "embedding_model": "example-model",
            "embedding_api_base_url": None,
            "embedding_api_key": None,
        }
    )
    app.dependency_overrides[get_settings] = lambda: bad_settings

    response = _run(client, token, project_id)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "EMBEDDING_PROVIDER_NOT_CONFIGURED"
    assert "api" not in response.text.lower() or "configured" in response.text.lower()


def test_run_limit_is_recorded_as_failed(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="limit@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        contents=("one", "two", "three"),
    )
    limited = embedding_settings.model_copy(update={"embedding_max_chunks_per_run": 2})
    app.dependency_overrides[get_settings] = lambda: limited

    response = _run(client, token, project_id)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EMBEDDING_LIMIT_EXCEEDED"
    run = db_session.scalar(select(EmbeddingRun))
    assert run is not None
    assert run.status == EmbeddingRunStatus.FAILED
    assert run.total_chunks == 3
    assert run.failed_chunks == 3


def test_other_project_manager_cannot_view_embedding_status(
    client: TestClient,
    make_user: MakeUser,
    embedding_settings: Settings,
) -> None:
    _owner, _owner_token, project_id = _project(
        client, make_user, email="owner-index@example.com"
    )
    outsider, password = make_user(
        email="outsider-index@example.com", role=UserRole.PROJECT_MANAGER
    )
    outsider_token = _login(client, outsider.email, password)

    response = client.get(
        f"/api/v1/projects/{project_id}/embeddings/status",
        headers=auth_headers(outsider_token),
    )
    assert response.status_code == 404
