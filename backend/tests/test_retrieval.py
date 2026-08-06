"""Hybrid retrieval, filtering, isolation, and API behavior tests."""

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
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def _project(
    client: TestClient, make_user: MakeUser, *, email: str
) -> tuple[User, str, uuid.UUID]:
    user, password = make_user(email=email, role=UserRole.PROJECT_MANAGER)
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Retrieval Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201
    return user, token, uuid.UUID(response.json()["data"]["id"])


@pytest.fixture
def retrieval_settings() -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        retrieval_default_top_k=8,
        retrieval_default_candidate_k=20,
        rerank_provider="local_overlap",
        rerank_model="local-overlap-v1",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _seed_document(
    db: Session,
    *,
    project_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    filename: str,
    contents: tuple[str, ...],
    document_type: DocumentType = DocumentType.OTHER,
    source_kind: ChunkSourceKind = ChunkSourceKind.TEXT,
    is_active: bool = True,
    current_version: int = 1,
) -> Document:
    document = Document(
        project_id=project_id,
        uploaded_by=uploaded_by,
        original_filename=filename,
        document_type=document_type,
        current_version=current_version,
        is_active=is_active,
    )
    db.add(document)
    db.flush()
    full_text = "\n".join(contents)
    version = DocumentVersion(
        document_id=document.id,
        version_number=current_version,
        stored_filename=filename,
        mime_type="text/plain",
        file_extension=".txt",
        file_size_bytes=max(len(full_text.encode()), 1),
        storage_path=f"{project_id}/{document.id}/v{current_version:04d}/{filename}",
        checksum_sha256=hashlib.sha256(full_text.encode()).hexdigest(),
        processing_status=ProcessingStatus.PROCESSED,
        extracted_text=full_text,
        extraction_metadata={"format": "txt"},
        extractor_version="txt:1",
        content_sha256=hashlib.sha256(full_text.encode()).hexdigest(),
        chunk_count=len(contents),
    )
    db.add(version)
    db.flush()
    for index, content in enumerate(contents):
        db.add(
            DocumentChunk(
                project_id=project_id,
                document_id=document.id,
                document_version_id=version.id,
                chunk_index=index,
                content=content,
                source_kind=source_kind,
                page_number=index + 1 if source_kind == ChunkSourceKind.PAGE else None,
                section_title="Quality" if index == 0 else None,
                character_count=len(content),
                token_estimate=max(1, len(content) // 4),
            )
        )
    db.commit()
    return document


def _search(
    client: TestClient,
    token: str,
    project_id: uuid.UUID,
    payload: dict,
):
    return client.post(
        f"/api/v1/projects/{project_id}/search",
        headers=auth_headers(token),
        json=payload,
    )


def test_lexical_search_returns_cited_current_project_chunks(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="lexical@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="audit.txt",
        contents=("Critical audit finding assigned to Alice", "Routine meeting notes"),
        document_type=DocumentType.AUDIT_REPORT,
        source_kind=ChunkSourceKind.PAGE,
    )

    response = _search(
        client,
        token,
        project_id,
        {"query": "critical audit Alice", "mode": "lexical", "top_k": 5},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["meta"]["mode"] == "lexical"
    assert data["meta"]["vector_candidates"] == 0
    assert data["results"][0]["citation"]["filename"] == "audit.txt"
    assert data["results"][0]["citation"]["page_number"] == 1
    assert data["results"][0]["score"]["lexical_score"] > 0
    assert data["results"][0]["score"].get("vector_similarity") is None


def test_vector_and_hybrid_search_use_indexed_embeddings(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="hybrid@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="actions.txt",
        contents=("Risk mitigation owner Bob", "Quality checklist approved"),
    )
    indexed = client.post(
        f"/api/v1/projects/{project_id}/embeddings/runs",
        headers=auth_headers(token),
        json={},
    )
    assert indexed.status_code == 201, indexed.text

    vector = _search(
        client,
        token,
        project_id,
        {"query": "Risk mitigation owner Bob", "mode": "vector", "top_k": 2},
    )
    assert vector.status_code == 200
    assert vector.json()["data"]["results"][0]["content"] == "Risk mitigation owner Bob"
    assert vector.json()["data"]["results"][0]["score"]["vector_similarity"] > 0.99

    hybrid = _search(
        client,
        token,
        project_id,
        {"query": "risk owner Bob", "mode": "hybrid", "top_k": 2},
    )
    assert hybrid.status_code == 200
    meta = hybrid.json()["data"]["meta"]
    assert meta["vector_candidates"] == 2
    assert meta["lexical_candidates"] >= 1
    assert hybrid.json()["data"]["results"][0]["score"]["fusion_score"] > 0


def test_filters_limit_search_to_selected_document_and_type(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="filters@example.com")
    audit = _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="audit.txt",
        contents=("shared keyword audit",),
        document_type=DocumentType.AUDIT_REPORT,
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="plan.txt",
        contents=("shared keyword action plan",),
        document_type=DocumentType.ACTION_PLAN,
    )

    response = _search(
        client,
        token,
        project_id,
        {
            "query": "shared keyword",
            "mode": "lexical",
            "document_ids": [str(audit.id)],
            "document_types": ["audit_report"],
        },
    )
    assert response.status_code == 200
    results = response.json()["data"]["results"]
    assert len(results) == 1
    assert results[0]["citation"]["document_id"] == str(audit.id)


def test_inactive_documents_are_excluded(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="inactive@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="inactive.txt",
        contents=("private obsolete keyword",),
        is_active=False,
    )
    response = _search(
        client,
        token,
        project_id,
        {"query": "obsolete keyword", "mode": "lexical"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["results"] == []


def test_optional_local_reranking_is_reported_and_scored(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="rerank@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="rerank.txt",
        contents=("critical audit action assigned", "critical action overview"),
    )
    response = _search(
        client,
        token,
        project_id,
        {
            "query": "critical audit action",
            "mode": "lexical",
            "top_k": 2,
            "rerank": True,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["meta"]["rerank_applied"] is True
    assert data["meta"]["rerank_provider"] == "local_overlap"
    assert data["results"][0]["score"]["rerank_score"] == 1.0


def test_rerank_request_without_provider_returns_safe_503(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="no-rerank@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="quality.txt",
        contents=("quality evidence",),
    )
    app.dependency_overrides[get_settings] = lambda: retrieval_settings.model_copy(
        update={"rerank_provider": "none"}
    )
    response = _search(
        client,
        token,
        project_id,
        {"query": "quality", "mode": "lexical", "rerank": True},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "RERANKER_NOT_CONFIGURED"


def test_lexical_search_does_not_require_embedding_provider(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="lexical-only@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="lexical.txt",
        contents=("lexical fallback evidence",),
    )
    app.dependency_overrides[get_settings] = lambda: retrieval_settings.model_copy(
        update={"embedding_provider": "unknown"}
    )
    response = _search(
        client,
        token,
        project_id,
        {"query": "fallback evidence", "mode": "lexical"},
    )
    assert response.status_code == 200
    assert len(response.json()["data"]["results"]) == 1


def test_project_isolation_masks_other_project_as_not_found(
    client: TestClient,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    _owner, _owner_token, project_id = _project(
        client, make_user, email="search-owner@example.com"
    )
    outsider, password = make_user(
        email="search-outsider@example.com", role=UserRole.PROJECT_MANAGER
    )
    outsider_token = _login(client, outsider.email, password)
    response = _search(
        client,
        outsider_token,
        project_id,
        {"query": "anything", "mode": "lexical"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_search_requires_authentication_and_valid_candidate_limit(
    client: TestClient,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="validation@example.com")
    unauthenticated = client.post(
        f"/api/v1/projects/{project_id}/search",
        json={"query": "evidence", "mode": "lexical"},
    )
    assert unauthenticated.status_code == 401

    invalid = _search(
        client,
        token,
        project_id,
        {"query": "evidence", "top_k": 10, "candidate_k": 5},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    configured_limit = _search(
        client,
        token,
        project_id,
        {"query": "evidence", "mode": "lexical", "top_k": 51, "candidate_k": 51},
    )
    assert configured_limit.status_code == 422
    assert configured_limit.json()["error"]["code"] == "RETRIEVAL_LIMIT_EXCEEDED"

    oversized_query = _search(
        client,
        token,
        project_id,
        {"query": "x" * 2_001, "mode": "lexical"},
    )
    assert oversized_query.status_code == 422
    assert oversized_query.json()["error"]["code"] == "RETRIEVAL_QUERY_TOO_LARGE"


def test_expanded_search_improves_recall_and_diversifies_documents(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="expanded@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="procurement-2025.txt",
        contents=(
            "Le module achats et procurement reste en cours d'intégration.",
            "La procédure de commande est documentée.",
            "Le calendrier d'achat est mis à jour.",
        ),
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="finance-2026.txt",
        contents=("Le système financier et comptable a subi un retard de déploiement.",),
    )

    response = _search(
        client,
        token,
        project_id,
        {
            "query": "module passation des marchés système budgétaire comptable",
            "mode": "lexical",
            "top_k": 4,
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    filenames = {item["citation"]["filename"] for item in data["results"]}
    assert "procurement-2025.txt" in filenames
    assert "finance-2026.txt" in filenames
    assert data["meta"]["query_expansion_applied"] is True
    assert len(data["meta"]["query_variants"]) > 1


def test_professional_rag_metadata_uses_document_year_not_historical_body_date(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="document-year@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="07_Aide_Memoire_Mai_2025_FR.txt",
        contents=(
            "L'action prévue en 2019 reste retardée en 2025 et doit être accélérée.",
        ),
        source_kind=ChunkSourceKind.PAGE,
    )

    response = _search(
        client,
        token,
        project_id,
        {"query": "action retardée à accélérer", "mode": "lexical", "top_k": 5},
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    result = data["results"][0]
    assert result["citation"]["document_year"] == 2025
    assert data["meta"]["years_covered"] == [2025]
    assert data["meta"]["period_start"] == 2025
    assert data["meta"]["period_end"] == 2025
    assert result["evidence_summary"]
    assert result["score"]["business_relevance"] > 0
    assert "delayed" in result["status_signals"]


def test_professional_rag_removes_near_duplicates_and_keeps_auditable_summary(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="dedup-rag@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="procurement-2026.txt",
        contents=(
            "Le module de passation des marchés reste incomplet et retardé. "
            "La gestion des contrats doit être accélérée.",
            "Le module de passation des marchés reste incomplet et retardé. "
            "La gestion des contrats doit être accélérée rapidement.",
            "Le reporting financier est disponible.",
        ),
        source_kind=ChunkSourceKind.PAGE,
    )

    response = _search(
        client,
        token,
        project_id,
        {
            "query": "module de passation des marchés incomplet retardé",
            "mode": "lexical",
            "top_k": 5,
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["meta"]["duplicates_removed"] >= 1
    assert len(data["results"]) >= 1
    assert data["results"][0]["evidence_category"] == "procurement"
    assert data["results"][0]["matched_terms"]
    assert data["timeline"]


def test_business_relevance_prioritizes_direct_evidence_over_generic_mentions(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    retrieval_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="business-rank@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="generic-2025.txt",
        contents=("Le programme comprend plusieurs modules et activités générales.",),
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="procurement-2026.txt",
        contents=(
            "Le module de passation des marchés et de gestion des contrats reste "
            "incomplet, ce qui retarde le pilotage des achats.",
        ),
    )

    response = _search(
        client,
        token,
        project_id,
        {
            "query": "module passation des marchés gestion contrats incomplet",
            "mode": "lexical",
            "top_k": 5,
        },
    )

    assert response.status_code == 200, response.text
    results = response.json()["data"]["results"]
    assert results[0]["citation"]["filename"] == "procurement-2026.txt"
    assert results[0]["score"]["business_relevance"] >= results[-1]["score"][
        "business_relevance"
    ]
