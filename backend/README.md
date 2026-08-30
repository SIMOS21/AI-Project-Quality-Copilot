# Backend — AI Project Quality Copilot

FastAPI backend. See the root `README.md` for the full-stack quick
start (Docker Compose, Windows PowerShell scripts). This document
covers backend-specific detail: authentication/RBAC, project management,
raw/bronze ingestion, curated/silver processing, environment variables,
migrations, and test commands.

## Authentication endpoints

| Method & path | Auth required | Description |
|---|---|---|
| `POST /api/v1/auth/register` | No | Create an account. Always creates `role=project_member`, `is_active=true`. A request containing `role` is rejected (422) rather than silently ignored. |
| `POST /api/v1/auth/login` | No | Exchange email + password for a JWT access token. Unknown email, wrong password, and inactive accounts all return the same generic `401 INVALID_CREDENTIALS`. |
| `GET /api/v1/auth/me` | Bearer token | Return the current authenticated user. |

## Administrator user-management endpoints

All of the following require a Bearer token for an **active administrator**;
any other role gets `403 INSUFFICIENT_PERMISSIONS`, and a missing/invalid
token gets `401` (not 403).

| Method & path | Description |
|---|---|
| `GET /api/v1/users` | List users. Query params: `page` (default 1), `page_size` (default 20, max 100), `role`, `is_active`, `search` (matches email or full name). |
| `GET /api/v1/users/{user_id}` | Fetch a single user. `404 USER_NOT_FOUND` if absent. |
| `PATCH /api/v1/users/{user_id}/role` | Change a user's role. Body: `{"role": "quality_manager"}`. |
| `PATCH /api/v1/users/{user_id}/status` | Change a user's active status. Body: `{"is_active": false}`. |

Both `PATCH` endpoints refuse to let an administrator target **themselves**
(`403 CANNOT_MODIFY_SELF`) and refuse any change that would leave the
system with **zero** active administrators (`409 LAST_ACTIVE_ADMINISTRATOR`).

**Public registration always creates `project_member`.** Privileged
roles (`administrator`, `project_manager`, `quality_manager`) can only
be assigned afterward, by an existing administrator, through
`PATCH /api/v1/users/{user_id}/role`.

**Only access tokens exist in this task.** There is no refresh token,
password reset, or email verification yet — all deferred to a later
task. Access tokens last `ACCESS_TOKEN_EXPIRE_MINUTES` (default 60)
and cannot be revoked before they expire (there is no token blocklist
in this task, though deactivating the underlying user does immediately
block further use of any of their tokens — see below).

## Project management endpoints (Task 003A)

All of the following require a Bearer token for **any authenticated,
active user** — there is no role restriction on the dependency itself
for read/list/update/archive; instead, each project's visibility is
resolved per-request (see the Authorization rules below). Creation is
the one exception: only administrators and project managers may
create a project.

| Method & path | Auth | Description |
|---|---|---|
| `POST /api/v1/projects` | Administrator or project manager | Create a project. The caller always becomes `owner_id`. |
| `GET /api/v1/projects` | Any authenticated user | List projects. Query params: `page` (default 1), `page_size` (default 20, max 100), `status`, `search` (matches name or description). |
| `GET /api/v1/projects/{project_id}` | Any authenticated user | Fetch a single project. `404 PROJECT_NOT_FOUND` if absent or not owned by the caller. |
| `PATCH /api/v1/projects/{project_id}` | Any authenticated user | Update `name`, `description`, and/or `status`. Partial: send only the fields you want to change. |
| `DELETE /api/v1/projects/{project_id}` | Any authenticated user | Archive (soft-delete) a project. Idempotent; the row is never deleted. Returns `204`. |

### Authorization rules

- **Create**: administrator or project manager only
  (`403 INSUFFICIENT_PERMISSIONS` for anyone else). `owner_id` is
  never accepted from the request body — the schema has no such
  field, so sending one is a `422`, not a silent no-op.
