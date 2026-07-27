"""Optional PostgreSQL test for same-project duplicate upload serialization.

Set TEST_POSTGRES_DATABASE_URL to a dedicated disposable PostgreSQL database.
The test recreates all tables and must never target shared data.
"""

import io
import os
import tempfile
import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
from app.models.document import Document, DocumentType, DocumentVersion
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.services.document_service import DuplicateDocumentError, upload_document

pytestmark = pytest.mark.postgres_integration


def test_concurrent_identical_uploads_create_only_one_version() -> None:
    url = os.getenv("TEST_POSTGRES_DATABASE_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_DATABASE_URL is not configured")

    engine = create_engine(url, pool_pre_ping=True, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db:
        actor = User(
            full_name="Upload Owner",
            email="upload-owner@example.com",
            password_hash=hash_password("StrongPassword123"),
            role=UserRole.PROJECT_MANAGER,
            is_active=True,
        )
        db.add(actor)
        db.flush()
        project = Project(
            name="Concurrent Ingestion",
            status=ProjectStatus.ACTIVE,
            owner_id=actor.id,
        )
        db.add(project)
        db.commit()
        actor_id = actor.id
        project_id = project.id

    with tempfile.TemporaryDirectory() as storage_root:
        settings = Settings(
            jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
            database_url=url,
            raw_storage_root=storage_root,
        )
        barrier = threading.Barrier(2)
        outcomes: list[str] = []

        def ingest() -> None:
            with session_factory() as db:
                actor = db.get(User, actor_id)
                assert actor is not None
                barrier.wait()
                try:
                    upload_document(
                        db,
                        settings=settings,
                        actor=actor,
                        project_id=project_id,
                        filename="same.pdf",
                        source_file=io.BytesIO(b"%PDF-1.7\nsame\n%%EOF"),
                        document_type=DocumentType.OTHER,
                        replace_document_id=None,
                    )
                    outcomes.append("success")
                except DuplicateDocumentError:
                    outcomes.append("duplicate")

        threads = [threading.Thread(target=ingest), threading.Thread(target=ingest)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        with session_factory() as db:
            documents = db.execute(select(func.count()).select_from(Document)).scalar_one()
            versions = db.execute(select(func.count()).select_from(DocumentVersion)).scalar_one()

        assert sorted(outcomes) == ["duplicate", "success"]
        assert documents == 1
        assert versions == 1
        assert len(list(Path(storage_root).glob(f"{project_id}/**/source.pdf"))) == 1

    Base.metadata.drop_all(engine)
    engine.dispose()
