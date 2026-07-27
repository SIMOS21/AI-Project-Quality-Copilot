"""Optional PostgreSQL integration test for pgvector and full-text retrieval.

Set TEST_POSTGRES_DATABASE_URL to a dedicated disposable PostgreSQL database.
The test recreates all tables and must never target shared data.
"""

from __future__ import annotations

import hashlib
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
from app.models.document import (
    ChunkSourceKind,
    Document,
    DocumentChunk,
    DocumentType,
    DocumentVersion,
    ProcessingStatus,
)
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.schemas.retrieval import RetrievalMode
from app.services.embedding_service import run_indexing
from app.services.retrieval_service import search_project

pytestmark = pytest.mark.postgres_integration


def test_postgres_hybrid_search_uses_pgvector_and_full_text() -> None:
    url = os.getenv("TEST_POSTGRES_DATABASE_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_DATABASE_URL is not configured")

    engine = create_engine(url, pool_pre_ping=True, future=True)
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    settings = Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        database_url=url,
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        embedding_dimensions=1024,
        rerank_provider="none",
    )

    with Session(engine) as db:
        actor = User(
            full_name="Retrieval Owner",
            email="retrieval-postgres@example.com",
            password_hash=hash_password("StrongPassword123"),
            role=UserRole.PROJECT_MANAGER,
            is_active=True,
        )
        db.add(actor)
        db.flush()
        project = Project(
            name="PostgreSQL Retrieval",
            status=ProjectStatus.ACTIVE,
            owner_id=actor.id,
        )
        db.add(project)
        db.flush()
        content = "Critical audit action is owned by Alice"
        document = Document(
            project_id=project.id,
            uploaded_by=actor.id,
            original_filename="audit.txt",
            document_type=DocumentType.AUDIT_REPORT,
            current_version=1,
            is_active=True,
        )
        db.add(document)
        db.flush()
        version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            stored_filename="audit.txt",
            mime_type="text/plain",
            file_extension=".txt",
            file_size_bytes=len(content.encode()),
            storage_path="test/audit.txt",
            checksum_sha256=hashlib.sha256(content.encode()).hexdigest(),
            processing_status=ProcessingStatus.PROCESSED,
            extracted_text=content,
            extraction_metadata={"format": "txt"},
            extractor_version="txt:1",
            content_sha256=hashlib.sha256(content.encode()).hexdigest(),
            chunk_count=1,
        )
        db.add(version)
        db.flush()
        db.add(
            DocumentChunk(
                project_id=project.id,
                document_id=document.id,
                document_version_id=version.id,
                chunk_index=0,
                content=content,
                source_kind=ChunkSourceKind.TEXT,
                character_count=len(content),
                token_estimate=max(1, len(content) // 4),
            )
        )
        db.commit()
        db.refresh(actor)
        db.refresh(project)

        run_indexing(
            db,
            settings=settings,
            actor=actor,
            project_id=project.id,
            force=False,
            document_id=None,
            version_number=None,
        )
        outcome = search_project(
            db,
            settings=settings,
            actor=actor,
            project_id=project.id,
            query="critical audit Alice",
            mode=RetrievalMode.HYBRID,
            top_k=5,
            candidate_k=10,
            document_ids=[],
            document_types=[],
            source_kinds=[],
            rerank=False,
        )
        assert len(outcome.results) == 1
        assert outcome.vector_candidates == 1
        assert outcome.lexical_candidates == 1
        assert outcome.results[0].context.document.original_filename == "audit.txt"

    Base.metadata.drop_all(engine)
    engine.dispose()
