"""Curated/silver extraction, normalization, chunking, and API tests."""

from __future__ import annotations

import io
import uuid
from collections.abc import Callable, Generator
from pathlib import Path

import fitz
import pytest
from docx import Document as WordDocument
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.main import app
from app.models.document import (
    ChunkSourceKind,
    DocumentChunk,
    DocumentVersion,
    ProcessingEvent,
    ProcessingEventType,
    ProcessingStatus,
)
from app.models.project import Project
from app.models.user import User, UserRole
from tests.utils import auth_headers

MakeUser = Callable[..., tuple[User, str]]


def _login(client: TestClient, email: str, password: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def _project(client: TestClient, make_user: MakeUser, *, email: str):
    user, password = make_user(
        email=email, password="StrongPassword123", role=UserRole.PROJECT_MANAGER
    )
    token = _login(client, user.email, password)
    response = client.post(
        "/api/v1/projects",
        json={"name": "Processing Project", "status": "active"},
        headers=auth_headers(token),
    )
    assert response.status_code == 201
    return user, token, response.json()["data"]["id"]


@pytest.fixture
def processing_settings(tmp_path: Path) -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        raw_storage_root=str(tmp_path / "raw"),
        max_upload_size_bytes=4 * 1024 * 1024,
        max_archive_entries=200,
        max_archive_uncompressed_bytes=8 * 1024 * 1024,
        max_pdf_pages=20,
        max_docx_units=1000,
        max_xlsx_sheets=20,
        max_xlsx_rows=1000,
        max_extracted_characters=100_000,
        chunk_size_chars=200,
        chunk_overlap_chars=20,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _pdf_bytes(*pages: str) -> bytes:
    document = fitz.open()
    try:
        for text in pages:
            page = document.new_page()
            if text:
                page.insert_text((72, 72), text)
        return document.tobytes()
    finally:
        document.close()


def _docx_bytes() -> bytes:
    stream = io.BytesIO()
    document = WordDocument()
    document.add_heading("Project Governance", level=1)
    document.add_paragraph("  Owner:\t Alice  ")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Risk"
    table.cell(0, 1).text = "Owner"
    table.cell(1, 0).text = "Delay"
    table.cell(1, 1).text = "Bob"
    document.save(stream)
    return stream.getvalue()


def _xlsx_bytes() -> bytes:
    stream = io.BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Risks"
    sheet.append(["Risk", "Severity", "Active"])
    sheet.append(["Delay", 3, True])
    second = workbook.create_sheet("Actions")
    second.append(["Action", "Due"])
    second.append(["Review", "2026-08-01"])
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


def _upload(
    client: TestClient,
    token: str,
    project_id: str,
    *,
    filename: str,
    content: bytes,
) -> dict[str, object]:
    response = client.post(
        f"/api/v1/projects/{project_id}/documents",
        headers=auth_headers(token),
        data={"document_type": "other"},
        files={"file": (filename, content, "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _process(
    client: TestClient,
    token: str,
    project_id: str,
    document_id: str,
    version_number: int = 1,
):
    return client.post(
        f"/api/v1/projects/{project_id}/documents/{document_id}/versions/"
        f"{version_number}/process",
        headers=auth_headers(token),
    )


@pytest.mark.parametrize(
    ("filename", "content", "expected_format", "source_kind"),
    [
        ("report.pdf", _pdf_bytes("Quality owner Alice", "Risk register"), "pdf", "page"),
        ("report.docx", _docx_bytes(), "docx", "paragraph"),
        ("report.xlsx", _xlsx_bytes(), "xlsx", "sheet"),
        ("report.txt", "Alpha\r\n\r\n\r\nBeta".encode(), "txt", "text"),
    ],
)
def test_supported_formats_are_extracted_into_curated_chunks(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
    filename: str,
    content: bytes,
    expected_format: str,
    source_kind: str,
) -> None:
    _user, token, project_id = _project(
        client, make_user, email=f"process-{expected_format}@example.com"
    )
    uploaded = _upload(
        client, token, project_id, filename=filename, content=content
    )
    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["processing_status"] == "processed"
    assert data["chunk_count"] >= 1
    assert data["extraction_metadata"]["format"] == expected_format
    assert data["knowledge_base_version"] == 3

    content_response = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/"
        "versions/1/content",
        headers=auth_headers(token),
    )
    assert content_response.status_code == 200
    body = content_response.json()["data"]
    assert body["extracted_text"].strip()
    assert "storage_path" not in content_response.text

    chunks = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/"
        "versions/1/chunks",
        headers=auth_headers(token),
    )
    assert chunks.status_code == 200
    assert chunks.json()["data"][0]["source_kind"] == source_kind


def test_pdf_preserves_page_provenance_and_metadata(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="pdf-pages@example.com")
    uploaded = _upload(
        client,
        token,
        project_id,
        filename="pages.pdf",
        content=_pdf_bytes("Page one", "Page two"),
    )
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    chunks = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/"
        "versions/1/chunks?page_size=10",
        headers=auth_headers(token),
    ).json()["data"]
    assert {item["page_number"] for item in chunks} == {1, 2}
    assert all(item["source_kind"] == "page" for item in chunks)