- **List**: administrators see every project; project managers see
  only projects they own; quality managers and project members get an
  **empty list** (`200`, not `403`) — having no accessible projects
  isn't an authorization failure.
- **Read / update / archive**: an administrator can act on any
  project; anyone else only on a project they own
  (`owner_id == caller.id`). Every other case — including a project
  that genuinely doesn't exist — returns the same
  `404 PROJECT_NOT_FOUND`, so the response never reveals whether an
  inaccessible id belongs to someone else or doesn't exist at all.

### Update rules

- At least one of `name`, `description`, `status` must be present —
  an empty body is `422`.
- Omitting a field leaves it unchanged; explicitly sending
  `"description": null` clears it (`name`, unlike `description`, is
  not nullable at the database level, so an explicit `null` for
  `name` is rejected).
- `status` may only move between `draft` and `active` through this
  endpoint — sending `"status": "archived"` here is `422`; use
  `DELETE` to archive.
- `owner_id` and `knowledge_base_version` can never be changed through
  this endpoint (again: not present on the schema, so including them
  is `422`).
- An **archived** project cannot be updated at all
  (`409 PROJECT_ARCHIVED`) until it's un-archived — which nothing in
  this task provides, by design; archiving is currently one-way.

### Concurrency

`PATCH` and `DELETE` both load the target project with
`SELECT ... FOR UPDATE` on PostgreSQL (see `ProjectRepository.get_by_id_for_update`,
mirroring the pattern already used for administrator mutations — see
"Task 002B hardening" below). Two concurrent requests against the
*same* project cannot silently overwrite one another: the second
blocks until the first transaction commits, then reads the
already-updated row. `CREATE` and `LIST` don't need this — a create
only ever inserts a new row, and a list read has no update to lose.

## Security notes

- Passwords are hashed with Argon2 (`pwdlib[argon2]`); the hash is
  never included in any API response or log line.
- JWTs are signed with `HS256` by default and carry `sub` (user UUID),
  `iat`, `exp`, and a unique `jti`.
- `GET /api/v1/auth/me` and every route depending on `require_roles(...)`
  load the user **from the database on every request** — a token for a
  deleted, missing, or deactivated user is rejected (`401 INVALID_TOKEN`)
  even if the token's signature and expiry are still otherwise valid.
- Login performs a dummy password verification when the email is
  unknown, so a failed login takes comparable time whether or not the
  account exists — a simple mitigation against user-enumeration by
  timing.

## Environment variables (new in this task)

Add to `backend/.env` (see `backend/.env.example` for a development
placeholder):

```env
JWT_SECRET_KEY=<a long random value — the app refuses to start without one>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
PASSWORD_MIN_LENGTH=12
```

`JWT_SECRET_KEY` has **no built-in default** — this is deliberate, so
the application cannot accidentally run in production with a weak,
hardcoded secret. Generate your own value for anything beyond local
development:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Optional, read only by the admin-bootstrap CLI below (leave unset
otherwise):

```env
INITIAL_ADMIN_FULL_NAME=
INITIAL_ADMIN_EMAIL=
INITIAL_ADMIN_PASSWORD=
```

## Database migrations (Alembic)

```bash
# from backend/, with DATABASE_URL and JWT_SECRET_KEY set (e.g. via .env)
alembic upgrade head        # apply all migrations
alembic downgrade -1        # roll back the most recent migration
alembic current              # show the currently applied revision
```

The first migration (`0e698d760a57_create_users.py`) creates the
`users` table: UUID primary key, unique `email`, Argon2 `password_hash`,
a `role` column constrained by a `CHECK` to the four supported roles,
`is_active`, and timezone-aware `created_at`/`updated_at`. Its
`downgrade()` drops only what `upgrade()` created (the table and its
one extra index) — there is no separate database-level enum type to
clean up.

