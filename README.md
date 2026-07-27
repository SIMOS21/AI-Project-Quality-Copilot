# AI Project Quality Copilot

A web platform that helps project and quality teams evaluate project
documentation, identify missing quality elements, detect risks, and
produce evidence-based quality reports.

This repository contains the validated foundation, hardened authentication
and RBAC, project management, secure raw/bronze ingestion, curated/silver
processing, deterministic technical-quality assessment, the professional
Next.js frontend, **Task 006A incremental embeddings**, and **Task 006B
project-scoped hybrid retrieval with optional reranking**. See
`docs/ai/00_PROJECT_CONTEXT.md` for the full product scope and
`docs/ai/01_ARCHITECTURE.md` for the target architecture.

## Stack

- **Backend**: FastAPI, Python 3.11+, SQLAlchemy, Pydantic, Alembic, JWT auth (PyJWT), Argon2 password hashing (pwdlib)
- **Frontend**: Next.js, TypeScript (strict), Tailwind CSS
- **Data**: PostgreSQL with pgvector, Redis
- **Orchestration**: Docker Compose

## Authentication and users (Task 002B)

The backend has registration, login (JWT access tokens), a
`GET /api/v1/auth/me` endpoint, and administrator-only user management
(list/get/change role/change status), all backed by a `users` table
and role-based access control. Task 005 provides the connected login,
registration, protected-navigation, and session UX.

## Project management (Task 003A)

Administrators and project managers can create projects; every
authenticated user can list, read, update, and archive projects they
can access (administrators: any project; everyone else: only projects
they own). See **`backend/README.md`** for full endpoint
documentation, environment variables, migration commands, the
admin-bootstrap CLI, and example requests. Project **membership**
(collaborators beyond the single owner) remains deferred; Task 005 provides
the project frontend.

## Prerequisites (local machine)

- Docker Desktop (includes Docker Compose v2)
- PowerShell 5.1+ (built into Windows) or PowerShell 7+
- (Optional, for running services outside Docker) Python 3.11+ and
  Node.js 20+

## Quick start (Windows / PowerShell)

The fastest path uses the helper scripts in `scripts/`:

```powershell
.\scripts\start-dev.ps1
```

This copies the `.env` templates (only if missing), validates the
Compose configuration, builds the images, and starts the stack in the
background.

Equivalently, step by step:

```powershell
Copy-Item .env.example .env
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env.local
docker compose up --build -d
```

Then verify everything is healthy:

```powershell
.\scripts\check-dev.ps1
```

Apply database migrations (creates the `users` and `projects` tables;
only needed once per fresh database volume, and safe to re-run):

```powershell
docker compose exec backend alembic upgrade head
```

Optionally create the first administrator (see `backend/README.md` for
the required environment variables):

```powershell
docker compose exec backend python -m app.cli.create_admin
```

Stop the stack:

```powershell
.\scripts\stop-dev.ps1
```

Stop the stack **and delete all local PostgreSQL/Redis data**:

```powershell
.\scripts\stop-dev.ps1 -RemoveVolumes
```


### PostgreSQL ports

The default Windows host port is `5433` to avoid conflicts with an existing local PostgreSQL installation. Docker services still use `db:5432` internally. Override the host port with `POSTGRES_PORT` in the root `.env`.

The PowerShell setup script is safe to rerun. It preserves existing values, adds missing Task 002 security keys, and generates a random local JWT secret only when `JWT_SECRET_KEY` is absent.

### Local authentication smoke test

```powershell
.\scripts\start-dev.ps1
docker compose exec backend alembic upgrade head

# Set INITIAL_ADMIN_* temporarily in backend/.env, then:
docker compose exec backend python -m app.cli.create_admin

$member = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/auth/register `
  -ContentType "application/json" `
  -Body '{"full_name":"Project Member","email":"member@example.com","password":"StrongPassword123"}'

$login = Invoke-RestMethod -Method Post `
  -Uri http://localhost:8000/api/v1/auth/login `
  -ContentType "application/json" `
  -Body '{"email":"member@example.com","password":"StrongPassword123"}'

Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/me `
  -Headers @{ Authorization = "Bearer $($login.data.access_token)" }
