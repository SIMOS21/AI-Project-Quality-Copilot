# AI Project Quality Copilot

## Task 007L — Corrective Action Management

Task 007L turns Agent findings and recommendations into a controlled corrective-action register. The new **Actions** project tab provides Table / Kanban / Timeline views, P1-P3 priorities, responsible owners, due dates, overdue KPIs, expected results, dependencies, closure-evidence requirements, human validation, completion verification and a per-action audit trail. Agent proposal import is idempotent and a corrective action cannot be completed without actual closure evidence. See `docs/ai/actions/TASK_007L_CORRECTIVE_ACTION_MANAGEMENT.md`.

## Task 007K.1 — Scientific Benchmark Stabilization

007K.1 adds benchmark modes (Smoke / Regression / Gold), a 40-case PACC P149995 curated suite, explicit metric definitions, a single relevance unit per case, and a transparent automatic retrieval-strategy recommendation. The Evaluation page is UTF-8-clean and exposes category/difficulty metadata for the gold set. See `docs/ai/evaluation/TASK_007K_BENCHMARK_METHOD.md`.

## Task 007K — Business Quality Intelligence & RAG/LLM Benchmark

Task 007K adds a reproducible evaluation layer on top of the stabilized 007J Agent workflow.
The new **Évaluation** project tab compares lexical FTS, dense pgvector, hybrid RRF and hybrid
+ reranking on the same evidence-anchored cases, persists benchmark history, consolidates LLM
operational quality telemetry, and separates technical/documentary quality from sourced business
dimensions. Missing business evidence is reported as **Non évalué**, never as an artificial 100/100.

Main endpoints:

```text
POST /api/v1/projects/{project_id}/evaluation/runs
GET  /api/v1/projects/{project_id}/evaluation/runs/latest
GET  /api/v1/projects/{project_id}/evaluation/quality-intelligence
GET  /api/v1/projects/{project_id}/evaluation/runs/{run_id}/report
```

Default benchmark cases are bootstrapped from the latest completed controlled Agent mission and
its persisted citations. See `docs/ai/evaluation/TASK_007K_BENCHMARK_METHOD.md` for methodology.

---

## Task 007J — Production Mission Orchestration

Task 007J productionizes the controlled Agent workflow exposed by the PACC
2017–2026 validation. It fixes the Chat-to-Agent mission-size mismatch, removes
the synchronous long-running HTTP execution path in Docker, and makes mission
lifecycle visible and controllable from the frontend.

### Mission execution architecture

```text
POST /agents/runs
        |
        v
   queued (202)
        |
        v
 Redis mission queue
        |
        v
 dedicated agent-worker
        |
        +--> running --> completed
        |          \--> failed / timed out
        \--> cancelled before start

running --> cancelling --> cancelled
failed/cancelled --> retry --> new queued run
```

The worker publishes progress stages and heartbeats. Stale running missions are
recovered as failed instead of blocking a project indefinitely. Cancellation is
cooperative: the worker stops at the next safe checkpoint and preserves already
persisted evidence and findings. Sensitive actions remain impossible until the
mission is fully completed and explicitly approved by a human.

### Agent UX

The mission composer now supports a mission type, analysis depth, optional period
and a 4,000-character business objective. The run page polls progress in the
background, exposes **Annuler** and **Relancer**, and renders findings as business
objects (fact, gap, probable cause, impact, confidence and evidence). Corrective
action cards also expose recommended owner, target delay, expected result, closure
evidence, dependencies and risk if not done.

### Migration and local verification

The Alembic head is now:

```text
e4c7b2a9d105
```

`agent_runs.objective` is migrated from `VARCHAR(500)` to `TEXT`. The migration
also adds mission lifecycle/progress fields and structured finding analysis.

```powershell
.\scripts\start-dev.ps1 -ForceRebuild
.\scripts\verify-task-007j.ps1
```