The second migration (`3e0dc49c04fe_create_projects.py`, Task 003A)
creates the `projects` table: UUID primary key, `owner_id` as a
foreign key to `users.id`, a `status` column constrained by a `CHECK`
to `draft`/`active`/`archived`, `knowledge_base_version` constrained
by a `CHECK` to `>= 1`, and indexes on `owner_id` and `status`. Its
`downgrade()` likewise drops only what its own `upgrade()` created
(the table and its two indexes) — `users` is untouched.

### Windows PowerShell

```powershell
docker compose exec backend alembic upgrade head
```

## Creating the first administrator

There is no automatic admin account created on startup. Run the
bootstrap CLI explicitly, with `INITIAL_ADMIN_*` set:

```powershell
docker compose exec backend python -m app.cli.create_admin
```

```bash
# without Docker
INITIAL_ADMIN_FULL_NAME="Your Name" `
INITIAL_ADMIN_EMAIL="admin@example.com" `
INITIAL_ADMIN_PASSWORD="ChangeThisPassword123" `
python -m app.cli.create_admin
```

The command is idempotent:

- If an administrator already exists at that email, it prints a
  message and exits `0` — safe to re-run (e.g. in a startup script).
- If a **non-administrator** account already exists at that email, it
  refuses to modify it and exits `1` — change that user's role
  explicitly via the admin API instead.
- It never prints the password or its hash.

## Example requests (PowerShell)

```powershell
# Register
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/register `
  -ContentType "application/json" `
  -Body '{"full_name":"Mohamed En-Nasiri","email":"mohamed@example.com","password":"StrongPassword123"}'

# Log in
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login `
  -ContentType "application/json" `
  -Body '{"email":"mohamed@example.com","password":"StrongPassword123"}'
$token = $login.data.access_token

# Current user
Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/me `
  -Headers @{ Authorization = "Bearer $token" }

# List users (administrator token required)
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/users?page=1&page_size=20" `
  -Headers @{ Authorization = "Bearer $token" }

# Create a project (administrator or project manager token required)
$project = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/projects `
  -ContentType "application/json" `
  -Headers @{ Authorization = "Bearer $token" } `
  -Body '{"name":"Automotive Alpha","description":"Quality review project"}'
$projectId = $project.data.id

# List my projects
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/projects?page=1&page_size=20" `
  -Headers @{ Authorization = "Bearer $token" }

# Update a project
Invoke-RestMethod -Method Patch -Uri "http://localhost:8000/api/v1/projects/$projectId" `
  -ContentType "application/json" `
  -Headers @{ Authorization = "Bearer $token" } `
  -Body '{"status":"active"}'

# Archive a project
Invoke-RestMethod -Method Delete -Uri "http://localhost:8000/api/v1/projects/$projectId" `
  -Headers @{ Authorization = "Bearer $token" }
