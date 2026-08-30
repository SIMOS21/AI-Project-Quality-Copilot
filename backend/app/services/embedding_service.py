"""Incremental embedding generation and pgvector indexing service."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.embeddings.base import (
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    validate_embeddings,
)
from app.embeddings.factory import embedding_provider_is_configured, get_embedding_provider
from app.models.document import DocumentChunk, ProcessingStatus
from app.models.embedding import EmbeddingRun, EmbeddingRunStatus
from app.models.project import ProjectStatus
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.repositories.embedding_repository import EmbeddingRepository
from app.services.project_service import ProjectArchivedError, get_project


class EmbeddingServiceError(Exception):
    code = "EMBEDDING_ERROR"
    safe_message = "The embedding index operation could not be completed."


class EmbeddingRunNotFoundError(EmbeddingServiceError):
    code = "EMBEDDING_RUN_NOT_FOUND"
    safe_message = "Embedding run not found."


class EmbeddingLimitExceededError(EmbeddingServiceError):
    code = "EMBEDDING_LIMIT_EXCEEDED"
    safe_message = "The project contains too many chunks for one embedding run."


class EmbeddingInputTooLargeError(EmbeddingServiceError):
    code = "EMBEDDING_INPUT_TOO_LARGE"
    safe_message = "A document chunk exceeds the configured embedding input limit."


class EmbeddingDocumentNotFoundError(EmbeddingServiceError):
    code = "EMBEDDING_DOCUMENT_NOT_FOUND"
    safe_message = "Document or document version not found."


class EmbeddingDocumentNotProcessedError(EmbeddingServiceError):
    code = "EMBEDDING_DOCUMENT_NOT_PROCESSED"
    safe_message = "The selected document version has not been processed successfully."


@dataclass(frozen=True)
class EmbeddingStatus:
    project_id: uuid.UUID
    provider: str
    model: str
    dimensions: int
    provider_configured: bool
    eligible_chunks: int
    indexed_chunks: int
    pending_chunks: int
    coverage_pct: float
    last_completed_run: EmbeddingRun | None


def _content_hash(chunk: DocumentChunk) -> str:
    return hashlib.sha256(chunk.content.encode("utf-8")).hexdigest()


def _fail_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    safe_message: str,
    total_chunks: int | None = None,
    failed_chunks: int | None = None,
) -> None:
    try:
        db.rollback()
        run = db.get(EmbeddingRun, run_id)
        if run is None:
            return
        run.status = EmbeddingRunStatus.FAILED
        if total_chunks is not None:
            run.total_chunks = total_chunks
        if failed_chunks is not None:
            run.failed_chunks = failed_chunks
        run.safe_error_message = safe_message[:500]
        run.completed_at = utcnow()
        db.commit()
    except Exception:
        db.rollback()


def run_indexing(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
    force: bool,
    document_id: uuid.UUID | None,
    version_number: int | None,
) -> EmbeddingRun:
    project = get_project(db, actor=actor, project_id=project_id)
    if project.status == ProjectStatus.ARCHIVED:
        raise ProjectArchivedError()

    if document_id is not None:
        document_repo = DocumentRepository(db)
        document = document_repo.get_document(project_id, document_id)
        if document is None or not document.is_active:
            raise EmbeddingDocumentNotFoundError()
        selected_version_number = version_number or document.current_version
        selected_version = document_repo.get_version(document.id, selected_version_number)
        if selected_version is None:
            raise EmbeddingDocumentNotFoundError()
        if (
            selected_version.processing_status != ProcessingStatus.PROCESSED
            or selected_version.chunk_count <= 0
        ):
            raise EmbeddingDocumentNotProcessedError()

    provider = get_embedding_provider(settings)
    identity = provider.identity
    repo = EmbeddingRepository(db)
    run = EmbeddingRun(
        project_id=project_id,
        initiated_by=actor.id,
        provider=identity.provider,
        model=identity.model,
        dimensions=identity.dimensions,
        status=EmbeddingRunStatus.RUNNING,
        force_reindex=force,
        scoped_document_id=document_id,
        scoped_version_number=version_number,
        started_at=utcnow(),
    )
    try:
        repo.create_run(run)
        db.commit()
        db.refresh(run)
        run_id = run.id
    except Exception:
        db.rollback()
        raise

    try:
        chunks = repo.eligible_chunks(
            project_id, document_id=document_id, version_number=version_number
        )
        total_chunks = len(chunks)
        if total_chunks > settings.embedding_max_chunks_per_run:
            _fail_run(
                db,
                run_id=run_id,
                safe_message=EmbeddingLimitExceededError.safe_message,
                total_chunks=total_chunks,
                failed_chunks=total_chunks,
            )
            raise EmbeddingLimitExceededError()

        hashes = {chunk.id: _content_hash(chunk) for chunk in chunks}
        existing = repo.existing_for_chunks(
            [chunk.id for chunk in chunks],
            provider=identity.provider,
            model=identity.model,
        )
        to_embed: list[DocumentChunk] = []
        skipped = 0
        for chunk in chunks:
            row = existing.get(chunk.id)
            unchanged = (
                row is not None
                and row.content_sha256 == hashes[chunk.id]
                and row.dimensions == identity.dimensions
            )
            if unchanged and not force:
                skipped += 1
            else:
                if len(chunk.content) > settings.embedding_max_input_chars:
                    _fail_run(
                        db,
                        run_id=run_id,
                        safe_message=EmbeddingInputTooLargeError.safe_message,
                        total_chunks=total_chunks,
                        failed_chunks=1,
                    )
                    raise EmbeddingInputTooLargeError()
                to_embed.append(chunk)

        generated: dict[uuid.UUID, list[float]] = {}
        for start in range(0, len(to_embed), settings.embedding_batch_size):
            batch = to_embed[start : start + settings.embedding_batch_size]
            vectors = validate_embeddings(
                getattr(provider, "embed_passages", provider.embed)(
                    [chunk.content for chunk in batch]
                ),
                expected_count=len(batch),
                dimensions=identity.dimensions,
            )
            generated.update(
                {chunk.id: vector for chunk, vector in zip(batch, vectors, strict=True)}
            )

        repo.acquire_project_lock(project_id)
        current_project = get_project(db, actor=actor, project_id=project_id)
        if current_project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()
        current_chunks = repo.eligible_chunks(
            project_id, document_id=document_id, version_number=version_number
        )
        current_by_id = {chunk.id: chunk for chunk in current_chunks}
        current_existing = repo.existing_for_chunks(
            list(generated), provider=identity.provider, model=identity.model
        )
        embedded = 0
        concurrently_changed = 0
        for chunk_id, vector in generated.items():
            current = current_by_id.get(chunk_id)
            if current is None or _content_hash(current) != hashes[chunk_id]:
                concurrently_changed += 1
                continue
            repo.upsert_embedding(
                chunk=current,
                run_id=run_id,
                provider=identity.provider,
                model=identity.model,
                dimensions=identity.dimensions,
                content_sha256=hashes[chunk_id],
                embedding=vector,
                existing=current_existing.get(chunk_id),
            )
            embedded += 1

        stored_run = db.get(EmbeddingRun, run_id)
        if stored_run is None:
            raise EmbeddingRunNotFoundError()
        stored_run.status = EmbeddingRunStatus.COMPLETED
        stored_run.total_chunks = total_chunks
        stored_run.embedded_chunks = embedded
        stored_run.skipped_chunks = skipped + concurrently_changed
        stored_run.failed_chunks = 0
        stored_run.safe_error_message = None
        stored_run.completed_at = utcnow()
        db.commit()
        db.refresh(stored_run)
        return stored_run
    except (EmbeddingServiceError, ProjectArchivedError) as exc:
        safe_message = (
            "Archived projects cannot be reindexed."
            if isinstance(exc, ProjectArchivedError)
            else exc.safe_message
        )
        _fail_run(db, run_id=run_id, safe_message=safe_message)
        raise
    except EmbeddingProviderConfigurationError:
        _fail_run(
            db,
            run_id=run_id,
            safe_message=EmbeddingProviderConfigurationError.safe_message,
        )
        raise
    except EmbeddingProviderError:
        _fail_run(
            db,
            run_id=run_id,
            safe_message=EmbeddingProviderError.safe_message,
            failed_chunks=1,
        )
        raise
    except Exception:
        _fail_run(db, run_id=run_id, safe_message=EmbeddingServiceError.safe_message)
        raise


def get_index_status(
    db: Session,
    *,
    settings: Settings,
    actor: User,
    project_id: uuid.UUID,
) -> EmbeddingStatus:
    get_project(db, actor=actor, project_id=project_id)
    repo = EmbeddingRepository(db)
    chunks = repo.eligible_chunks(project_id)
    hashes = {chunk.id: _content_hash(chunk) for chunk in chunks}
    existing = repo.existing_for_chunks(
        list(hashes),
        provider=settings.embedding_provider.strip().lower(),
        model=settings.embedding_model,
    )
    indexed = sum(
        1
        for chunk_id, content_hash in hashes.items()
        if (row := existing.get(chunk_id)) is not None
        and row.content_sha256 == content_hash
        and row.dimensions == settings.embedding_dimensions
    )
    total = len(chunks)
    pending = max(total - indexed, 0)
    coverage = round((indexed / total) * 100, 2) if total else 0.0
    return EmbeddingStatus(
        project_id=project_id,
        provider=settings.embedding_provider.strip().lower(),
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        provider_configured=embedding_provider_is_configured(settings),
        eligible_chunks=total,
        indexed_chunks=indexed,
        pending_chunks=pending,
        coverage_pct=coverage,
        last_completed_run=repo.last_completed_run(project_id),
    )


def list_embedding_runs(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[EmbeddingRun], int]:
    get_project(db, actor=actor, project_id=project_id)
    return EmbeddingRepository(db).list_runs(project_id, page=page, page_size=page_size)


def get_embedding_run(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
) -> EmbeddingRun:
    get_project(db, actor=actor, project_id=project_id)
    run = EmbeddingRepository(db).get_run(project_id, run_id)
    if run is None:
        raise EmbeddingRunNotFoundError()
    return run