```

Optional PostgreSQL concurrency test, using a dedicated disposable database only:

```powershell
$env:TEST_POSTGRES_DATABASE_URL = "postgresql+psycopg://.../disposable_test_db"
cd backend
pytest -m postgres_integration -v
```

### URLs

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend | http://localhost:8000 |
| Backend API docs (Swagger) | http://localhost:8000/docs |
| Backend health check | http://localhost:8000/api/v1/health |

### Logs

```powershell
docker compose logs -f
docker compose logs -f backend    # single service
```

### Resetting the database volume

`infrastructure/postgres/init/001-enable-pgvector.sql` (which enables
the `pgvector` extension) only runs the **first time** the `db_data`
volume is created — PostgreSQL skips `/docker-entrypoint-initdb.d/`
scripts on an existing data directory. To force re-initialization
(for example, after changing an init script):

```powershell
.\scripts\stop-dev.ps1 -RemoveVolumes
.\scripts\start-dev.ps1
```

### Backend tests (Windows)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
ruff check app tests
ruff format --check app tests
mypy app
pytest -v
cd ..
```

Tests above never need a real database (mocked/SQLite, see
`backend/README.md`). Alembic migration commands do need a reachable
PostgreSQL — either run them inside the backend container
(`docker compose exec backend alembic upgrade head`, as above) or
point `DATABASE_URL` in `backend/.env` at a Postgres instance you can
reach directly; see `backend/README.md` for details.

### Frontend checks (Windows)

```powershell
cd frontend
npm install
npm audit
npm run lint
npm run type-check
npm run build
cd ..
```

### Troubleshooting

- **Port already in use (3000, 8000, 5433, or 6379)** — stop whatever
  else is using the port, or edit the port mapping (left-hand side of
  `"host:container"`) in `docker-compose.yml`.
- **A service stays "unhealthy" in `docker compose ps`** — check its
  logs: `docker compose logs <service>`. `backend` will report
  unhealthy until both PostgreSQL and Redis are reachable; `db` and
  `redis` report unhealthy until their own startup completes.
- **Backend health check returns HTTP 503** — PostgreSQL or Redis is
  not reachable yet, or has failed. Check `docker compose ps` and
  `docker compose logs db redis backend`.
- **Frontend can't reach the backend** — confirm
  `NEXT_PUBLIC_API_BASE_URL` in `.env` matches where the backend is
  actually reachable, and rebuild (`NEXT_PUBLIC_*` values are baked in
  at build time, so changing `.env` alone does not update a running
  container — run `docker compose up --build -d` again).

## Running services individually without Docker (Bash / macOS / Linux)

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # adjust DATABASE_URL / REDIS_URL as needed
uvicorn app.main:app --reload
```

Backend quality checks:

```bash
ruff check app tests
ruff format --check app tests
mypy app
pytest -v
```

Migration commands (`alembic upgrade head`, etc.) need a reachable
PostgreSQL — see `backend/README.md`.

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Frontend quality checks:

```bash
npm audit
npm run lint
npm run type-check
npm run build
```

### One-command startup (Bash)

```bash
./scripts/setup-env.sh
docker compose up --build -d
```

## Repository layout

```text
backend/                    FastAPI application, tests, Dockerfile
backend/migrations/         Alembic migrations
frontend/                   Next.js application, Dockerfile
infrastructure/postgres/    PostgreSQL init scripts (pgvector)
docs/ai/                    Project governance docs and task reports
scripts/                    Windows (PowerShell) and Bash helper scripts
```

## Project governance

Read `docs/ai/00_PROJECT_CONTEXT.md`, `docs/ai/01_ARCHITECTURE.md`,
`docs/ai/04_CODING_RULES.md`, and `docs/ai/05_GIT_WORKFLOW.md` before
making changes. Task result reports are written to `docs/ai/reports/`.

## Document ingestion and raw/bronze storage (Task 004A)

The backend now accepts secure raw uploads for **PDF, DOCX, XLSX, and UTF-8 TXT** files. It validates file structure instead of trusting the browser MIME type, streams uploads with a 25 MiB default limit, calculates SHA-256, rejects same-project duplicates, preserves immutable versions, records safe ingestion events, and stores raw files in a backend-only Docker volume.

Apply the new migration:

```powershell
docker compose exec backend alembic upgrade head
```

The raw Docker volume is named `raw_storage`. Soft deletion keeps files and version history for auditability. Remove all local development data only when intentional:

```powershell
.\scripts\stop-dev.ps1 -RemoveVolumes
```

Main endpoints:

```text
POST   /api/v1/projects/{project_id}/documents
GET    /api/v1/projects/{project_id}/documents
GET    /api/v1/projects/{project_id}/documents/{document_id}
GET    /api/v1/projects/{project_id}/documents/{document_id}/versions
GET    /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/download
DELETE /api/v1/projects/{project_id}/documents/{document_id}
```

Example upload from PowerShell:

```powershell
curl.exe -X POST `
  "http://localhost:8000/api/v1/projects/$projectId/documents" `
  -H "Authorization: Bearer $token" `
  -F "document_type=kickoff_report" `
  -F "file=@C:\Documents\kickoff.pdf"
