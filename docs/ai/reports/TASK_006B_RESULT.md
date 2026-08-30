# Task 006B Result — Hybrid Retrieval Engine

## Status

**Implemented and validated in the available execution environment.**

Task 006B adds the retrieval foundation required by the future cited RAG chatbot. The implementation supports dense vector search, PostgreSQL full-text search, weighted Reciprocal Rank Fusion, source-aware citations, strict project isolation, optional second-stage reranking, typed API contracts, and a frontend API client.

The production PostgreSQL migration was generated successfully in Alembic offline mode. A real Docker/PostgreSQL runtime was not available in this execution environment, so the migration and PostgreSQL-specific integration test must also be run on the user's local Docker stack before merge.

## Objective delivered

The project can now search the current, active, processed knowledge base of one authorized project through:

```text
POST /api/v1/projects/{project_id}/search
```

Supported retrieval modes:

```text
hybrid
vector
lexical
```

The endpoint returns ranked passages with separate retrieval scores and exact provenance:

- document id and original filename;
- document type;
- document-version id and version number;
- chunk id and chunk index;
- source kind;
- PDF page number when available;
- Excel sheet name when available;
- section title when available.

## Architecture implemented

```text
Authenticated project search request
        ↓
Verified project access
        ↓
Request limits and optional filters
        ↓
┌───────────────────────┬──────────────────────────┐
│ Dense retrieval       │ Lexical retrieval        │
│ query embedding       │ websearch_to_tsquery     │
│ pgvector cosine       │ ts_rank_cd + GIN FTS     │
└───────────────────────┴──────────────────────────┘
        ↓
Weighted Reciprocal Rank Fusion
        ↓
Current/active/processed revalidation
        ↓
Exact passage deduplication
        ↓
Optional provider-neutral reranking
        ↓
Top-k passages with citations and score metadata
```

## Retrieval behavior

### Dense search

- Uses the configured Task 006A embedding provider and model.
- Generates one query embedding.
- Searches only matching provider/model/dimension rows.
- Uses PostgreSQL cosine distance through `pgvector` in production.
- Uses a deterministic Python cosine fallback only for isolated SQLite tests.

### Lexical search

- Uses PostgreSQL `websearch_to_tsquery('simple', query)`.
- Uses `to_tsvector('simple', content)`.
- Uses `ts_rank_cd(..., 32)` for ranking.
- Uses a GIN expression index added by the Task 006B migration.
- Uses a deterministic token-overlap fallback only for isolated SQLite tests.

The `simple` text-search configuration was selected deliberately so the first retrieval layer remains language-neutral for mixed French, English, and enterprise identifiers. Language-specific dictionaries may be introduced later through explicit per-project configuration rather than hidden assumptions.

### Hybrid fusion

Dense and lexical scores are not added directly because their scales are not equivalent. The implementation merges the ranked lists through configurable weighted Reciprocal Rank Fusion.

Configuration:

```env
RETRIEVAL_RRF_K=60
RETRIEVAL_VECTOR_WEIGHT=1
RETRIEVAL_LEXICAL_WEIGHT=1
```

### Deduplication

Exact duplicate passages are normalized for whitespace and case, hashed, and suppressed before final selection. This prevents duplicate document versions or repeated content from wasting the future RAG context budget.

## Project isolation and eligibility

Every request first passes through the existing project-access service. Unauthorized projects are masked as not found.

Every production candidate must satisfy all of these conditions:

- candidate `project_id` equals the verified project;
- document `project_id` equals the verified project;
- embedding `project_id` equals the verified project for vector mode;
- document is active;
- document version belongs to that document;
- version is successfully processed;
- version number equals the document's current version;
- optional document, document-type, and source-kind filters match.

The hydration step repeats the active/current/processed/project checks. This closes the race window where a document could be archived or reprocessed between candidate selection and response construction.

## Request contract

Example:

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

Validation includes:

- stripped query with at least two visible characters;
- request schema rejects unknown fields;
- `candidate_k >= top_k`;
- configurable maximum query length;
- configurable maximum top-k and candidate-k;
- bounded filter-list sizes;
- no unbounded result content.

## Response contract

Each result includes:

```json
{
  "rank": 1,
  "content": "...",
  "citation": {
    "chunk_id": "...",
    "document_id": "...",
    "document_version_id": "...",
    "filename": "audit.pdf",
    "document_type": "audit_report",
    "version_number": 2,
    "chunk_index": 4,
    "source_kind": "page",
    "page_number": 7,
    "sheet_name": null,
    "section_title": "Corrective actions"
  },
  "score": {
    "vector_similarity": 0.91,
    "lexical_score": 0.42,
    "fusion_score": 0.98,
    "rerank_score": null
  }
}
```

Response metadata reports:

- requested mode and limits;
- vector candidate count;
- lexical candidate count;
- fused candidate count;
- rerank requested/applied status;
- reranking provider/model when applied;
- embedding provider/model when dense retrieval was used;
- elapsed retrieval time.

## Optional reranking

A provider-neutral reranking contract was added.

Supported identifiers:

```text
none
local_overlap
nvidia_nim
openai_compatible
```

Behavior:

- `none` is the safe production default;
- `local_overlap` is deterministic and intended only for development/tests;
- `nvidia_nim` and `openai_compatible` call `/v1/ranking`;
- only the configured maximum candidate count is sent;
- each passage is truncated to the configured safe maximum;
- provider logits are converted to stable `[0, 1]` sigmoid scores;
- provider results are restored to original passage indexes before sorting;
- malformed or duplicate indexes are rejected;
- missing configuration returns a safe 503;
- provider failure returns a safe 502;
- provider credentials and remote error bodies are never returned.

No query, provider key, or provider response is persisted by Task 006B.

## Database migration

New migration:

```text
b8f4d1c2e907_add_hybrid_retrieval_indexes.py
```

Parent:

```text
a4e7c2d9f601
```

It creates:

```sql
CREATE INDEX ix_chunk_embeddings_project_provider_model
ON chunk_embeddings (project_id, provider, model);
```

For PostgreSQL it also creates:

```sql
CREATE INDEX ix_document_chunks_content_fts
ON document_chunks USING GIN
(to_tsvector('simple', COALESCE(content, '')));
```

Expected Alembic head after local migration:

```text
b8f4d1c2e907 (head)
```

## Configuration added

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

The Task 006A Windows environment parsing correction is preserved:

```python
embedding_dimensions: int = Field(default=1024, ge=1024, le=1024)
```

This accepts Docker's string environment value `"1024"` while still refusing any database-incompatible dimension.

## Backend files added

```text
backend/app/api/v1/retrieval.py
backend/app/repositories/retrieval_repository.py
backend/app/reranking/__init__.py
backend/app/reranking/base.py
backend/app/reranking/factory.py
backend/app/reranking/local_overlap.py
backend/app/reranking/nvidia_nim.py
backend/app/schemas/retrieval.py
backend/app/services/retrieval_service.py
backend/migrations/versions/b8f4d1c2e907_add_hybrid_retrieval_indexes.py
backend/tests/test_reranking_providers.py
backend/tests/test_retrieval.py
backend/tests/test_retrieval_postgres.py
```

## Existing files updated

```text
.env.example
.gitattributes
.gitignore
README.md
backend/.env.example
backend/README.md
backend/app/api/v1/__init__.py
backend/app/core/config.py
backend/app/models/embedding.py
docker-compose.yml
docs/ai/01_ARCHITECTURE.md
frontend/types/domain.ts
```

## Frontend preparation

A typed client was added for future chatbot/search UI integration:

```text
frontend/lib/api/retrieval.ts
```

It exposes:

```ts
searchProject(projectId, input, signal)
```

Typed retrieval request, citation, result, score, and metadata interfaces were added to:

```text
frontend/types/domain.ts
```

No user-facing retrieval page was added in Task 006B. The interface belongs to Task 006C with the cited RAG chatbot.

## Security controls

- Verified project access before retrieval.
- Project isolation repeated in every candidate query.
- Active/current/processed filters enforced before and after ranking.
- Bound SQL parameters used for query text and filters.
- Expanding SQLAlchemy parameters used for list filters.
- Query vector is validated as finite before pgvector casting.
- No query text appears in application logs.
- No secrets appear in result metadata or provider errors.
- Request and response sizes are bounded.
- External reranking is opt-in and disabled by default.
- Client-side filters do not replace backend authorization.

## Tests added

Coverage includes:

- lexical retrieval with page citation;
- vector retrieval over indexed chunks;
- hybrid retrieval and fusion metadata;
- document-id and document-type filters;
- inactive-document exclusion;
- project isolation;
- authentication requirement;
- request validation;
- lexical mode independent from embedding-provider availability;
- optional local reranking;
- safe missing-reranker response;
- NVIDIA request/response mapping;
- safe NVIDIA provider failure;
- optional real PostgreSQL pgvector and full-text integration.

## Validation performed

### Full backend test suite

Command:

```bash
DATABASE_URL='sqlite:///:memory:' \
PYTHONPATH="/tmp/test_stubs:$PWD" \
pytest -q
```

Result:

```text
161 passed, 3 skipped
```

The three skipped tests are explicitly marked PostgreSQL integration tests and require a disposable `TEST_POSTGRES_DATABASE_URL`.

The execution container did not include the project's installed `pwdlib` and `redis` packages. Temporary import-compatible test stubs were placed outside the project at `/tmp/test_stubs` only to allow the SQLite-isolated suite to execute. They are not included in this deliverable and do not replace the real dependencies declared in `requirements.txt`.

### New Task 006B tests

The dedicated retrieval and reranking tests passed as part of the full suite.

### Python compilation

```text
python -m compileall -q app migrations tests
COMPILE_OK
```

### OpenAPI route registration

```text
/api/v1/projects/{project_id}/search
OPENAPI_ROUTE_OK
```

### Environment parsing regression check

```text
EMBEDDING_DIMENSIONS="1024" → int 1024
PASS
```

### Alembic PostgreSQL offline generation

```text
alembic upgrade head --sql
PASS
```

Generated SQL included both Task 006B indexes and advanced the revision from `a4e7c2d9f601` to `b8f4d1c2e907`.

### Source/style sanity scan

- Python compilation passed.
- No Python line exceeded the configured 100-character target in Task 006B source/tests/migration.
- No trailing whitespace was found by the local scan.
- No API-key pattern was found in the deliverable.

## Validation not available in this execution environment

The following checks remain mandatory on the user's local validated Docker environment:

- real PostgreSQL migration application;
- real GIN index creation;
- real pgvector query execution;
- optional `TEST_POSTGRES_DATABASE_URL` integration test;
- Docker health checks;
- Ruff;
- mypy;
- frontend `npm ci`, lint, type-check, and production build;
- complete `scripts/test-all.ps1` run.

A frontend npm installation was attempted, but the execution environment did not provide a complete usable dependency installation. Partial generated `node_modules` content was removed from the deliverable and no frontend validation success is claimed here.

## Local validation commands

From the Git repository root:

```powershell
Copy-Item ".env.example" ".env" -ErrorAction SilentlyContinue
Copy-Item ".\backend\.env.example" ".\backend\.env" -ErrorAction SilentlyContinue
Copy-Item ".\frontend\.env.example" ".\frontend\.env.local" -ErrorAction SilentlyContinue

docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
docker compose ps
```

Expected revision:

```text
b8f4d1c2e907 (head)
```

Then:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File ".\scripts\test-all.ps1" `
  -SkipDocker
```

Expected final result:

```text
ALL REQUESTED CHECKS PASSED
```

## Known limitations

- Retrieval is synchronous in Task 006B.
- No Redis retrieval cache is introduced yet.
- Search-query analytics are intentionally not persisted.
- Full-text configuration is language-neutral rather than language-specific.
- No fuzzy/typo search extension such as `pg_trgm` is introduced yet.
- No user-facing search/chat interface is included yet.
- No answer generation occurs in this task.
- No LLM decides the official quality score.
- External reranking requires explicit provider configuration and may send selected passages to that provider.
- The local deterministic embedding and reranking adapters are test/development tools, not production semantic models.

## Recommended next task

```text
Task 006C — Cited RAG Chatbot
```

It should add:

- provider-neutral chat-completion abstraction;
- OpenRouter and NVIDIA NIM chat adapters;
- retrieval-grounded answer generation;
- strict citation enforcement;
- answerability and insufficient-evidence behavior;
- project conversation persistence;
- prompt-injection resistance boundaries;
- frontend chat workspace;
- audit metadata without storing secrets;
- deterministic quality engine kept separate from LLM answers.

## Integrity manifest

A SHA-256 manifest for the complete unpacked deliverable is included at:

```text
docs/ai/reports/TASK_006B_FILE_MANIFEST.sha256
```
