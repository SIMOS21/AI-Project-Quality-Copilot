# Task 004B Result

## Status

COMPLETED — local Docker/PostgreSQL smoke test still required.

## Objective completed

Implemented the curated/silver transformation layer for immutable raw document versions:

```text
raw/bronze file
→ format-specific extraction
→ deterministic normalization
→ source-aware chunking
→ curated PostgreSQL persistence
→ safe processing event log
```

No embeddings, vector search, quality scoring, RAG, or frontend document UI were added.

## Files created

- `backend/app/processing/__init__.py`
- `backend/app/processing/base.py`
- `backend/app/processing/errors.py`
- `backend/app/processing/normalization.py`
- `backend/app/processing/chunking.py`
- `backend/app/processing/registry.py`
- `backend/app/processing/extractors/__init__.py`
- `backend/app/processing/extractors/pdf.py`
- `backend/app/processing/extractors/docx.py`
- `backend/app/processing/extractors/xlsx.py`
- `backend/app/processing/extractors/text.py`
- `backend/app/services/processing_service.py`
- `backend/migrations/versions/c7d1e4a9b2f0_add_curated_document_processing.py`
- `backend/tests/test_document_processing.py`
- `docs/ai/reports/TASK_004B_RESULT.md`

## Files modified

- `.env.example`
- `README.md`
- `backend/.env.example`
- `backend/README.md`
- `backend/requirements.txt`
- `backend/app/api/v1/documents.py`
- `backend/app/core/config.py`
- `backend/app/models/document.py`
- `backend/app/repositories/document_repository.py`
- `backend/app/schemas/document.py`
- `docker-compose.yml`
- `docs/ai/01_ARCHITECTURE.md`

## Migration

Revision:

```text
c7d1e4a9b2f0
```

Changes:

- adds processing and curated-content fields to `document_versions`;
- creates `document_chunks`;
- creates `processing_events`;
- adds source, version, project, and processing indexes;
- adds safety and uniqueness constraints.

Validated on SQLite:

```text
alembic upgrade head: PASS
alembic downgrade -1: PASS
alembic upgrade head: PASS
current head: c7d1e4a9b2f0
```

## Extractors

### PDF

- PyMuPDF;
- page-level provenance;
- page-count safety limit;
- image-only/blank PDF produces `NO_EXTRACTABLE_CONTENT`;
- empty-page warning metadata.

### DOCX

- python-docx;
- paragraphs and tables extracted in original document order;
- heading styles preserved as section context;
- unit-count safety limit.

### XLSX

- openpyxl read-only/data-only mode;
- sheet names and row ranges preserved;
- deterministic normalization for numbers, booleans, dates, times, and text;
- sheet and row safety limits.

### TXT

- UTF-8 content;
- Unicode NFC normalization;
- newline normalization;
- bounded blank lines;
- unsafe control-character removal.

## Curated/silver behavior

- normalized full text is stored on the immutable `document_version`;
- normalized text receives a SHA-256 content hash;
- chunks store project, document, version, page/sheet/section, source kind, character count, and token estimate;
- chunks do not mix page or sheet provenance;
- successful reprocessing atomically replaces prior chunks;
- successful processing/reprocessing increments `knowledge_base_version`;
- raw files remain unchanged.

## Processing lifecycle and consistency

- run states: `uploaded|failed|processed → processing → processed|failed`;
- `processing_run_id` prevents stale finalization;
- PostgreSQL advisory and row locks serialize version processing;
- processing claims and results are audited through `processing_events`;
- failures return safe public messages and never expose storage paths;
- previous raw files are never deleted by transformation failures.

## Endpoints

- `POST /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/process`
- `POST /api/v1/projects/{project_id}/documents/{document_id}/reprocess`
- `GET /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/content`
- `GET /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/chunks`

Normal document detail/version responses now include safe processing metadata, without `storage_path` or raw internal paths.

## Configuration added

```env
MAX_PDF_PAGES=2000
MAX_DOCX_UNITS=100000
MAX_XLSX_SHEETS=200
MAX_XLSX_ROWS=100000
MAX_EXTRACTED_CHARACTERS=5000000
CHUNK_SIZE_CHARS=1200
CHUNK_OVERLAP_CHARS=150
```

## Dependencies added

- `PyMuPDF>=1.24,<2.0`
- `python-docx>=1.1,<2.0`
- `openpyxl>=3.1,<4.0`

Versions exercised during review:

- PyMuPDF 1.26.7
- python-docx 1.2.0
- openpyxl 3.1.5

## Commands executed

```text
python -m compileall -q app tests migrations
pytest -q
alembic upgrade head
alembic downgrade -1
alembic upgrade head
alembic current
```

Docker Compose YAML was parsed successfully with the four expected services.

## Test results

```text
122 passed
2 skipped
```

The skipped tests are the existing optional PostgreSQL concurrency tests requiring a disposable PostgreSQL database.

The full suite was executed in an isolated review environment. Because the environment did not provide `pwdlib` and `redis`, compatible temporary test-only import stubs were used outside the repository for those already-existing modules. The new extraction code used the real PyMuPDF, python-docx, openpyxl, FastAPI, SQLAlchemy, and SQLite packages.

## Checks unavailable in the review environment

- Docker runtime/build;
- real PostgreSQL migration and advisory-lock execution;
- Ruff command;
- mypy command;
- dependency audit against an external package index.

These limitations are reported explicitly and are not claimed as passed.

## Local checks still required

```powershell
.\scripts\start-dev.ps1
docker compose exec backend alembic upgrade head
.\scripts\check-dev.ps1
```

Then perform one real upload and process request for PDF, DOCX, XLSX, and TXT.

## Deviations

- Processing is synchronous in Task 004B. Redis-backed jobs are deferred.
- OCR is not implemented. Image-only PDFs fail safely.
- Embeddings and the pgvector column are deferred to the next AI/RAG data task.
- Project members remain deferred; document access is administrator or project owner only.

## Remaining issues

- Crash-level recovery of a process interrupted after claim but before finalization needs a future stale-run recovery job.
- Large production workloads should move extraction to a Redis worker.
- Formula cells without cached values may be empty in `data_only` XLSX mode.

## Recommended next step

Run a combined local Docker/PostgreSQL smoke test for Tasks 004A and 004B, then implement Task 004C: preliminary data-quality rules, ingestion/processing KPIs, anomaly detection, and a quality report endpoint.