```

Create a replacement version by adding:

```text
-F "replace_document_id=<DOCUMENT_UUID>"
```

Only administrators and project owners can access documents. API/database
connectors remain deferred. Content extraction and curated/silver chunks are
implemented in Task 004B, technical quality in Task 004C, and incremental
embedding indexing in Task 006A. RAG answer generation remains deferred.

## Curated/silver processing (Task 004B)

Task 004B transforms immutable raw document versions into normalized,
source-located text suitable for quality analysis and later vector indexing.
The raw file remains unchanged.

Supported extractors:

- PDF: PyMuPDF, preserving page numbers;
- DOCX: python-docx, preserving paragraph/table order and heading context;
- XLSX: openpyxl in read-only/data-only mode, preserving sheet names and row ranges;
- TXT: normalized UTF-8 text.

The transformation pipeline is:

```text
raw version
→ extractor selected by validated extension
→ deterministic text/value normalization
→ source-aware chunks
→ curated persistence in PostgreSQL
→ processing metrics and safe event log
```

New tables and fields:

- `document_chunks`: curated/silver content with page, sheet, section, and source-kind metadata;
- `processing_events`: started/succeeded/failed processing audit trail;
- `document_versions`: extracted text, extraction metadata, extractor version, normalized-content SHA-256, chunk count, and processing timestamps.

Main endpoints:

```text
POST /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/process
POST /api/v1/projects/{project_id}/documents/{document_id}/reprocess
GET  /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/content
GET  /api/v1/projects/{project_id}/documents/{document_id}/versions/{version}/chunks
```

PowerShell example after upload:

```powershell
$processed = Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/process" `
  -Headers @{ Authorization = "Bearer $token" }

Invoke-RestMethod `
  -Uri "http://localhost:8000/api/v1/projects/$projectId/documents/$documentId/versions/1/chunks?page=1&page_size=50" `
  -Headers @{ Authorization = "Bearer $token" }
```

Default processing limits are configured through:

```env
MAX_PDF_PAGES=2000
MAX_DOCX_UNITS=100000
MAX_XLSX_SHEETS=200
MAX_XLSX_ROWS=100000
MAX_EXTRACTED_CHARACTERS=5000000
CHUNK_SIZE_CHARS=1200
CHUNK_OVERLAP_CHARS=150
```

Each successful process/reprocess increments `knowledge_base_version`, because
the searchable curated representation changed. Reprocessing replaces chunks
atomically rather than appending duplicates. A failed run records a safe error
and leaves previous raw files untouched.

Processing remains synchronous. Task 006A now embeds successfully processed
chunks incrementally; Redis-backed asynchronous workers and semantic retrieval
remain planned for later tasks.


---

## Technical data quality — Task 004C

Task 004C adds a deterministic technical quality layer for the raw/bronze and
curated/silver pipeline. It is separate from the future business-compliance
engine: an LLM does not calculate this technical score.

### Rules evaluated

- active documents are present;
- current document versions exist;
- required metadata is complete;
- raw files exist and their byte size matches database metadata;
- document versions satisfy the freshness threshold;
- processing completed successfully;
- extracted text, normalized content hash and chunks are consistent;
- raw checksums are unique inside the project;
- normalized content duplicates are identified;
- recent ingestion-error and processing-failure rates remain under thresholds.

Warnings receive half credit and failures receive no credit in the **technical
pipeline score**. This score is not the future official project-compliance
score.

### API endpoints

```text
POST  /api/v1/projects/{project_id}/data-quality/runs
GET   /api/v1/projects/{project_id}/data-quality/runs
GET   /api/v1/projects/{project_id}/data-quality/runs/{run_id}
GET   /api/v1/projects/{project_id}/data-quality/runs/{run_id}/findings
GET   /api/v1/projects/{project_id}/data-quality/dashboard/latest
GET   /api/v1/projects/{project_id}/data-quality/alerts
PATCH /api/v1/projects/{project_id}/data-quality/alerts/{alert_id}/acknowledge
GET   /api/v1/projects/{project_id}/data-quality/runs/{run_id}/report
```

The report endpoint returns an immutable JSON snapshot with project-safe
metrics, findings and alerts. It never returns raw storage paths.

### Configuration

```env
QUALITY_FRESHNESS_DAYS=90
QUALITY_EVENT_WINDOW_DAYS=30
QUALITY_MAX_INGESTION_ERROR_RATE_PCT=10
QUALITY_MAX_PROCESSING_FAILURE_RATE_PCT=10
```

### One-command full validation on Windows

After extracting the final ZIP, open PowerShell in the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\test-all.ps1
```

