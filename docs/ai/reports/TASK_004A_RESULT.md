# Task 004A Result

## Status

COMPLETED

## Files created

- `backend/app/api/v1/documents.py`
- `backend/app/ingestion/__init__.py`
- `backend/app/ingestion/base.py`
- `backend/app/ingestion/file_upload.py`
- `backend/app/ingestion/storage.py`
- `backend/app/ingestion/validation.py`
- `backend/app/models/document.py`
- `backend/app/repositories/document_repository.py`
- `backend/app/schemas/document.py`
- `backend/app/services/document_service.py`
- `backend/migrations/versions/8b4f2c9d7a10_create_document_ingestion.py`
- `backend/tests/test_documents.py`
- `backend/tests/test_document_concurrency_postgres.py`
- `docs/ai/reports/TASK_004A_RESULT.md`

## Files modified

- `.env.example`
- `.gitignore`
- `README.md`
- `backend/.env.example`
- `backend/Dockerfile`
- `backend/README.md`
- `backend/app/api/v1/__init__.py`
- `backend/app/core/config.py`
- `backend/app/models/__init__.py`
- `backend/migrations/env.py`
- `backend/requirements.txt`
- `docker-compose.yml`
- `scripts/setup-env.ps1`

## Migration

Revision `8b4f2c9d7a10` creates:

- `documents`
- `document_versions`
- `ingestion_events`

SQLite validation completed successfully:

```text
alembic upgrade head
alembic downgrade -1
alembic upgrade head
```

PostgreSQL runtime migration remains a local Docker check.

## Ingestion architecture

A reusable `IngestionConnector` protocol was added with a production `FileUploadConnector`. Local raw storage is isolated behind `LocalRawStorage`, allowing a future object-storage implementation without changing API routes.

API and database connectors are documented as future work and were intentionally not implemented. Arbitrary URL ingestion is excluded to avoid SSRF and credential-design risks.

## Endpoints

- `POST /api/v1/projects/{project_id}/documents`
- `GET /api/v1/projects/{project_id}/documents`
- `GET /api/v1/projects/{project_id}/documents/{document_id}`
- `GET /api/v1/projects/{project_id}/documents/{document_id}/versions`
- `GET /api/v1/projects/{project_id}/documents/{document_id}/versions/{version_number}/download`
- `DELETE /api/v1/projects/{project_id}/documents/{document_id}`

## Validation and security controls

- Streaming size enforcement
- SHA-256 calculation during upload
- PDF signature verification
- DOCX/XLSX OOXML package verification
- ZIP traversal, encryption, entry-count, and expansion limits
- UTF-8 and binary-content TXT checks
- Macro-enabled Office rejection
- Display-filename normalization
- Server-generated storage paths
- Project-scoped authorization with 404 concealment
- Safe error envelopes without storage paths or stack traces
- Project-scoped PostgreSQL advisory lock for concurrent duplicates

## Raw storage behavior

Files are stored immutably as:

```text
<project_uuid>/<document_uuid>/vNNNN/source.ext
```

Docker mounts a backend-only named volume at `/app/storage/raw`. Local non-Docker execution defaults to `backend/storage/raw`, which is ignored by Git.

## Duplicate and versioning behavior

- Same-project checksum duplicates are rejected with HTTP 409.
- Equal files in different projects are allowed.
- Replacement uploads create the next immutable version.
- Existing versions remain untouched.
- Successful upload, replacement, and soft deletion increment the project knowledge-base version.
- Soft deletion is idempotent and keeps files and rows.

## Commands executed

```text
python -m compileall -q app tests
pytest -q
alembic upgrade head
alembic downgrade -1
alembic upgrade head
```

## Test results

```text
104 passed, 2 skipped
```

The skipped tests require a dedicated disposable PostgreSQL database:

- concurrent administrator mutation test from Task 002B;
- concurrent same-project duplicate-ingestion test from Task 004A.

The execution environment lacked downloadable `pwdlib` and `redis` packages, so local compatibility shims were used only to execute the existing test suite. Production dependency declarations remain unchanged and include the real packages.

Ruff and mypy binaries were unavailable in the execution environment. Source compilation, the complete pytest suite, migration round-trip, line-length review, and YAML parsing were completed.

## Docker/PostgreSQL checks

Not executed because Docker is unavailable in the build environment.

Required locally:

```powershell
.\scripts\start-dev.ps1
docker compose exec backend alembic upgrade head
.\scripts\check-dev.ps1
```

Optional concurrency validation requires `TEST_POSTGRES_DATABASE_URL` pointing to a dedicated disposable database.

## Deviations

- Content extraction, chunks, embeddings, quality evaluation, and curated/silver storage were not implemented by design.
- Crash-level orphan-file reconciliation is deferred to a future maintenance task; transaction-level compensation cleanup is implemented.

## Remaining issues

- Run Ruff and mypy in the normal project development environment.
- Validate the migration and named raw-storage volume through local Docker/PostgreSQL.
- Add a periodic orphan-file reconciliation command in a later operations task.

## Recommended next step

Task 004B — document extraction, normalization, structured metadata, and curated/silver storage.