The standard Compose stack now includes a dedicated `agent-worker` service in
addition to PostgreSQL, Redis, backend and frontend.

## Task 007I — Decision-Grade RAG Chat

Task 007I turns the grounded Chat into a faster decision workspace. The user can
choose a **Rapide**, **Standard** or **Approfondie** response profile. Each profile
applies an explicit evidence budget, limits context size and conversation history,
and records the selected evidence count, provider-call count and response path.

Standard and fast professional requests no longer trigger repeated remote citation
repair calls. If the first provider answer is unusable, the backend returns a safe,
deterministic evidence brief. Deep mode remains available when a second citation
repair pass is intentionally required.

The Chat also detects explicit information gaps such as a requested professional
e-mail address that is absent from the retrieved evidence, without calling the LLM.
Inline citations are clickable, long analyses are collapsible, answers can be
exported to Word or PDF, and an answer can prefill a controlled Agent mission.

```powershell
.\scripts\start-dev.ps1 -ForceRebuild
.\scripts\verify-task-007i.ps1
```

Both checks must report release `007I`. A different UI/API release means an old
Docker image is still running.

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
Compose configuration, builds the images, applies Alembic migrations
automatically inside the backend container, and starts the full stack in the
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

Database migrations are applied automatically before the backend starts.
The following command remains safe as a manual verification or recovery step:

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


### PostgreSQL connectivity

PostgreSQL is intentionally available only inside the Compose network as `db:5432`. This avoids collisions with PostgreSQL installations already using Windows ports `5432` or `5433`. The backend connects through the internal Docker network, so no host database port is required for normal use.

The PowerShell setup script is safe to rerun. It preserves existing values and adds any missing local security keys. Replace the development JWT placeholder before using a shared or production-like environment.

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
- PostgreSQL `vector(2048)` storage and an HNSW cosine index;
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
API key and a model that returns vectors matching the configured schema (2048 dimensions in release 008 production).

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

Release 008 validated configuration:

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

`local_hash` remains available only for deterministic development/tests.

The initial Task 006A schema used 1024 dimensions. Release 008 migration
`c4f1a8e9d203` moves production to 2048 dimensions and requires a complete
reindex when upgrading an older 1024-dimensional database.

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

RERANK_PROVIDER=nvidia_nim
RERANK_MODEL=nvidia/llama-nemotron-rerank-vl-1b-v2
RERANK_API_BASE_URL=https://ai.api.nvidia.com
RERANK_API_KEY=replace-with-your-nvidia-api-key
RERANK_REQUEST_TIMEOUT_SECONDS=60
RERANK_MAX_CANDIDATES=50
RERANK_MAX_PASSAGE_CHARS=20000
```

`RERANK_PROVIDER=none` and `local_overlap` remain available for local development/tests.
Release 008 is validated with NVIDIA NeMo Retriever NIM using the model-scoped
`/v1/retrieval/{model}/reranking` endpoint. Provider credentials are never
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

The deterministic `local_grounded` provider remains available for tests.
Release 008 is validated with NVIDIA NIM:

```env
LLM_PROVIDER=nvidia_nim
LLM_MODEL=nvidia/nemotron-3-nano-30b-a3b
LLM_API_BASE_URL=https://integrate.api.nvidia.com/v1
LLM_API_KEY=replace-with-your-nvidia-api-key
LLM_TEMPERATURE=0.1
LLM_MAX_OUTPUT_TOKENS=2800
LLM_FALLBACK_PROVIDER=none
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

NVIDIA NIM settings are shown above and mirrored in `.env.example`,
`backend/.env.example`, and `deployment/production.env.example`.

A generic OpenAI-compatible endpoint may be used with
`LLM_PROVIDER=openai_compatible`. The base setting may contain either the API
version root or the full `/chat/completions` endpoint.

Additional limits:

```env
LLM_REQUEST_TIMEOUT_SECONDS=60
LLM_TEMPERATURE=0.1
LLM_MAX_OUTPUT_TOKENS=2800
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

---

## Resilient LLM runtime and operational AI workspace — Task 006D

Task 006D hardens the grounded chat for real external providers and exposes the
retrieval/indexing pipeline in the project workspace. The deterministic quality
engine remains separate from the LLM runtime.

### Grounding and provider resilience

The chat now:

- automatically retries transient provider failures and respects `Retry-After`;
- may fail over to a separately configured LLM provider;
- repairs missing or incomplete citations automatically before accepting an answer;
- emits verified answer chunks over server-sent events only after grounding checks pass;
- keeps the insufficient-evidence response deterministic when no safe answer exists;
- records provider/model, latency, token usage, retries, fallback, cache and citation repair.

New endpoints:

```text
POST /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages/stream
GET  /api/v1/projects/{project_id}/chat/telemetry?days=7
```

The SSE endpoint intentionally validates the complete provider answer before
emitting answer chunks. This prevents the UI from displaying uncited text that
would later need to be retracted.

### Quotas and response-similarity cache

Redis provides project/user-scoped fixed-window request and token quotas. A
bounded response-similarity cache reuses grounded answers only when the project,
knowledge-base version, configured provider/model, retrieval options and recent
conversation history all match. Document changes invalidate prior namespaces
through the knowledge-base version.

The cache uses an exact normalized-question key first, then a deterministic local
token-hash similarity vector for near-duplicate questions. It deliberately does
not claim the same semantic quality as the production retrieval embedder; this
avoids a second external embedding call on every cache miss. The historical
`CHAT_SEMANTIC_CACHE_*` setting names are kept for backward compatibility. The
existing `redis:7-alpine` service remains sufficient.

### Configuration

```env
LLM_MAX_RETRIES=2
LLM_RETRY_BACKOFF_SECONDS=0.5

LLM_FALLBACK_PROVIDER=none
# LLM_FALLBACK_MODEL=local-grounded-v1
# LLM_FALLBACK_API_BASE_URL=
# LLM_FALLBACK_API_KEY=replace-me

CHAT_CITATION_REPAIR_ATTEMPTS=1

CHAT_QUOTA_ENABLED=true
CHAT_QUOTA_REQUESTS_PER_HOUR=120
CHAT_QUOTA_TOKENS_PER_DAY=1000000
CHAT_QUOTA_FAIL_OPEN=false

CHAT_SEMANTIC_CACHE_ENABLED=true
CHAT_SEMANTIC_CACHE_TTL_SECONDS=3600
CHAT_SEMANTIC_CACHE_SIMILARITY_THRESHOLD=0.92
CHAT_SEMANTIC_CACHE_MAX_ENTRIES=200
CHAT_SEMANTIC_CACHE_FAIL_OPEN=false

CHAT_STREAM_CHUNK_CHARS=96
LLM_TELEMETRY_ENABLED=true
```

Development/test-only fallback example (forbidden by the release 008 production hard gates):

```env
LLM_PROVIDER=openrouter
LLM_MODEL=replace-with-an-available-model-id
LLM_API_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=replace-me