```

## Test commands

```bash
ruff check app tests
ruff format --check app tests
mypy app
pytest -v
```

Tests never require a live PostgreSQL or Redis server: health-check
tests mock the database/Redis calls, and auth/RBAC tests run against
an isolated in-memory SQLite database created fresh per test.

## Deferred to later tasks

Refresh tokens, password reset, email verification, OAuth/enterprise
SSO, **project membership** (explicitly deferred to Task 003B — a
project currently has a single owner and no other collaborators),
un-archiving a project, document upload, quality rules and analysis,
embeddings, RAG, the chatbot, the response-similarity cache, PDF reports, and
audit-log business features.


## Task 002B hardening

Administrator role and status changes are serialized in PostgreSQL with a transaction-scoped advisory lock. The acting administrator and target user are reloaded after the lock is acquired, then validation, counting and mutation occur in one transaction. This prevents concurrent requests from removing every active administrator.

`LoginRequest.password` accepts at most 128 characters and rejects control characters. The administrator bootstrap CLI reuses registration validation for names, email addresses and password policy.

Run the optional real-PostgreSQL concurrency check only against a disposable test database:

```bash
TEST_POSTGRES_DATABASE_URL=postgresql+psycopg://.../disposable_test_db \
pytest -m postgres_integration -v
```

## Task 004A — Raw document ingestion

### Supported formats

- `.pdf`: `%PDF-` signature required
- `.docx`: valid OOXML ZIP containing `[Content_Types].xml` and `word/document.xml`
- `.xlsx`: valid OOXML ZIP containing `[Content_Types].xml` and `xl/workbook.xml`
- `.txt`: non-empty UTF-8 text without binary null bytes

Macro-enabled Office files are rejected. DOCX/XLSX archives are inspected without extraction and are limited by entry count and declared uncompressed size.

### Configuration

```env
RAW_STORAGE_ROOT=./storage/raw
MAX_UPLOAD_SIZE_BYTES=26214400
MAX_ARCHIVE_ENTRIES=5000
MAX_ARCHIVE_UNCOMPRESSED_BYTES=104857600
```

Docker overrides `RAW_STORAGE_ROOT` to `/app/storage/raw` and mounts the named `raw_storage` volume only into the backend.

### API examples

Upload a new logical document:

```powershell
curl.exe -X POST `
  "http://localhost:8000/api/v1/projects/$projectId/documents" `
  -H "Authorization: Bearer $token" `
  -F "document_type=audit_report" `
  -F "file=@C:\Documents\audit.pdf"
```

Upload the next immutable version:

```powershell
curl.exe -X POST `
  "http://localhost:8000/api/v1/projects/$projectId/documents" `
  -H "Authorization: Bearer $token" `
  -F "document_type=audit_report" `
  -F "replace_document_id=$documentId" `
  -F "file=@C:\Documents\audit-v2.pdf"
```

List and filter:

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents?document_type=audit_report&processing_status=uploaded" `
  -Headers @{ Authorization = "Bearer $token" }
```

Download version 1:

```powershell
curl.exe -L `
  "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/download" `
  -H "Authorization: Bearer $token" `
  -o downloaded-document.pdf
```

Soft delete:

```powershell
Invoke-RestMethod -Method Delete `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId" `
  -Headers @{ Authorization = "Bearer $token" }