def test_docx_heading_and_table_are_preserved(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="docx@example.com")
    uploaded = _upload(
        client, token, project_id, filename="governance.docx", content=_docx_bytes()
    )
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    chunks = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/"
        "versions/1/chunks?page_size=20",
        headers=auth_headers(token),
    ).json()["data"]
    assert any(item["section_title"] == "Project Governance" for item in chunks)
    assert any(item["source_kind"] == "table" and "Delay" in item["content"] for item in chunks)


def test_xlsx_preserves_sheet_names_and_normalizes_types(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="xlsx@example.com")
    uploaded = _upload(
        client, token, project_id, filename="risks.xlsx", content=_xlsx_bytes()
    )
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    response = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/versions/1/content",
        headers=auth_headers(token),
    )
    text = response.json()["data"]["extracted_text"]
    assert "Delay\t3\ttrue" in text
    chunks = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/versions/1/chunks",
        headers=auth_headers(token),
    ).json()["data"]
    assert {item["sheet_name"] for item in chunks} == {"Risks", "Actions"}


def test_text_normalization_and_chunk_pagination(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    processing_settings.chunk_size_chars = 200
    processing_settings.chunk_overlap_chars = 20
    _user, token, project_id = _project(client, make_user, email="chunks@example.com")
    content = (("word " * 100) + "\r\n\r\n\r\nEnd").encode()
    uploaded = _upload(client, token, project_id, filename="long.txt", content=content)
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    first_page = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/"
        "versions/1/chunks?page=1&page_size=1",
        headers=auth_headers(token),
    )
    assert first_page.status_code == 200
    assert first_page.json()["meta"]["total"] > 1
    assert first_page.json()["meta"]["pages"] > 1
    assert "\r" not in first_page.json()["data"][0]["content"]


def test_content_before_processing_returns_conflict(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="not-ready@example.com")
    uploaded = _upload(
        client, token, project_id, filename="ready.txt", content=b"Not processed yet"
    )
    response = client.get(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/versions/1/content",
        headers=auth_headers(token),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROCESSING_NOT_COMPLETED"


def test_blank_pdf_marks_version_failed_and_logs_safe_event(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="blank@example.com")
    uploaded = _upload(
        client, token, project_id, filename="blank.pdf", content=_pdf_bytes("")
    )
    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_EXTRACTABLE_CONTENT"
    assert str(processing_settings.raw_storage_root) not in response.text

    db_session.expire_all()
    version = db_session.get(DocumentVersion, uuid.UUID(str(uploaded["document_version_id"])))
    assert version is not None
    assert version.processing_status == ProcessingStatus.FAILED
    assert version.processing_error == "No extractable text was found in the document."
    event = db_session.execute(
        select(ProcessingEvent).where(
            ProcessingEvent.event_type == ProcessingEventType.FAILED
        )
    ).scalar_one()
    assert event.error_code == "NO_EXTRACTABLE_CONTENT"


def test_missing_raw_source_fails_without_path_leak(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="missing-source@example.com")
    uploaded = _upload(
        client, token, project_id, filename="source.txt", content=b"Available first"
    )
    db_session.expire_all()
    version = db_session.get(DocumentVersion, uuid.UUID(str(uploaded["document_version_id"])))
    assert version is not None
    (Path(processing_settings.raw_storage_root) / version.storage_path).unlink()

    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "SOURCE_FILE_UNAVAILABLE"
    assert str(processing_settings.raw_storage_root) not in response.text


def test_processing_is_authorized_and_inactive_document_rejected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _owner, owner_token, project_id = _project(client, make_user, email="owner-proc@example.com")
    uploaded = _upload(
        client, owner_token, project_id, filename="auth.txt", content=b"Authorized"
    )
    outsider, password = make_user(
        email="outsider-proc@example.com",
        password="StrongPassword123",
        role=UserRole.PROJECT_MANAGER,
    )
    outsider_response = _process(
        client,
        _login(client, outsider.email, password),
        project_id,
        str(uploaded["document_id"]),
    )
    assert outsider_response.status_code == 404
    assert outsider_response.json()["error"]["code"] == "PROJECT_NOT_FOUND"

    deleted = client.delete(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}",
        headers=auth_headers(owner_token),
    )
    assert deleted.status_code == 204
    inactive = _process(client, owner_token, project_id, str(uploaded["document_id"]))
    assert inactive.status_code == 409
    assert inactive.json()["error"]["code"] == "DOCUMENT_INACTIVE"