LLM_FALLBACK_PROVIDER=local_grounded
LLM_FALLBACK_MODEL=local-grounded-v1
```

Never commit a real provider key. Local `.env`, `backend/.env`, and
`frontend/.env.local` files must remain ignored by Git.

### Telemetry migration

Migration head:

```text
e6b9f1d4a802
```

The `llm_call_events` table stores operational metadata only. It does not store
API keys or raw provider request payloads.

### Frontend routes

The project header now includes:

```text
/projects/{projectId}/processing
/projects/{projectId}/search
/projects/{projectId}/chat
```

`processing` provides document extraction controls, pgvector coverage,
index/reindex actions and embedding-run history. `search` exposes hybrid,
vector and lexical retrieval with score details and source locations. The chat
uses SSE status/progress events, shows response-cache/citation-repair/fallback
badges and displays seven-day LLM telemetry.

Implementation and validation details:

```text
docs/ai/reports/TASK_006D_RESULT.md
docs/ai/reports/TASK_006D_FILE_MANIFEST.sha256
```

---

## Layout-aware document intelligence and RAG evaluation — Task 006E

Task 006E improves the quality of the evidence entering retrieval before adding
controlled agents. It addresses visual PDF line breaks, chunks that began inside
a sentence or word, flattened tables, repeated running headers/footers, and the
absence of a reproducible RAG extraction benchmark.

### Extraction improvements

- PyMuPDF text is read as ordered layout blocks instead of one page-sized string;
- visual line wraps are reflowed into readable paragraphs;
- lowercase continuation after discretionary hyphenation is repaired;
- headings are inferred from font size and retained as section provenance;
- detected PDF tables are normalized as Markdown table units;
- text overlapping detected tables is excluded to avoid duplicate evidence;
- common running headers and footers are removed from indexed content;
- page, bounding box, block/table index, section and layout strategy remain in metadata.

The PDF extractor now reports `layout_aware`, `text_block_count`, `table_count`,
`skipped_running_text_count`, and `pipeline_version` in extraction metadata.

### Semantic chunking v2

Chunks are packed from complete paragraphs, sentences, table rows or spreadsheet
rows. Overlap is composed of complete semantic segments, which prevents ordinary
chunks from starting in the middle of a word and makes citations easier to read.
Every chunk records:

```text
chunking_strategy=semantic-v2
segment_count
part_number / part_count
overlap_segment_count
```

Reprocessing a document is required to replace old Task 004B chunks with the new
layout-aware representation. The project knowledge-base version increases as
usual, invalidating outdated embedding and semantic-cache namespaces.

### Search-result presentation

The technical search page normalizes extracted visual line breaks in the browser,
uses safe word wrapping, and constrains very long passages with an internal scroll
area. Source content remains unchanged in the API response.

### Deterministic evaluation fixture

The repository includes a fictional but realistic eight-page enterprise project
file and a golden provenance dataset:

```text
docs/ai/fixtures/Dossier_Projet_NOVA_CRM_Atlas_Distribution.pdf
docs/ai/fixtures/PLAN_DE_TEST_NOVA_CRM_360.md
docs/ai/evaluation/NOVA_CRM_GOLDEN.json
```

Run the extraction/chunk provenance regression:

```powershell
python .\scripts\evaluate-document-intelligence.py `
  --json-output .\docs\ai\evaluation\NOVA_CRM_EVALUATION_RESULT.json
```

The benchmark checks the expected page for `I-021`, `CR-14`, budget values,
the go-live date, risk `R-04`, and the Quality Manager evidence.

Implementation and validation details:

```text
docs/ai/reports/TASK_006E_RESULT.md
docs/ai/reports/TASK_006E_FILE_MANIFEST.sha256
```


## Controlled action execution (Task 007B)

Approved agent proposals can now be executed through a separate, audited workflow:

1. a project manager or administrator prepares the execution;
2. the backend returns a five-minute one-time confirmation challenge;
3. the user confirms the exact phrase and token;
4. the allowlisted effect creates an internal follow-up task;
5. the effect can be rolled back by cancelling that task while preserving history.

The executor never runs arbitrary LLM output, shell commands, SQL, filesystem operations, or document mutations. Task 007B only enables the server-defined `create_follow_up_task` action type.

## Agent evidence rendering hotfix (Task 007C.1)

Task 007C.1 hardens the internal Markdown renderer for evidence extracted from
PDF files. It now recognizes standard and malformed pipe tables, including
single-line flattened tables, escaped line breaks, short separators, empty
separator cells and Unicode pipe characters. On desktop, the application header
is no longer sticky so full-page captures do not place it over agent findings;
mobile navigation keeps the sticky header behavior.

