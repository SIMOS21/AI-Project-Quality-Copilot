"""Grounded RAG chat API and project-isolation tests."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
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
    FileSecurityStatus,
    IngestionEvent,
    IngestionEventType,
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
def chat_settings(tmp_path: Path) -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        raw_storage_root=str(tmp_path / "raw"),
        file_security_scan_enabled=True,
        file_security_clamav_mode="disabled",
        chat_attachment_max_size_bytes=1024 * 1024,
        chat_attachment_max_files_per_conversation=5,
        chat_attachment_max_files_per_message=3,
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


def test_partially_uncited_provider_output_is_sanitized_to_grounded_units(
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
    assert assistant["grounded"] is True
    assert assistant["citations"]
    assert "92 percent" in assistant["content"]
    assert "guaranteed" not in assistant["content"]
    assert assistant["usage_metadata"]["citation_repaired"] is True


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


def test_chat_repairs_missing_citations_automatically(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="citation-repair@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The project has three risks: delay, incomplete documentation, and CRM outage.",
    )

    class RepairingProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.identity = LLMIdentity(provider="test_llm", model="repair-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            self.calls += 1
            if self.calls == 1:
                return LLMCompletion(
                    text="- Delay\n- Incomplete documentation\n- CRM outage",
                    provider=self.identity.provider,
                    model=self.identity.model,
                )
            return LLMCompletion(
                text="- Delay [S1]\n- Incomplete documentation [S1]\n- CRM outage [S1]",
                provider=self.identity.provider,
                model=self.identity.model,
            )

    provider = RepairingProvider()
    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider", lambda _settings: provider
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "List the three risks", "mode": "lexical", "response_depth": "deep"},
    )
    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is True
    assert provider.calls == 2
    assert assistant["usage_metadata"]["citation_repaired"] is True
    assert assistant["content"].count("[S1]") == 3


def test_chat_stream_returns_verified_sse_completion(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="chat-stream@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The quality owner is Alice.",
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages/stream",
        headers=auth_headers(token),
        json={"question": "Who is the quality owner?", "mode": "lexical"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in response.text
    assert "event: delta" in response.text
    assert "event: complete" in response.text
    assert "[S1]" in response.text


def test_chat_telemetry_summarizes_completed_request(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="chat-telemetry@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="The project owner is Alice.",
    )
    conversation_id = _create_conversation(client, token, project_id)
    asked = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "Who owns the project?", "mode": "lexical"},
    )
    assert asked.status_code == 201

    telemetry = client.get(
        f"/api/v1/projects/{project_id}/chat/telemetry?days=7",
        headers=auth_headers(token),
    )
    assert telemetry.status_code == 200, telemetry.text
    data = telemetry.json()["data"]
    assert data["total_requests"] == 1
    assert data["completed_requests"] == 1
    assert data["providers"][0]["provider"] == "local_grounded"



def _upload_chat_text(
    client: TestClient,
    token: str,
    project_id: uuid.UUID,
    conversation_id: uuid.UUID,
    *,
    filename: str,
    content: str,
):
    return client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments",
        headers=auth_headers(token),
        files={"file": (filename, content.encode("utf-8"), "text/plain")},
    )


def test_chat_attachment_is_scanned_read_indexed_and_audited(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email="attachment-ready@example.com"
    )
    conversation_id = _create_conversation(client, token, project_id)

    uploaded = _upload_chat_text(
        client,
        token,
        project_id,
        conversation_id,
        filename="private-risk.txt",
        content=(
            "Éléments importants : le risque identifié porte le code ORION-739. "
            "L’action recommandée est attribuée à Nadia."
        ),
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()["data"]
    assert attachment["status"] == "ready"
    assert attachment["security_status"] == "safe"
    assert attachment["security_report"]["content_trusted"] is False
    assert attachment["security_report"]["readability"]["status"] == "passed"
    assert attachment["security_report"]["readability"]["chunks"] >= 1

    asked = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": "",
            "attachment_ids": [attachment["id"]],
            "mode": "lexical",
        },
    )
    assert asked.status_code == 201, asked.text
    user_message = asked.json()["data"]["user_message"]
    assistant = asked.json()["data"]["assistant_message"]
    assert user_message["attachments"][0]["id"] == attachment["id"]
    assert assistant["grounded"] is True
    assert assistant["citations"][0]["filename"] == "private-risk.txt"

    detail = client.get(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(token),
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["attachments"][0]["id"] == attachment["id"]
    assert detail.json()["data"]["messages"][0]["attachments"][0]["id"] == attachment["id"]

    blocked_removal = client.delete(
        f"/api/v1/projects/{project_id}/chat/conversations/"
        f"{conversation_id}/attachments/{attachment['id']}",
        headers=auth_headers(token),
    )
    assert blocked_removal.status_code == 409
    assert blocked_removal.json()["error"]["code"] == "CHAT_ATTACHMENT_IN_USE"


def test_chat_attachment_duplicate_is_rescanned_and_audited(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="attachment-rescan@example.com"
    )
    content = "Existing project evidence that must be rescanned before chat reuse."
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content=content,
        filename="existing.txt",
    )
    conversation_id = _create_conversation(client, token, project_id)

    uploaded = _upload_chat_text(
        client,
        token,
        project_id,
        conversation_id,
        filename="existing-copy.txt",
        content=content,
    )

    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()["data"]
    assert attachment["reused_existing"] is True
    assert attachment["security_status"] == FileSecurityStatus.SAFE.value

    db_session.expire_all()
    version = db_session.execute(select(DocumentVersion)).scalar_one()
    assert version.security_status == FileSecurityStatus.SAFE
    assert version.security_scanned_at is not None
    assert version.security_report is not None
    assert version.security_report["verdict"] == "safe"

    duplicate_event = db_session.execute(
        select(IngestionEvent).where(
            IngestionEvent.event_type == IngestionEventType.DUPLICATE_DETECTED
        )
    ).scalar_one()
    assert duplicate_event.event_metadata is not None
    assert duplicate_event.event_metadata["reused_existing"] is True
    assert duplicate_event.event_metadata["security_status"] == "safe"


def test_chat_attachment_size_limit_returns_http_413(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email="attachment-size@example.com"
    )
    conversation_id = _create_conversation(client, token, project_id)
    chat_settings.chat_attachment_max_size_bytes = 8

    response = _upload_chat_text(
        client,
        token,
        project_id,
        conversation_id,
        filename="too-large.txt",
        content="This file is larger than eight bytes.",
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_unused_chat_attachment_can_be_removed(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email="attachment-remove@example.com"
    )
    conversation_id = _create_conversation(client, token, project_id)
    uploaded = _upload_chat_text(
        client,
        token,
        project_id,
        conversation_id,
        filename="temporary.txt",
        content="Temporary evidence to remove.",
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uploaded.json()["data"]["id"]

    removed = client.delete(
        f"/api/v1/projects/{project_id}/chat/conversations/"
        f"{conversation_id}/attachments/{attachment_id}",
        headers=auth_headers(token),
    )
    assert removed.status_code == 204

    detail = client.get(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(token),
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["attachments"] == []


def test_chat_attachment_isolation_between_conversations(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email="attachment-isolation@example.com"
    )
    conversation_a = _create_conversation(client, token, project_id)
    conversation_b = _create_conversation(client, token, project_id)
    uploaded = _upload_chat_text(
        client,
        token,
        project_id,
        conversation_a,
        filename="conversation-a.txt",
        content="The private conversation token is ZEPHYR-4815.",
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uploaded.json()["data"]["id"]

    visible = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_a}/messages",
        headers=auth_headers(token),
        json={
            "question": "What is the private conversation token?",
            "attachment_ids": [attachment_id],
            "mode": "lexical",
        },
    )
    assert visible.status_code == 201, visible.text
    assert visible.json()["data"]["assistant_message"]["grounded"] is True

    isolated = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_b}/messages",
        headers=auth_headers(token),
        json={"question": "What is the ZEPHYR-4815 token?", "mode": "lexical"},
    )
    assert isolated.status_code == 201, isolated.text
    assert isolated.json()["data"]["assistant_message"]["grounded"] is False
    assert isolated.json()["data"]["assistant_message"]["citations"] == []


def test_unsafe_chat_attachment_is_rejected_before_persistence(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email="attachment-unsafe@example.com"
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments",
        headers=auth_headers(token),
        files={
            "file": (
                "active.pdf",
                b"%PDF-1.7\n1 0 obj << /JavaScript (evil) >> endobj\n%%EOF",
                "application/pdf",
            )
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSAFE_ACTIVE_CONTENT"

    detail = client.get(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}",
        headers=auth_headers(token),
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["attachments"] == []


def test_complex_temporal_chat_uses_expanded_retrieval_and_safe_evidence_digest(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="temporal-chat@example.com",
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="programme-initial-2017.txt",
        content=(
            "En 2017, la cible initiale prévoyait une notation de crédit et "
            "la mise en œuvre du nouvel organigramme."
        ),
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="restructuration-2026.txt",
        content=(
            "En 2026, la notation de crédit reste retardée et une restructuration "
            "réalloue le résultat correspondant."
        ),
    )

    @dataclass
    class InsufficientProvider:
        identity = LLMIdentity(provider="insufficient-test", model="insufficient-test-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            assert messages
            return LLMCompletion(
                text=(
                    "Je ne dispose pas de preuves suffisantes dans les documents "
                    "du projet pour répondre de manière fiable."
                ),
                provider=self.identity.provider,
                model=self.identity.model,
            )

    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider",
        lambda _settings: InsufficientProvider(),
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": (
                "Compare les engagements initiaux en 2017 avec la situation "
                "observée en 2026, les retards et les restructurations."
            ),
            "mode": "lexical",
        },
    )

    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is True
    assert len(assistant["citations"]) >= 2
    assert "Comparaison chronologique" in assistant["content"]
    metadata = assistant["retrieval_metadata"]
    assert metadata["response_depth"] == "standard"
    assert metadata["top_k"] <= 8
    assert metadata["candidate_k"] <= 60
    assert metadata["selected_evidence_count"] <= 8
    assert metadata["temporal_anchors"] == ["2017", "2026"]
    assert metadata["query_expansion_applied"] is True
    assert metadata["grounding_failure_reason"] == "deterministic_grounded_fallback"


def test_professional_chat_rejects_invalid_provider_answer_and_returns_safe_digest(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retrieved evidence remains useful even when the LLM omits citations."""
    user, token, project_id = _project(
        client,
        make_user,
        email="invalid-citation-professional@example.com",
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        filename="planning-2026.txt",
        content=(
            "En 2026, le jalon critique reste retardé. Le comité recommande "
            "un plan de rattrapage avec un responsable et une échéance révisée."
        ),
    )

    @dataclass
    class InvalidCitationProvider:
        identity = LLMIdentity(provider="invalid-citation-test", model="invalid-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            assert messages
            return LLMCompletion(
                text="Le projet doit accélérer le jalon, mais cette réponse ne cite aucune source.",
                provider=self.identity.provider,
                model=self.identity.model,
            )

    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider",
        lambda _settings: InvalidCitationProvider(),
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": "Analyse les retards et propose une décision prioritaire.",
            "mode": "lexical",
            "answer_mode": "analysis",
        },
    )

    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is True
    assert assistant["citations"]
    assert "Constats vérifiables" in assistant["content"]
    assert (
        assistant["retrieval_metadata"]["grounding_failure_reason"]
        == "deterministic_grounded_fallback"
    )
    assert assistant["retrieval_metadata"]["retrieval_evidence_count"] >= 1