This starts the Docker stack, applies PostgreSQL migrations, verifies pgvector,
checks backend/frontend health, runs the complete backend suite, and runs
frontend lint, type checking, build and dependency audit.

---

## Professional frontend — Task 005

Task 005 replaces the initial health-only screen with a complete Next.js enterprise workspace connected to the real FastAPI API.

Routes:

```text
/login
/register
/dashboard
/projects
/projects/{project_id}
/projects/{project_id}/documents
/projects/{project_id}/quality
/quality
/settings
```

Implemented capabilities:

- JWT login, registration, protected navigation, session restoration and logout;
- responsive app shell with collapsible sidebar, mobile drawer and API health indicator;
- project listing, search, filters, pagination, creation, editing and archival;
- document drag-and-drop upload, list, filters, detail panel, version history, download, process/reprocess, replacement and archival;
- deterministic technical-quality dashboard, findings, alerts, acknowledgement, run history and JSON report download;
- cross-project quality overview without adding unsupported backend endpoints;
- loading skeletons, empty states, retryable errors, success feedback and accessible confirmations.

The frontend uses real API values only. Missing metrics are shown as unavailable rather than replaced with mock production data.

See:

```text
docs/ai/reports/TASK_005_RESULT.md
```

---

## Embeddings and pgvector indexing — Task 006A

Task 006A creates an auditable, incremental embedding index for curated chunks.
Only active documents and successfully processed versions are eligible. A
project-wide run targets current versions; a scoped run may target one selected
processed document version.

### Persistence

- `embedding_runs`: provider/model snapshot, scope, counters, status and safe error;
- `chunk_embeddings`: one vector per chunk/provider/model with a content SHA-256;
- PostgreSQL `vector(1024)` storage and an HNSW cosine index;
- SQLite JSON fallback used only by isolated tests.

### Provider abstraction

Supported provider identifiers:

```text
local_hash
openai_compatible
openrouter
nvidia_nim
```

`local_hash` is deterministic and dependency-free for development and tests; it
is not presented as a production semantic model. The other identifiers use the
same OpenAI-compatible `/embeddings` adapter and require an explicit base URL,
API key and a model that returns 1024-dimensional vectors.

### Endpoints

```text
POST /api/v1/projects/{project_id}/embeddings/runs
GET  /api/v1/projects/{project_id}/embeddings/status
GET  /api/v1/projects/{project_id}/embeddings/runs
GET  /api/v1/projects/{project_id}/embeddings/runs/{run_id}
```

Project-wide incremental run:

```powershell
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Method Post `
  -Uri "$api/projects/$projectId/embeddings/runs" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body '{"force":false}'
