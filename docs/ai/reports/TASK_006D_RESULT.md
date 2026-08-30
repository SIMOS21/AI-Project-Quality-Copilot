# Task 006D Result

## Status

Implemented. Local validation completed with the limitations documented below.

## Objective

Harden the Task 006C grounded RAG chat for real OpenRouter, NVIDIA NIM and
OpenAI-compatible providers, while adding citation repair, provider resilience,
Redis quotas, semantic response caching, operational telemetry, verified SSE
response delivery, and dedicated processing/search interfaces.

## Backend features implemented

### Automatic citation repair

- Strengthened the system prompt so every independent factual sentence, bullet,
  numbered item and table row requires a valid source marker.
- Added a configurable repair loop after the initial generation.
- Repair attempts reuse the retrieved source context and may not add new facts.
- Invalid or missing citations remain rejected after the configured attempts.
- No-evidence retrieval and invalid-citation failures are recorded separately.

Configuration:

```env
CHAT_CITATION_REPAIR_ATTEMPTS=1
```

### Provider resilience

- Added bounded retries for HTTP 429, 500, 502, 503 and 504 responses.
- Added exponential backoff and `Retry-After` handling.
- Added safe timeout/network/provider errors.
- Added optional primary/fallback provider composition.
- Preserved provider/model identity for the provider that actually generated a
  message.
- Fallback responses are not placed in a primary-provider semantic-cache
  namespace.

Configuration:

```env
LLM_MAX_RETRIES=2
LLM_RETRY_BACKOFF_SECONDS=0.5
LLM_FALLBACK_PROVIDER=none
LLM_FALLBACK_MODEL=
LLM_FALLBACK_API_BASE_URL=
LLM_FALLBACK_API_KEY=
```

### Verified SSE delivery

Added:

```text
POST /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages/stream
```

The endpoint sends:

- retrieval status;
- generation/grounding status;
- verified answer deltas;
- the final persisted message pair;
- safe structured errors.

The complete provider answer is grounded and citation-validated before any
answer text is emitted. This design prioritizes trustworthy output over raw
provider-token streaming.

### Redis quotas

Added project/user-scoped fixed-window controls:

- requests per hour;
- total LLM tokens per day;
- safe `429` responses with `Retry-After`;
- configurable fail-open behavior when Redis is unavailable.

Configuration:

```env
CHAT_QUOTA_ENABLED=true
CHAT_QUOTA_REQUESTS_PER_HOUR=60
CHAT_QUOTA_TOKENS_PER_DAY=100000
CHAT_QUOTA_FAIL_OPEN=true
```

### Semantic response cache

Added a bounded Redis semantic cache with:

- project isolation;
- knowledge-base-version invalidation;
- provider/model isolation;
- retrieval-option isolation;
- recent-history fingerprinting;
- TTL expiration;
- configurable similarity threshold;
- fail-open behavior;
- cached citation snapshots.

The implementation uses the existing ordinary Redis service and deterministic
local vectors. It does not require Redis Stack.

Configuration:

```env
CHAT_SEMANTIC_CACHE_ENABLED=true
CHAT_SEMANTIC_CACHE_TTL_SECONDS=3600
CHAT_SEMANTIC_CACHE_SIMILARITY_THRESHOLD=0.92
CHAT_SEMANTIC_CACHE_MAX_ENTRIES=200
CHAT_SEMANTIC_CACHE_FAIL_OPEN=true
```

### LLM telemetry

Added durable `llm_call_events` records for:

- provider and model;
- status;
- latency;
- prompt, completion and total tokens;
- retry count;
- fallback usage;
- semantic cache hits;
- citation repairs;
- generation identifier;
- safe error code;
- actor, project, conversation and message references.

Added:

```text
GET /api/v1/projects/{project_id}/chat/telemetry?days=7
```

The endpoint returns project-scoped aggregates and provider/model breakdowns.
It does not expose provider keys or raw provider payloads.

## Database migration

Added:

```text
backend/migrations/versions/e6b9f1d4a802_add_llm_telemetry.py
```

Revision:

```text
e6b9f1d4a802
```

Down revision:

```text
d3c7a9e5f204
```

New table:

```text
llm_call_events
```

## Frontend routes implemented

### Processing workspace

```text
/projects/[projectId]/processing
```

Includes:

- document-processing KPIs;
- pending, processing, processed and failed states;
- process/reprocess actions;
- chunk counts and extraction timestamps;
- pgvector coverage;
- index and forced-reindex actions;
- embedding-run history and safe errors.

### Technical search workspace

```text
/projects/[projectId]/search
```

Includes:

- hybrid, vector and lexical modes;
- top-K selection;
- optional reranking;
- retrieval timing and candidate KPIs;
- ranked passages;
- vector, lexical, fusion and rerank scores;
- filename/version/page/sheet/section citations;
- request cancellation, loading, no-data and error states.

### Hardened chat workspace

```text
/projects/[projectId]/chat
```

Includes:

- SSE status and verified progressive display;
- stop-display action and unmount cleanup;
- semantic-cache badge;
- citation-repair badge;
- fallback-provider badge;
- seven-day LLM telemetry cards;
- existing grounded response and expandable citation experience.

The project navigation now contains:

```text
Overview
Documents
Processing
Quality
Search
Chat AI
```

## API and domain integration

Added or updated:

```text
frontend/lib/api/chat.ts
frontend/lib/api/embeddings.ts
frontend/types/domain.ts
```

The frontend maps SSE quota/provider rate-limit errors to HTTP-like status 429
and keeps network, stream and completion failures separate.

## Tests added

- automatic multi-item citation repair;
- verified SSE completion;
- project-scoped telemetry aggregation;
- transient provider retry;
- fallback-provider execution;
- knowledge-base-scoped semantic cache;
- fixed-window request quota;
- provider rate-limit `Retry-After` propagation.

## Validation results

### Passed

```text
Python compileall                         PASS
Backend pytest                            179 passed
PostgreSQL-only tests                     3 skipped
FastAPI OpenAPI generation                PASS
OpenAPI operations                        44
Task 006D chat operations                 7
Alembic offline PostgreSQL SQL generation PASS
Migration head SQL                        e6b9f1d4a802
TypeScript/TSX syntax parsing             54 files, 0 diagnostics
Supplemental strict local semantic check  PASS with temporary framework stubs
Internal frontend import resolution       0 missing imports
Secret-pattern scan                       No real provider key found
```

The pytest run used the repository's isolated SQLite fixtures. Because the
execution environment did not contain the installable `pwdlib`, `redis` and
`psycopg` Python packages and had no package-registry access, temporary import
shims were used only for local test collection. Redis behavior itself was
covered by explicit in-memory fake-client tests. These shims are not included
in the project ZIP.

### Not executed in this environment

```text
Docker Compose runtime
Real PostgreSQL migration
Real Redis integration
npm ci
ESLint
Full TypeScript type-check with Next/React packages
Next.js production build
```

These checks must be executed on the user's Docker-enabled development machine.
No claim is made that they passed here.

## Security notes

- No real LLM key is included.
- Provider errors remain safe and do not expose response bodies or secrets.
- Retrieved document text remains untrusted and cannot redefine system
  instructions.
- Only grounded, citation-validated answer text is streamed to the browser.
- Client-side role visibility is not used as an authorization boundary.
- Backend project scoping remains the authorization source of truth.

## Known limitations

- Verified SSE delivery is progressive after validation, not direct raw-token
  streaming from the external provider.
- Browser abort stops the visible stream, but a synchronous provider request may
  finish server-side before the connection close is observed.
- The semantic cache uses bounded client-side cosine comparison over Redis
  records, suitable for the configured small cache. A distributed large-scale
  deployment should move vector search to a dedicated indexed cache.
- Fixed-window quotas are intentionally simple. Multi-region production may
  require a centrally coordinated sliding-window or token-bucket policy.
- Cost values are not calculated because provider/model pricing changes and is
  not reliably returned by every compatible API. Token usage is persisted for
  later cost calculation.

## Local validation commands

```powershell
# From the repository root
docker compose down --remove-orphans
docker compose up -d --build

docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
docker compose ps

powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File ".\scripts\test-all.ps1" `
  -SkipDocker
```

Expected migration head:

```text
e6b9f1d4a802 (head)
```

Expected global result:

```text
ALL REQUESTED CHECKS PASSED
```

## Recommended next task

Task 007 should add controlled domain agents and tool execution only after Task
006D passes real Docker, PostgreSQL, Redis and frontend validation. Agent tools
must use explicit allow-lists, project authorization and auditable approval for
write operations.