def test_processing_in_progress_is_rejected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="running@example.com")
    uploaded = _upload(
        client, token, project_id, filename="running.txt", content=b"Running"
    )
    db_session.expire_all()
    version = db_session.get(DocumentVersion, uuid.UUID(str(uploaded["document_version_id"])))
    assert version is not None
    version.processing_status = ProcessingStatus.PROCESSING
    version.processing_run_id = uuid.uuid4()
    db_session.commit()

    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DOCUMENT_PROCESSING_IN_PROGRESS"


def test_reprocess_replaces_chunks_and_increments_knowledge_base(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="reprocess@example.com")
    uploaded = _upload(
        client,
        token,
        project_id,
        filename="repeat.txt",
        content=("Repeated content " * 50).encode(),
    )
    first = _process(client, token, project_id, str(uploaded["document_id"]))
    assert first.status_code == 200
    first_count = first.json()["data"]["chunk_count"]
    second = client.post(
        f"/api/v1/projects/{project_id}/documents/{uploaded['document_id']}/reprocess",
        headers=auth_headers(token),
    )
    assert second.status_code == 200
    assert second.json()["data"]["chunk_count"] == first_count
    assert second.json()["data"]["knowledge_base_version"] == 4

    db_session.expire_all()
    version_id = uuid.UUID(str(uploaded["document_version_id"]))
    stored_count = db_session.execute(
        select(DocumentChunk).where(DocumentChunk.document_version_id == version_id)
    ).scalars().all()
    assert len(stored_count) == first_count
    project = db_session.get(Project, uuid.UUID(project_id))
    assert project is not None and project.knowledge_base_version == 4


def test_processing_events_record_started_and_succeeded(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="events-proc@example.com")
    uploaded = _upload(
        client, token, project_id, filename="events.txt", content=b"Event content"
    )
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    db_session.expire_all()
    events = list(
        db_session.execute(
            select(ProcessingEvent).order_by(ProcessingEvent.created_at.asc())
        ).scalars()
    )
    assert [event.event_type for event in events] == [
        ProcessingEventType.STARTED,
        ProcessingEventType.SUCCEEDED,
    ]
    assert events[1].event_metadata is not None
    assert events[1].event_metadata["chunk_count"] >= 1


def test_database_rows_are_source_consistent(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="consistency@example.com")
    uploaded = _upload(
        client, token, project_id, filename="consistent.txt", content=b"Consistent"
    )
    assert _process(client, token, project_id, str(uploaded["document_id"])).status_code == 200
    db_session.expire_all()
    chunk = db_session.execute(select(DocumentChunk)).scalar_one()
    assert str(chunk.project_id) == project_id
    assert str(chunk.document_id) == uploaded["document_id"]
    assert str(chunk.document_version_id) == uploaded["document_version_id"]
    assert chunk.source_kind == ChunkSourceKind.TEXT


def test_pdf_page_limit_is_enforced(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    processing_settings.max_pdf_pages = 1
    _user, token, project_id = _project(client, make_user, email="page-limit@example.com")
    uploaded = _upload(
        client,
        token,
        project_id,
        filename="many-pages.pdf",
        content=_pdf_bytes("One", "Two"),
    )
    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PROCESSING_LIMIT_EXCEEDED"


def test_extracted_character_limit_is_enforced(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    processing_settings: Settings,
) -> None:
    processing_settings.max_extracted_characters = 10
    _user, token, project_id = _project(
        client, make_user, email="character-limit@example.com"
    )
    uploaded = _upload(
        client,
        token,
        project_id,
        filename="too-long.txt",
        content=b"This extracted content is longer than ten characters.",
    )
    response = _process(client, token, project_id, str(uploaded["document_id"]))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "PROCESSING_LIMIT_EXCEEDED"
