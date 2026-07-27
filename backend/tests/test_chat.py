"""Grounded RAG chat API and project-isolation tests."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.llm.base import LLMCompletion, LLMIdentity, LLMMessage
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
        json={"name": "Chat Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201
    return user, token, uuid.UUID(response.json()["data"]["id"])


@pytest.fixture
def chat_settings() -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        rerank_provider="none",
        llm_provider="local_grounded",
        llm_model="local-grounded-v1",
        chat_default_top_k=5,
        chat_max_top_k=10,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _seed_document(
    db: Session,
    *,
    project_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    content: str,
    filename: str = "audit.txt",
) -> None:
    document = Document(
        project_id=project_id,
        uploaded_by=uploaded_by,
        original_filename=filename,
        document_type=DocumentType.AUDIT_REPORT,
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
            page_number=3,
            section_title="Actions",
            character_count=len(content),
            token_estimate=max(1, len(content) // 4),
        )
    )
    db.commit()


def _create_conversation(
    client: TestClient, token: str, project_id: uuid.UUID
) -> uuid.UUID:
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations",
        headers=auth_headers(token),
        json={},
    )
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["data"]["id"])


def test_chat_returns_grounded_answer_and_persisted_citation(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="chat@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The corrective action owner is Alice and the due date is 30 August.",
    )
    conversation_id = _create_conversation(client, token, project_id)

    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "Who owns the corrective action?", "mode": "lexical"},
    )
    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is True
    assert "[S1]" in assistant["content"]
    assert assistant["citations"][0]["filename"] == "audit.txt"
    assert assistant["citations"][0]["page_number"] == 3

    detail = client.get(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(token),
    )
    assert detail.status_code == 200
    assert len(detail.json()["data"]["messages"]) == 2
    assert detail.json()["data"]["messages"][1]["citations"][0]["source_rank"] == 1


def test_chat_refuses_when_no_project_evidence_exists(
    client: TestClient,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="empty-chat@example.com")
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "What is the audit conclusion?", "mode": "lexical"},
    )
    assert response.status_code == 201
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is False
    assert assistant["citations"] == []
    assert "preuves suffisantes" in assistant["content"]


def test_uncited_provider_output_is_rejected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(client, make_user, email="uncited@example.com")
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The audit score is 92 percent.",
    )

    @dataclass
    class UnsafeProvider:
        identity = LLMIdentity(provider="unsafe-test", model="unsafe-test-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            assert messages
            return LLMCompletion(
                text="The audit score is definitely 100 percent.",
                provider=self.identity.provider,
                model=self.identity.model,
            )

    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider", lambda _settings: UnsafeProvider()
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "What is the audit score?", "mode": "lexical"},
    )
    assert response.status_code == 201
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is False
    assert assistant["citations"] == []
    assert "100 percent" not in assistant["content"]


def test_partially_uncited_provider_output_is_rejected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="partially-uncited@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The audit score is 92 percent.",
    )

    @dataclass
    class PartiallyUnsafeProvider:
        identity = LLMIdentity(provider="unsafe-test", model="unsafe-test-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            assert messages
            return LLMCompletion(
                text=(
                    "The audit score is 92 percent [S1].\n"
                    "The project is guaranteed to succeed."
                ),
                provider=self.identity.provider,
                model=self.identity.model,
            )

    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider",
        lambda _settings: PartiallyUnsafeProvider(),
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "What is the audit score?", "mode": "lexical"},
    )
    assert response.status_code == 201
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is False
    assert assistant["citations"] == []
    assert "guaranteed" not in assistant["content"]


def test_archived_project_rejects_new_conversation(
    client: TestClient,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _owner, token, project_id = _project(
        client, make_user, email="archived-chat@example.com"
    )
    archived = client.delete(
        f"/api/v1/projects/{project_id}",
        headers=auth_headers(token),
    )
    assert archived.status_code == 204

    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations",
        headers=auth_headers(token),
        json={},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CHAT_PROJECT_ARCHIVED"


def test_chat_masks_other_project_and_archives_conversation(
    client: TestClient,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _owner, owner_token, project_id = _project(
        client, make_user, email="chat-owner@example.com"
    )
    conversation_id = _create_conversation(client, owner_token, project_id)
    outsider, password = make_user(
        email="chat-outsider@example.com", role=UserRole.PROJECT_MANAGER
    )
    outsider_token = _login(client, outsider.email, password)

    hidden = client.get(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(outsider_token),
    )
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "PROJECT_NOT_FOUND"

    archived = client.delete(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(owner_token),
    )
    assert archived.status_code == 204
    send_after_archive = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(owner_token),
        json={"question": "Can I continue?", "mode": "lexical"},
    )
    assert send_after_archive.status_code == 409
    assert send_after_archive.json()["error"]["code"] == "CHAT_CONVERSATION_ARCHIVED"