```

### Behavior and security

- The original filename is display metadata only and never builds a filesystem path.
- Storage uses `<project>/<document>/vNNNN/source.ext` with server-generated UUIDs.
- SHA-256 duplicates are rejected only within the same project while a document is active.
- PostgreSQL advisory locking serializes uploads within one project.
- `storage_path`, stack traces, credentials, and absolute server paths are never returned.
- Validation failures, duplicates, uploads, new versions, downloads, and soft deletions create safe ingestion events.
- Soft deletion preserves raw files and rows and increments `knowledge_base_version` only once.
- File and database commits use compensation cleanup; crash-level orphan reconciliation is deferred to a maintenance task.

API/database connectors remain deferred. Arbitrary URL ingestion is intentionally absent to avoid SSRF risk. Document extraction is implemented by Task 004B below.

## Task 004B — Curated/silver extraction

### Dependencies

Task 004B adds:

```text
PyMuPDF
python-docx
openpyxl
```

### Processing endpoints

| Method & path | Description |
|---|---|
| `POST /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/process` | Process a selected immutable raw version. |
| `POST /api/v1/projects/{project_id}/documents/{document_id}/reprocess` | Reprocess the current version. |
| `GET /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/content` | Return normalized extracted content and metrics. |
| `GET /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/chunks` | Return paginated source-aware chunks. |

Only the project owner or an administrator can use these endpoints. An
inaccessible project or document returns `404` without revealing ownership.

### Extraction behavior

- PDF text is extracted per page. Scanned/image-only PDFs return
  `NO_EXTRACTABLE_CONTENT`; OCR is not silently attempted.
- DOCX paragraphs and tables are processed in document order. Heading styles
  become section provenance.
- XLSX workbooks are opened read-only with cached formula values. Values are
  normalized deterministically; empty cells are retained only when meaningful
  within a row.
- TXT is normalized to Unicode NFC with Unix newlines, bounded blank lines,
  and control-character removal.
- Chunks never mix page/sheet provenance. Each chunk includes a character count,
  approximate token count, and source metadata.

### Processing lifecycle

```text
uploaded or failed or processed
→ processing
→ processed | failed
```

A `processing_run_id` prevents a stale run from overwriting a newer run.
PostgreSQL advisory/row locks serialize claims and finalization. Curated chunks
are replaced only in the successful final transaction.

Safe errors include:

```text
NO_EXTRACTABLE_CONTENT
PROCESSING_LIMIT_EXCEEDED
DOCUMENT_PROCESSING_IN_PROGRESS
PROCESSING_NOT_COMPLETED
SOURCE_FILE_UNAVAILABLE
PROCESSING_RUN_SUPERSEDED
```

### Configuration

```env
MAX_PDF_PAGES=2000
MAX_DOCX_UNITS=100000
MAX_XLSX_SHEETS=200
MAX_XLSX_ROWS=100000
MAX_EXTRACTED_CHARACTERS=5000000
CHUNK_SIZE_CHARS=1200
CHUNK_OVERLAP_CHARS=150
```

`CHUNK_OVERLAP_CHARS` must remain smaller than `CHUNK_SIZE_CHARS`.

### Migration

The Task 004B migration adds curated fields to `document_versions` and creates
`document_chunks` and `processing_events`:

```powershell
docker compose exec backend alembic upgrade head
```

### PowerShell examples

```powershell
# Process version 1
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/process" `
  -Headers @{ Authorization = "Bearer $token" }

# Read curated content
Invoke-RestMethod `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/content" `
  -Headers @{ Authorization = "Bearer $token" }

# Read chunks
Invoke-RestMethod `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/chunks?page=1&page_size=50" `
  -Headers @{ Authorization = "Bearer $token" }