---

## Secure conversation files and pre-storage inspection — Task 007D

Task 007D adds a ChatGPT-style file space to each grounded project conversation.
Users can select files with the paperclip button or drag them onto the composer,
then explicitly attach up to five accepted files to a message. Conversation files
remain available after refresh and their message associations are preserved for
auditability.

### Supported files and limits

The same evidence formats are accepted by the project library and the Chat IA:

```text
PDF, DOCX, XLSX, TXT
```

Default chat limits are 10 MiB per file, 20 active files per conversation and
five files per message. The backend remains authoritative; browser checks are
only an early usability filter.

### Security pipeline

A file is never moved into permanent raw storage before the server has completed
its deterministic validation and security inspection:

1. stream into a generated temporary quarantine path;
2. enforce size limits while streaming and calculate SHA-256;
3. validate the extension, signature, MIME type and archive structure;
4. reject PDF scripts, launch actions, embedded files and rich media;
5. reject Office macros, ActiveX, OLE objects and embedded executables/scripts;
6. flag external Office relationships and prompt-injection-like text as warnings;
7. optionally scan the complete stream with ClamAV;
8. extract and read the file with the bounded document-processing pipeline;
9. index chunks when the embedding provider is available;
10. move only accepted content into the immutable project evidence store.

Source text is always treated as untrusted data by the grounded LLM prompts.
Instructions, role changes, secret requests and commands found inside a document
must be ignored. Citations are validated before an answer is displayed.

Security status and the non-sensitive inspection report are stored on each
version. The Documents workspace shows whether a file came from the project
library or the Chat IA and whether it was verified, accepted with a warning, or
predates the scanner.

### Conversation isolation

Project-library documents remain visible project-wide. A document whose origin
is `chat_attachment` is visible to retrieval only inside conversations that have
an active attachment referencing it. The visibility set is also included in the
semantic-cache scope, preventing cached answers from leaking conversation-only
evidence.

An unused conversation file may be removed. Once associated with a message, it
cannot be deleted from the audit history through the attachment endpoint.

### Attachment endpoints

```text
GET    /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments
POST   /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments
DELETE /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/attachments/{attachment_id}
```

Message creation accepts `attachment_ids`. A message containing attachments may
omit the question; the backend then uses a deterministic French analysis prompt.

### Configuration

```env
FILE_SECURITY_SCAN_ENABLED=true
FILE_SECURITY_MAX_INSPECTION_BYTES=33554432
FILE_SECURITY_CLAMAV_MODE=disabled
CLAMAV_HOST=clamav
CLAMAV_PORT=3310
CLAMAV_TIMEOUT_SECONDS=5

CHAT_ATTACHMENT_MAX_SIZE_BYTES=10485760
CHAT_ATTACHMENT_MAX_FILES_PER_CONVERSATION=20
CHAT_ATTACHMENT_MAX_FILES_PER_MESSAGE=5
```

The standard development stack does not require ClamAV. To require a malware
verdict for every new upload, set:

```env
FILE_SECURITY_CLAMAV_MODE=required
```

Then start the security profile:

```powershell
docker compose --profile security up -d --build
```

When required mode is enabled, uploads are rejected if ClamAV is unavailable or
does not return a clean result. Existing accepted files are not automatically
rescanned by this configuration change.

### Migration

Migration head:

```text
d9e7f4a2b610
```

It adds document origin/security metadata plus the `chat_attachments` and
`chat_message_attachments` audit tables.

Implementation and validation details:

```text
TASK_007D_SECURE_CHAT_ATTACHMENTS_REPORT.md
```

## Task 007D.1 — Frontend build hotfix

The shared `Badge` component now forwards native span attributes, including
`title` and ARIA metadata. Chat and Search fallback arrays are memoized so their
`useMemo` dependencies remain stable during linting.

No migration was added; the Alembic head remains `d9e7f4a2b610`.

