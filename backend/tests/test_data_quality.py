"""Technical data-quality rules, KPIs, anomaly alerts, and report tests."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.main import app
from app.models.data_quality import (
    DataQualityAlert,
    DataQualityAlertStatus,
    DataQualityFinding,
    DataQualityRun,
)
from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentType,
    DocumentVersion,
    IngestionEvent,
    IngestionEventStatus,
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
    client: TestClient,
    make_user: MakeUser,
    *,
    email: str,
    role: UserRole = UserRole.PROJECT_MANAGER,
) -> tuple[User, str, uuid.UUID]:
    user, password = make_user(email=email, role=role)
    token = _login(client, user.email, password)
    if role in {UserRole.PROJECT_MANAGER, UserRole.ADMINISTRATOR}:
        response = client.post(
            "/api/v1/projects",
            json={"name": "Quality Project", "status": "active"},
            headers=auth_headers(token),
        )
        assert response.status_code == 201
        project_id = uuid.UUID(response.json()["data"]["id"])
    else:
        raise AssertionError("Helper requires a project-creating role.")
    return user, token, project_id


@pytest.fixture
def quality_settings(tmp_path: Path) -> Generator[Settings, None, None]:
    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url="sqlite:///:memory:",
        raw_storage_root=str(tmp_path / "raw"),
        quality_freshness_days=90,
        quality_event_window_days=30,
        quality_max_ingestion_error_rate_pct=10,
        quality_max_processing_failure_rate_pct=10,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _seed_document(
    db: Session,
    settings: Settings,
    *,
    project_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    filename: str = "report.txt",
    content: bytes = b"quality content",
    processing_status: ProcessingStatus = ProcessingStatus.PROCESSED,
    age_days: int = 0,
    checksum: str | None = None,
    content_hash: str | None = None,
    create_file: bool = True,
    chunk_count: int = 1,
    actual_chunks: int | None = None,
) -> tuple[Document, DocumentVersion]:
    created_at = datetime.now(UTC) - timedelta(days=age_days)
    document = Document(
        project_id=project_id,
        uploaded_by=uploaded_by,
        original_filename=filename,
        document_type=DocumentType.OTHER,
        current_version=1,
        is_active=True,
        created_at=created_at,
        updated_at=created_at,
    )
    db.add(document)
    db.flush()
    relative = f"{project_id}/{document.id}/v0001/source.txt"
    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        stored_filename="source.txt",
        mime_type="text/plain",
        file_extension=".txt",
        file_size_bytes=len(content),
        storage_path=relative,
        checksum_sha256=checksum or hashlib.sha256(content).hexdigest(),
        processing_status=processing_status,
        extracted_text=(
            content.decode() if processing_status == ProcessingStatus.PROCESSED else None
        ),
        extraction_metadata=(
            {"format": "txt", "character_count": len(content)}
            if processing_status == ProcessingStatus.PROCESSED
            else None
        ),
        extractor_version=("txt-v1" if processing_status == ProcessingStatus.PROCESSED else None),
        content_sha256=(
            content_hash or hashlib.sha256(content).hexdigest()
            if processing_status == ProcessingStatus.PROCESSED
            else None
        ),
        chunk_count=chunk_count if processing_status == ProcessingStatus.PROCESSED else 0,
        extraction_started_at=(
            created_at if processing_status == ProcessingStatus.PROCESSED else None
        ),
        extraction_completed_at=(
            created_at if processing_status == ProcessingStatus.PROCESSED else None
        ),
        created_at=created_at,
    )
    db.add(version)
    db.flush()
    actual = chunk_count if actual_chunks is None else actual_chunks
    if processing_status == ProcessingStatus.PROCESSED:
        for index in range(actual):
            db.add(
                DocumentChunk(
                    project_id=project_id,
                    document_id=document.id,
                    document_version_id=version.id,
                    chunk_index=index,
                    content=content.decode(),
                    source_kind=ChunkSourceKind.TEXT,
                    page_number=None,
                    sheet_name=None,
                    section_title=None,
                    character_count=len(content),
                    token_estimate=max(1, len(content) // 4),
                    chunk_metadata={"unit": index},
                    created_at=created_at,
                )
            )
    if create_file:
        path = Path(settings.raw_storage_root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    db.commit()
    return document, version


def _run(client: TestClient, token: str, project_id: uuid.UUID, payload: dict | None = None):
    return client.post(
        f"/api/v1/projects/{project_id}/data-quality/runs",
        headers=auth_headers(token),
        json=payload or {},
    )


def test_empty_project_generates_failed_finding_and_alert(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="empty-dq@example.com")
    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    body = response.json()["data"]
    assert body["status"] == "completed"
    assert body["failed_checks"] >= 1
    assert body["metrics"]["active_documents"] == 0
    assert db_session.scalar(select(DataQualityAlert)) is not None


def test_healthy_processed_document_scores_100_and_exposes_kpis(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="healthy-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    body = response.json()["data"]
    assert body["technical_score"] == 100.0
    metrics = body["metrics"]
    assert metrics["active_documents"] == 1
    assert metrics["processed_documents"] == 1
    assert metrics["processed_ratio_pct"] == 100.0
    assert metrics["total_chunks"] == 1
    assert metrics["total_raw_bytes"] == len(b"quality content")


def test_stale_document_creates_warning_and_custom_threshold_applies(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="stale-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        age_days=20,
    )
    response = _run(client, token, project_id, {"freshness_days": 10})
    assert response.status_code == 201
    body = response.json()["data"]
    assert body["warning_checks"] >= 1
    assert body["metrics"]["stale_documents"] == 1
    assert body["technical_score"] < 100


def test_failed_processing_and_missing_raw_file_create_high_alerts(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="alert-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        processing_status=ProcessingStatus.FAILED,
        create_file=False,
        chunk_count=0,
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201
    alerts = client.get(
        f"/api/v1/projects/{project_id}/data-quality/alerts",
        headers=auth_headers(token),
    )
    assert alerts.status_code == 200
    assert alerts.json()["meta"]["total"] >= 2
    codes = {
        finding.rule_code
        for finding in db_session.scalars(select(DataQualityFinding)).all()
        if finding.status.value == "failed"
    }
    assert "DQ_RAW_FILE_AVAILABLE" in codes
    assert "DQ_PROCESSING_SUCCESS" in codes


def test_duplicate_raw_and_curated_hashes_are_detected(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="duplicate-dq@example.com")
    shared = hashlib.sha256(b"same").hexdigest()
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        filename="one.txt",
        content=b"one",
        checksum=shared,
        content_hash=shared,
    )
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        filename="two.txt",
        content=b"two",
        checksum=shared,
        content_hash=shared,
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201
    metrics = response.json()["data"]["metrics"]
    assert metrics["duplicate_checksum_groups"] == 1
    assert metrics["duplicate_content_groups"] == 1
    assert response.json()["data"]["failed_checks"] >= 1
    assert response.json()["data"]["warning_checks"] >= 1


def test_chunk_mismatch_is_reported_as_failure(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="chunks-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        chunk_count=2,
        actual_chunks=1,
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201
    finding = db_session.scalar(
        select(DataQualityFinding).where(
            DataQualityFinding.rule_code == "DQ_CHUNK_COUNT_CONSISTENT"
        )
    )
    assert finding is not None
    assert finding.status.value == "failed"
    assert finding.measured_value == {
        "actual_chunk_count": 1,
        "actual_chunk_characters": len(b"quality content"),
    }


def test_ingestion_error_rate_threshold_generates_anomaly(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="events-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
    )
    for status in [IngestionEventStatus.SUCCEEDED, IngestionEventStatus.REJECTED]:
        db_session.add(
            IngestionEvent(
                project_id=project_id,
                document_id=None,
                document_version_id=None,
                event_type=IngestionEventType.UPLOAD,
                status=status,
                safe_message="safe",
                created_at=datetime.now(UTC),
            )
        )
    db_session.commit()
    response = _run(
        client, token, project_id, {"max_ingestion_error_rate_pct": 10}
    )
    assert response.status_code == 201
    finding = db_session.scalar(
        select(DataQualityFinding).where(
            DataQualityFinding.rule_code == "DQ_INGESTION_ERROR_RATE"
        )
    )
    assert finding is not None and finding.status.value == "failed"
    assert finding.measured_value["error_rate_pct"] == 50.0
    assert finding.measured_value["window_days"] == quality_settings.quality_event_window_days
    assert finding.measured_value["event_status_counts"]["rejected"] == 1
    assert finding.threshold["window_days"] == quality_settings.quality_event_window_days


def test_latest_dashboard_run_listing_and_findings_filters(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="browse-dq@example.com")
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        age_days=100,
    )
    first = _run(client, token, project_id)
    second = _run(client, token, project_id)
    assert first.status_code == second.status_code == 201
    latest_id = second.json()["data"]["id"]

    runs = client.get(
        f"/api/v1/projects/{project_id}/data-quality/runs?page_size=1",
        headers=auth_headers(token),
    )
    assert runs.status_code == 200
    assert runs.json()["meta"]["total"] == 2
    assert runs.json()["data"][0]["id"] == latest_id

    dashboard = client.get(
        f"/api/v1/projects/{project_id}/data-quality/dashboard/latest",
        headers=auth_headers(token),
    )
    assert dashboard.status_code == 200
    assert dashboard.json()["data"]["latest_run"]["id"] == latest_id

    findings = client.get(
        f"/api/v1/projects/{project_id}/data-quality/runs/{latest_id}/findings"
        "?status=warning&dimension=freshness",
        headers=auth_headers(token),
    )
    assert findings.status_code == 200
    assert findings.json()["meta"]["total"] == 1
    assert findings.json()["data"][0]["rule_code"] == "DQ_DOCUMENT_FRESHNESS"


def test_report_is_downloadable_safe_snapshot(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(client, make_user, email="report-dq@example.com")
    _document, version = _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
    )
    created = _run(client, token, project_id)
    run_id = created.json()["data"]["id"]
    response = client.get(
        f"/api/v1/projects/{project_id}/data-quality/runs/{run_id}/report",
        headers=auth_headers(token),
    )
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert response.json()["data"]["report_type"] == "technical_data_quality"
    assert response.json()["data"]["metrics"]["active_documents"] == 1
    assert version.storage_path not in response.text
    assert quality_settings.raw_storage_root not in response.text


def test_alert_acknowledgement_is_idempotent(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="ack-dq@example.com")
    _run(client, token, project_id)
    alert = db_session.scalar(select(DataQualityAlert))
    assert alert is not None
    url = f"/api/v1/projects/{project_id}/data-quality/alerts/{alert.id}/acknowledge"
    first = client.patch(url, headers=auth_headers(token))
    second = client.patch(url, headers=auth_headers(token))
    assert first.status_code == second.status_code == 200
    assert second.json()["data"]["status"] == "acknowledged"
    db_session.expire_all()
    stored = db_session.get(DataQualityAlert, alert.id)
    assert stored is not None and stored.status == DataQualityAlertStatus.ACKNOWLEDGED


def test_other_user_cannot_discover_project_quality_data(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _owner, owner_token, project_id = _project(
        client, make_user, email="owner-dq@example.com"
    )
    created = _run(client, owner_token, project_id)
    assert created.status_code == 201
    other, password = make_user(email="other-dq@example.com", role=UserRole.PROJECT_MANAGER)
    other_token = _login(client, other.email, password)
    response = client.get(
        f"/api/v1/projects/{project_id}/data-quality/runs",
        headers=auth_headers(other_token),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"


def test_administrator_can_assess_any_project(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _owner, _owner_token, project_id = _project(
        client, make_user, email="admin-target-dq@example.com"
    )
    admin, password = make_user(
        email="admin-dq@example.com", role=UserRole.ADMINISTRATOR
    )
    token = _login(client, admin.email, password)
    response = _run(client, token, project_id)
    assert response.status_code == 201
    assert response.json()["data"]["initiated_by"] == str(admin.id)


def test_missing_run_alert_and_invalid_payload_are_safe(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="missing-dq@example.com")
    missing_run = client.get(
        f"/api/v1/projects/{project_id}/data-quality/runs/{uuid.uuid4()}",
        headers=auth_headers(token),
    )
    assert missing_run.status_code == 404
    assert missing_run.json()["error"]["code"] == "QUALITY_RUN_NOT_FOUND"

    missing_alert = client.patch(
        f"/api/v1/projects/{project_id}/data-quality/alerts/{uuid.uuid4()}/acknowledge",
        headers=auth_headers(token),
    )
    assert missing_alert.status_code == 404
    assert missing_alert.json()["error"]["code"] == "QUALITY_ALERT_NOT_FOUND"

    invalid = _run(client, token, project_id, {"freshness_days": 0, "unknown": True})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "0" not in invalid.text


def test_run_rows_and_findings_are_persisted(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    _user, token, project_id = _project(client, make_user, email="persist-dq@example.com")
    response = _run(client, token, project_id)
    run_id = uuid.UUID(response.json()["data"]["id"])
    run = db_session.get(DataQualityRun, run_id)
    assert run is not None
    assert run.status.value == "completed"
    assert run.total_checks == run.passed_checks + run.warning_checks + run.failed_checks
    assert len(db_session.scalars(select(DataQualityFinding)).all()) == run.total_checks


def test_business_attention_signal_is_separate_from_technical_score(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="business-signal-dq@example.com",
    )
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        content=(
            b"Risque substantiel, retard persistant, poste vacant et restructuration. "
            b"La cible est partiellement atteinte."
        ),
    )

    response = _run(client, token, project_id)

    assert response.status_code == 201, response.text
    body = response.json()["data"]
    assert body["technical_score"] == 100.0
    signal = body["metrics"]["business_attention_signal"]
    assert signal["kind"] == "heuristic_attention_signal"
    assert signal["attention_index"] > 0
    assert signal["higher_means_more_review_needed"] is True
    assert signal["category_counts"]["risk"] >= 1
    assert signal["category_counts"]["delay"] >= 1


def test_business_attention_delay_signal_does_not_treat_plain_report_as_delay(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="business-signal-report@example.com",
    )
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        content=b"The financial report and annual reporting package were submitted on time.",
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    signal = response.json()["data"]["metrics"]["business_attention_signal"]
    assert signal["category_counts"]["delay"] == 0


def test_business_attention_delay_signal_detects_explicit_delay(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="business-signal-delay@example.com",
    )
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        content=b"The fiduciary report submission was delayed and remains overdue.",
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    signal = response.json()["data"]["metrics"]["business_attention_signal"]
    assert signal["category_counts"]["delay"] >= 2


def test_business_attention_pure_extension_has_no_delay_signal(
    client: TestClient,
    db_session: Session,
    make_user: MakeUser,
    quality_settings: Settings,
) -> None:
    user, token, project_id = _project(
        client,
        make_user,
        email="business-signal-pure-extension@example.com",
    )
    _seed_document(
        db_session,
        quality_settings,
        project_id=project_id,
        uploaded_by=user.id,
        content=b"A project extension was approved and the implementation period was prolonged.",
    )
    response = _run(client, token, project_id)
    assert response.status_code == 201, response.text
    signal = response.json()["data"]["metrics"]["business_attention_signal"]
    assert signal["category_counts"]["delay"] == 0