```

Task 006A adds embeddings and pgvector indexing after this processing stage.
Asynchronous workers, semantic retrieval and RAG generation remain deferred.


## Technical data-quality assessment

Run a synchronous assessment:

```powershell
$headers = @{ Authorization = "Bearer $token" }
$body = @{
  freshness_days = 90
  event_window_days = 30
  max_ingestion_error_rate_pct = 10
  max_processing_failure_rate_pct = 10
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "$api/projects/$projectId/data-quality/runs" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $body
```

The technical quality layer stores run snapshots, rule findings and internal
alerts. High/critical failed findings generate open alerts that may be
acknowledged through the API. External email/Teams notification is deferred.

## Embedding indexing (Task 006A)

Task 006A introduced curated chunk embeddings; release 008 stores production vectors as PostgreSQL `vector(2048)` values. Runs are
incremental by default: an existing vector is skipped when provider, model,
dimensions and the chunk content SHA-256 still match. `force=true` recomputes the
selected scope without creating duplicate rows.

### Endpoints

| Method & path | Description |
|---|---|
| `POST /api/v1/projects/{project_id}/embeddings/runs` | Run project-wide or document-version-scoped indexing. |
| `GET /api/v1/projects/{project_id}/embeddings/status` | Return eligible/indexed/pending coverage for the configured provider/model. |
| `GET /api/v1/projects/{project_id}/embeddings/runs` | Paginated audit history. |
| `GET /api/v1/projects/{project_id}/embeddings/runs/{run_id}` | Read one run. |

Request body:

```json
{
  "force": false,
  "document_id": null,
  "version_number": null
}
```

`version_number` requires `document_id`. Scoped documents must be active and
processed. Archived projects cannot be indexed. Access is filtered through the
same project-ownership rule as documents and quality runs.

### Provider configuration

Release 008 production is validated with NVIDIA NIM:

```env
EMBEDDING_PROVIDER=nvidia_nim
EMBEDDING_MODEL=nvidia/nemotron-3-embed-1b
EMBEDDING_DIMENSIONS=2048
EMBEDDING_API_BASE_URL=https://integrate.api.nvidia.com/v1
EMBEDDING_API_KEY=replace-with-your-nvidia-api-key
EMBEDDING_REQUEST_TIMEOUT_SECONDS=60
EMBEDDING_QUERY_TIMEOUT_SECONDS=12
EMBEDDING_QUERY_CIRCUIT_BREAKER_SECONDS=60
EMBEDDING_BATCH_SIZE=32
EMBEDDING_MAX_CHUNKS_PER_RUN=5000
EMBEDDING_MAX_INPUT_CHARS=20000
```

The NVIDIA adapter sends document chunks with `input_type=passage` and user
queries with `input_type=query`. Provider URL/key values are never returned by
the API or persisted with embedding-run records. `local_hash` remains available
only for deterministic development/tests and is rejected by production hard
gates.

The migration `a4e7c2d9f601` originally created `embedding_runs`,
`chunk_embeddings` and the PostgreSQL HNSW cosine index. Release 008 migration
`c4f1a8e9d203` upgrades production vectors to 2048 dimensions; upgrading from
the former 1024-dimensional schema requires a full reindex.

## Hybrid retrieval (Task 006B)

Task 006B exposes project-scoped search over active documents and current,
successfully processed versions. Dense candidates use the configured embedding
provider/model and pgvector cosine distance. Lexical candidates use PostgreSQL
`websearch_to_tsquery('simple', ...)`, `ts_rank_cd`, and a GIN expression index.
SQLite uses deterministic in-memory fallbacks only for isolated tests.

| Method & path | Description |
|---|---|
| `POST /api/v1/projects/{project_id}/search` | Dense, lexical, or hybrid retrieval with citations and optional reranking. |

Request example:

```json
{
  "query": "Who owns the critical audit action?",
  "mode": "hybrid",
  "top_k": 8,
  "candidate_k": 40,
  "document_ids": [],
  "document_types": ["audit_report", "action_plan"],
  "source_kinds": [],
  "rerank": false
}
```

The service uses weighted Reciprocal Rank Fusion so dense cosine similarity and
full-text relevance are never combined directly on incompatible scales. Exact
duplicate passage text is suppressed before the final `top_k` selection.

Release 008 production uses NVIDIA NIM second-stage reranking. The validated
model is exposed through NVIDIA's model-scoped retrieval route
`/v1/retrieval/{model}/reranking`; the adapter converts returned logits to
normalized sigmoid scores. `local_overlap` and `none` remain development/test
options only. Provider failure returns a safe provider error rather than leaking
credentials or raw vendor payloads.

Configuration:

```env
RETRIEVAL_DEFAULT_TOP_K=8
RETRIEVAL_MAX_TOP_K=50
RETRIEVAL_DEFAULT_CANDIDATE_K=40
RETRIEVAL_MAX_CANDIDATE_K=200
RETRIEVAL_RRF_K=60
RETRIEVAL_VECTOR_WEIGHT=1
RETRIEVAL_LEXICAL_WEIGHT=1
RETRIEVAL_MAX_QUERY_CHARS=2000
RETRIEVAL_MAX_RESULT_CHARS=5000
RERANK_PROVIDER=nvidia_nim
RERANK_MODEL=nvidia/llama-nemotron-rerank-vl-1b-v2
RERANK_API_BASE_URL=https://ai.api.nvidia.com
RERANK_API_KEY=replace-with-your-nvidia-api-key
RERANK_REQUEST_TIMEOUT_SECONDS=60
RERANK_MAX_CANDIDATES=50
RERANK_MAX_PASSAGE_CHARS=20000
```

Migration `b8f4d1c2e907` adds a composite project/provider/model embedding index
and the PostgreSQL GIN full-text index.