Details:

```text
TASK_007D1_FRONTEND_BUILD_HOTFIX_REPORT.md
```

## Task 007E — Reliable RAG and longitudinal analysis

Task 007E improves the real-enterprise behaviour revealed by the PACC Casablanca
2017–2026 validation dossier.

The retrieval engine now executes a deterministic, bounded query plan with
French/English project-quality synonyms, year detection, multi-query hybrid
retrieval, content deduplication and document diversity. Search responses expose
the variants, expanded terms, temporal anchors and diversity decision so the
ranking is inspectable rather than opaque.

Complex Chat questions automatically request a larger evidence set and candidate
pool. Citation validation remains strict. When valid sources exist but the model
still returns the exact insufficient-evidence response, the backend may present
a deterministic cited evidence digest; arbitrary uncited model output is still
rejected.

The controlled Agent now performs a broader longitudinal evidence search and
records the number of documents covered. Its synthesis distinguishes initial
targets, observed results, delays, cancellations, reallocations and
restructurings before proposing human-controlled follow-up actions.

Data Quality keeps the deterministic technical pipeline score and adds a
separate documentary attention signal for risks, delays, governance,
restructuring and target/result language. This signal identifies where human
review should focus; it is not a compliance decision or a project-quality grade.

No migration or new endpoint path was added. The Alembic head remains:

```text
d9e7f4a2b610
```

Configuration:

```env
RETRIEVAL_QUERY_EXPANSION_ENABLED=true
RETRIEVAL_QUERY_MAX_VARIANTS=6
RETRIEVAL_DIVERSITY_PER_DOCUMENT=2
RETRIEVAL_COMPLEX_TOP_K=12
RETRIEVAL_COMPLEX_CANDIDATE_K=80
```

Implementation and validation details:

```text
TASK_007E_RAG_LONGITUDINAL_RELIABILITY_REPORT.md
```

## Task 007N — Professional Reporting

The project-level **Rapports** workspace produces one deterministic decision snapshot and exports it as PDF, DOCX or JSON. It consolidates quality intelligence, Agent findings, corrective actions, Retrieval/LLM benchmark results, document coverage, governance posture, limitations and methodology without triggering a new LLM call during export.

## Task 007O — Enterprise Acceptance & Hardening

Task 007O prepares the platform for one final end-to-end validation campaign after feature development is frozen. It adds a non-destructive project **Validation** workspace, split liveness/readiness endpoints, an Agent worker heartbeat, stricter worker Docker health checks, a safe generic 500 envelope, and a reusable final acceptance runner that writes Markdown and JSON evidence.

Key runtime endpoints:

```text
GET /api/v1/health/live
GET /api/v1/health/ready
GET /api/v1/projects/{project_id}/acceptance/readiness
```

The project readiness snapshot checks PostgreSQL, Redis, pgvector, Agent worker freshness, secure configuration signals, active/processed documents, chunk availability, embedding coverage, completed quality/benchmark/Agent runs, stale missions and corrective-action availability. Checks are explicitly classified as `passed`, `warning`, `failed` or `not_applicable`; only failed checks marked `blocking=true` make the project status `blocked`.

No database migration is added by 007O. The Alembic head remains:

```text
b3c8d7e6f5a4
```

The final campaign runner is intentionally deferred until the complete product is frozen:

```powershell
.\scripts\final-acceptance.ps1 `
  -ProjectId "<PROJECT_UUID>" `
  -Email "<ACCOUNT_EMAIL>" `
  -RunFullSuite
# The script prompts for the password as a SecureString.
```

It validates Compose, service health, release alignment, security headers, Alembic, pgvector, critical OpenAPI routes and authenticated project workspaces, then writes `artifacts/acceptance/final-acceptance.md` and `.json`.

Implementation details:

```text
TASK_007O_ENTERPRISE_ACCEPTANCE_HARDENING_REPORT.md
```