def test_standard_profile_repairs_invalid_citations_before_fallback(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="citation-repair-standard@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="Le jalon est explicitement retardé et nécessite un plan de rattrapage.",
    )

    class RepairingProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.identity = LLMIdentity(provider="repair-test", model="repair-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            self.calls += 1
            text = (
                "Le projet doit être corrigé rapidement."
                if self.calls == 1
                else "Le jalon est explicitement retardé et nécessite un plan de rattrapage. [S1]"
            )
            return LLMCompletion(
                text=text,
                provider=self.identity.provider,
                model=self.identity.model,
                finish_reason="stop",
            )

    provider = RepairingProvider()
    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider", lambda _settings: provider
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": "Analyse le retard et propose une action.",
            "mode": "lexical",
            "answer_mode": "analysis",
            "response_depth": "standard",
        },
    )
    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert provider.calls == 2
    assert assistant["grounded"] is True
    assert assistant["usage_metadata"]["provider_call_count"] == 2
    assert assistant["usage_metadata"]["response_path"] in {
        "provider_repaired",
        "provider_hardened",
    }
    assert assistant["usage_metadata"]["citation_repaired"] is True
    assert assistant["usage_metadata"]["finish_reason"] == "stop"
    assert "[S1]" in assistant["content"]

def test_explicit_email_gap_skips_llm_and_returns_precise_absence(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="email-gap@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content=(
            "La notation de crédit est suivie par le comité de pilotage. "
            "Aucune coordonnée individuelle n'est indiquée."
        ),
    )

    class NoCallProvider:
        identity = LLMIdentity(provider="no-call", model="no-call-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            raise AssertionError("The provider must not be called for an explicit email gap")

    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider", lambda _settings: NoCallProvider()
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": (
                "Quel est le nom du responsable de la notation de crédit et son "
                "adresse e-mail professionnelle ?"
            ),
            "mode": "lexical",
            "response_depth": "fast",
        },
    )
    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert assistant["grounded"] is True
    assert "n’est pas explicitement présente" in assistant["content"]
    assert assistant["usage_metadata"]["provider_call_count"] == 0
    assert assistant["usage_metadata"]["response_path"] == "explicit_information_gap"