```

Scoped reindex:

```powershell
$body = @{
  force = $true
  document_id = $documentId
  version_number = 1
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri "$api/projects/$projectId/embeddings/runs" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $body
```

Configuration:

```env
EMBEDDING_PROVIDER=local_hash
EMBEDDING_MODEL=local-hash-v1
EMBEDDING_DIMENSIONS=1024
# EMBEDDING_API_BASE_URL=https://provider.example/v1
# EMBEDDING_API_KEY=replace-me
EMBEDDING_REQUEST_TIMEOUT_SECONDS=30
EMBEDDING_BATCH_SIZE=32
EMBEDDING_MAX_CHUNKS_PER_RUN=5000
EMBEDDING_MAX_INPUT_CHARS=20000
```

The fixed 1024-dimensional schema is intentional for the first index. Changing
vector dimensions requires a migration and complete reindex.

---

## Hybrid retrieval and reranking — Task 006B

Task 006B adds a project-scoped retrieval endpoint for the future RAG chatbot.
It combines dense cosine search over pgvector with PostgreSQL full-text search,
merges the two ranked lists with weighted Reciprocal Rank Fusion, removes exact
duplicate passages, and may optionally rerank the candidate set.

Only chunks belonging to active documents, successfully processed current
versions, and the authenticated actor's project are eligible. Optional filters
may restrict document ids, business document types, and source kinds.

### Endpoint

```text
POST /api/v1/projects/{project_id}/search
```

Example request:

```powershell
$body = @{
  query = "Who owns the critical audit action?"
  mode = "hybrid"
  top_k = 8
  candidate_k = 40
  rerank = $false
  document_types = @("audit_report", "action_plan")
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri "$api/projects/$projectId/search" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $body
```

Modes are `hybrid`, `vector`, and `lexical`. Every result includes the chunk
content, separate vector/lexical/fusion/rerank scores, and a citation containing
filename, document version, chunk index, page, sheet, section, and source kind.

### Retrieval and reranking configuration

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

RERANK_PROVIDER=none
RERANK_MODEL=nvidia/llama-3.2-nemoretriever-500m-rerank-v2
# RERANK_API_BASE_URL=https://integrate.api.nvidia.com
# RERANK_API_KEY=replace-me
RERANK_REQUEST_TIMEOUT_SECONDS=30
RERANK_MAX_CANDIDATES=50
RERANK_MAX_PASSAGE_CHARS=20000
```

`RERANK_PROVIDER=none` is the safe default. `local_overlap` is deterministic and
intended only for development/tests. `nvidia_nim` and `openai_compatible` call
an OpenAI-compatible `/v1/ranking` endpoint. Provider credentials are never
returned by the API or persisted with search results.


Task 006B implementation and validation details:

```text
docs/ai/reports/TASK_006B_RESULT.md
docs/ai/reports/TASK_006B_FILE_MANIFEST.sha256
```

---

## Grounded RAG chat with citations — Task 006C

Task 006C adds project-scoped conversations on top of the Task 006B hybrid
retrieval engine. The assistant retrieves only active, current, successfully
processed chunks visible in the selected project. Retrieved text is treated as
untrusted data and is escaped before being placed inside source delimiters.

A generated answer is accepted only when it contains valid source markers such
as `[S1]` and every substantive answer line is cited. Invalid, partially
uncited, or out-of-range citations cause the answer to be discarded and
replaced by a deterministic insufficient-evidence response. The LLM never
changes deterministic quality scores.

### Chat endpoints

```text
POST   /api/v1/projects/{project_id}/chat/conversations
GET    /api/v1/projects/{project_id}/chat/conversations
GET    /api/v1/projects/{project_id}/chat/conversations/{conversation_id}
POST   /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages
DELETE /api/v1/projects/{project_id}/chat/conversations/{conversation_id}
```

Each assistant message persists citation snapshots containing the source rank,
file, document version, chunk, page, sheet, section, quote, and retrieval score.
Conversations are archived rather than physically deleted.

### LLM provider configuration

The safe development default is deterministic and requires no API key:

```env
LLM_PROVIDER=local_grounded
LLM_MODEL=local-grounded-v1
```

OpenRouter example:

```env
LLM_PROVIDER=openrouter
LLM_MODEL=replace-with-an-available-model-id
LLM_API_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=replace-me
OPENROUTER_SITE_URL=http://localhost:3000
OPENROUTER_APP_TITLE=AI Project Quality Copilot
```

NVIDIA NIM example:

```env
LLM_PROVIDER=nvidia_nim
LLM_MODEL=replace-with-an-available-model-id
LLM_API_BASE_URL=https://integrate.api.nvidia.com/v1
LLM_API_KEY=replace-me
```

A generic OpenAI-compatible endpoint may be used with
`LLM_PROVIDER=openai_compatible`. The base setting may contain either the API
version root or the full `/chat/completions` endpoint.

Additional limits:

```env
LLM_REQUEST_TIMEOUT_SECONDS=60
LLM_TEMPERATURE=0.1
LLM_MAX_OUTPUT_TOKENS=900
CHAT_MAX_QUESTION_CHARS=4000
CHAT_MAX_CONTEXT_CHARS=24000
CHAT_MAX_HISTORY_MESSAGES=12
CHAT_MAX_MESSAGES_PER_CONVERSATION=200
CHAT_DEFAULT_TOP_K=8
CHAT_MAX_TOP_K=20
```

### Frontend

The authenticated project workspace now includes:

```text
/projects/{projectId}/chat
```

The page provides conversation history, suggested questions, hybrid/vector/
lexical retrieval selection, optional reranking, loading and refusal states,
archival, copy action, and expandable citations with document locations.

Implementation and validation details:

```text
docs/ai/reports/TASK_006C_RESULT.md
docs/ai/reports/TASK_006C_FILE_MANIFEST.sha256
```