def test_chat_answer_exports_docx_and_pdf(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="chat-export@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="Le responsable qualité est Alice et la revue est prévue vendredi.",
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={"question": "Qui est responsable de la qualité ?", "mode": "lexical"},
    )
    assert response.status_code == 201, response.text
    message_id = response.json()["data"]["assistant_message"]["id"]

    docx = client.get(
        f"/api/v1/projects/{project_id}/chat/messages/{message_id}/export?format=docx",
        headers=auth_headers(token),
    )
    assert docx.status_code == 200, docx.text
    assert docx.content.startswith(b"PK")
    assert "wordprocessingml" in docx.headers["content-type"]

    pdf = client.get(
        f"/api/v1/projects/{project_id}/chat/messages/{message_id}/export?format=pdf",
        headers=auth_headers(token),
    )
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"].startswith("application/pdf")


def test_truncated_provider_answer_is_repaired_before_publication(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    chat_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, project_id = _project(
        client, make_user, email="truncated-chat@example.com"
    )
    _seed_document(
        db_session,
        project_id=project_id,
        uploaded_by=user.id,
        content="Le rapport fiduciaire est explicitement retardé. La preuve est documentée.",
    )

    class TruncatingThenRepairingProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.identity = LLMIdentity(provider="truncation-test", model="repair-v1")

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            self.calls += 1
            if self.calls == 1:
                return LLMCompletion(
                    text="Le rapport fiduciaire est explicitement retardé. [S1]",
                    provider=self.identity.provider,
                    model=self.identity.model,
                    finish_reason="length",
                )
            return LLMCompletion(
                text="Le rapport fiduciaire est explicitement retardé. [S1]",
                provider=self.identity.provider,
                model=self.identity.model,
                finish_reason="stop",
            )

    provider = TruncatingThenRepairingProvider()
    monkeypatch.setattr(
        "app.services.chat_service.get_llm_provider", lambda _settings: provider
    )
    conversation_id = _create_conversation(client, token, project_id)
    response = client.post(
        f"/api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages",
        headers=auth_headers(token),
        json={
            "question": "Quel rapport est explicitement retardé ?",
            "mode": "lexical",
            "answer_mode": "analysis",
            "response_depth": "standard",
        },
    )

    assert response.status_code == 201, response.text
    assistant = response.json()["data"]["assistant_message"]
    assert provider.calls == 2
    assert assistant["grounded"] is True
    assert assistant["usage_metadata"]["finish_reason"] == "stop"
    assert assistant["usage_metadata"]["provider_call_count"] == 2
    assert assistant["usage_metadata"]["citation_repaired"] is True
    assert "[S1]" in assistant["content"]
