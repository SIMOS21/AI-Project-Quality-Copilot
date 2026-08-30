# Task 006A Result

## Status

Implemented and validated in the available execution environment.

Task 006A adds incremental embedding generation and PostgreSQL pgvector
indexing for curated/silver document chunks. It does not yet expose semantic
search, reranking, RAG answer generation, agents, or semantic caching.

## Scope delivered

- provider-neutral embedding interface;
- deterministic local development/test provider;
- OpenAI-compatible external provider adapter;
- provider identifiers for `openrouter`, `nvidia_nim`, and generic
  `openai_compatible` configurations;
- fixed 1024-dimensional vector schema;
- incremental project-wide indexing;
- scoped document-version indexing;
- force reindex option;
- embedding coverage/status endpoint;
- paginated run history and run detail;
- auditable run counters and safe failures;
- PostgreSQL HNSW cosine index;
- strict project isolation and archive protection;
- environment configuration and Docker propagation;
- automated API/service tests.

## Architecture

```text
processed document chunks
        ↓
EmbeddingService
        ↓
EmbeddingProvider interface
   ↙                    ↘
local_hash       OpenAI-compatible adapter
                    ↓
        OpenRouter / NVIDIA NIM / other
        ↓
chunk_embeddings (vector(1024))
        ↓
PostgreSQL HNSW cosine index
```

The official project-quality score remains deterministic. Embeddings are a
retrieval foundation only and do not calculate compliance scores.

## Database changes

Migration:

```text
a4e7c2d9f601_add_chunk_embeddings.py
```

### `embedding_runs`

Stores:

- project and initiating user;
- provider, model and dimensions;
- optional document/version scope;
- running/completed/failed status;
- total, embedded, skipped and failed chunk counts;
- safe error message;
- start/completion timestamps.

### `chunk_embeddings`

Stores:

- project, document, version and chunk identifiers;
- source run;
- provider and model;
- dimensions;
- content SHA-256;
- the 1024-dimensional vector;
- creation/update timestamps.

The unique key is:

```text
(chunk_id, provider, model)
```

This prevents duplicate rows. Reindexing updates the existing row for the same
provider/model.

PostgreSQL index:

```text
HNSW (embedding vector_cosine_ops)
```

Deleting a curated chunk cascades to its embedding row.

## Provider design

### `local_hash`

A deterministic, dependency-free provider for:

- unit and integration tests;
- local development without credentials;
- validating migration/index workflows;
- UI/API demonstrations.

It is intentionally documented as non-production and does not claim semantic
quality comparable to a trained embedding model.

### External OpenAI-compatible adapter

Supported configuration identifiers:

```text
openrouter
nvidia_nim
openai_compatible
```

The adapter sends batched requests to:

```text
{EMBEDDING_API_BASE_URL}/embeddings
```

It validates:

- HTTP success;
- response structure;
- number of returned vectors;
- exactly 1024 dimensions;
- finite numerical values.

API keys and provider response bodies are never returned in public errors or
stored in run records.

## Incremental behavior

For the configured provider/model, a chunk is skipped when all of these match:

- chunk identifier;
- content SHA-256;
- dimensions;
- provider;
- model.

A changed chunk or `force=true` recomputes the vector. Project-wide runs only
include active documents and current successfully processed versions. Scoped
runs can select a specific active, successfully processed document version.

A PostgreSQL project advisory lock serializes final embedding mutations.
Before persistence, eligible chunks and content hashes are checked again so a
concurrent document reprocessing run cannot attach a stale vector to changed or
removed content.

## API endpoints

```text
POST /api/v1/projects/{project_id}/embeddings/runs
GET  /api/v1/projects/{project_id}/embeddings/status
GET  /api/v1/projects/{project_id}/embeddings/runs
GET  /api/v1/projects/{project_id}/embeddings/runs/{run_id}
```

### Run request

```json
{
  "force": false,
  "document_id": null,
  "version_number": null
}
```

`version_number` is accepted only when `document_id` is supplied.

### Status response data

Includes:

- configured provider/model/dimensions;
- whether the provider configuration is complete;
- eligible chunks;
- indexed chunks;
- pending chunks;
- coverage percentage;
- latest completed run.

Raw vectors are never exposed by the API.

## Configuration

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

The schema is deliberately fixed at 1024 dimensions. Selecting a model with a
different output dimension requires a new migration and complete reindex.

## Security and isolation

- Every endpoint requires a valid bearer token.
- Project ownership/administrator access is checked before data access.
- Inaccessible projects return the same safe `404` as missing projects.
- Archived projects cannot be indexed.
- Inactive or unprocessed scoped documents are rejected.
- Secrets are loaded only from settings and are never persisted.
- Raw vectors are internal and never serialized to clients.
- Provider errors use safe `502/503` envelopes without leaking remote content.
- Per-run chunk and input limits reduce accidental cost and resource abuse.

## Files added

```text
backend/app/api/v1/embeddings.py
backend/app/db/vector.py
backend/app/embeddings/__init__.py
backend/app/embeddings/base.py
backend/app/embeddings/factory.py
backend/app/embeddings/local_hash.py
backend/app/embeddings/openai_compatible.py
backend/app/models/embedding.py
backend/app/repositories/embedding_repository.py
backend/app/schemas/embedding.py
backend/app/services/embedding_service.py
backend/migrations/versions/a4e7c2d9f601_add_chunk_embeddings.py
backend/tests/test_embedding_providers.py
backend/tests/test_embeddings.py
docs/ai/reports/TASK_006A_RESULT.md
```

## Files updated

```text
.env.example
README.md
backend/.env.example
backend/README.md
backend/app/api/v1/__init__.py
backend/app/core/config.py
backend/migrations/env.py
backend/requirements.txt
docker-compose.yml
docs/ai/01_ARCHITECTURE.md
```

The Task 005 frontend and all existing backend business features were otherwise
preserved.

## Validation performed

### Automated backend suite

```text
149 passed, 2 skipped
```

The thirteen new embedding tests passed (nine API/service tests and four provider tests). The two skipped tests are the existing
PostgreSQL-only concurrency tests.

The execution container did not include the repository's `pwdlib` and `redis`
packages. To execute the existing SQLite suite here, temporary test-only stubs
outside the repository were used for those two imports. No stub was added to
the deliverable and no production file was changed for this purpose.

### Alembic

A clean SQLite migration database successfully upgraded through every migration
to:

```text
a4e7c2d9f601 (head)
```

### PostgreSQL SQL compilation

The SQLAlchemy model compiled to:

```text
embedding vector(1024)
CREATE INDEX ... USING hnsw (embedding vector_cosine_ops)
```

Insert bindings compile with an explicit cast to `vector(1024)`, avoiding a
mandatory Python pgvector adapter for basic persistence.

### Static checks

- Python `compileall`: passed;
- new-file import usage review: passed;
- 100-character line-length review: passed;
- direct SQLite service integration: passed;
- incremental second run: embedded `0`, skipped unchanged chunks;
- force reindex: existing rows updated without duplication.

## Validation not available in this environment

A live Docker/PostgreSQL server was not available in the execution container.
Therefore the real PostgreSQL migration, HNSW creation and provider network
request must still be confirmed on the user's workstation.

Ruff and mypy were also unavailable in this container. The workstation's
existing `scripts/test-all.ps1` remains the source of truth for the final full
validation.

## Known limitations

- Indexing is synchronous in this task. A large production corpus should move
  execution to a Redis-backed worker.
- Vector dimensions are fixed at 1024.
- No semantic search endpoint exists yet.
- No keyword/BM25 retrieval exists yet.
- No reranker exists yet.
- No RAG/chat response generation exists yet.
- No embedding-index frontend control was added in this backend-focused task.
- External providers must be configured with a model that returns exactly 1024
  dimensions.

## Recommended next task

**Task 006B — project-isolated hybrid retrieval and reranking**:

1. embed the user query through the same configured provider;
2. run pgvector cosine search restricted to the verified project and active
   current document versions;
3. add deterministic lexical ranking;
4. fuse vector and lexical ranks;
5. optionally rerank through a provider-neutral interface;
6. return evidence with document, version, page/sheet, section and chunk
   provenance;
7. add retrieval tests for project isolation, stale-version exclusion and
   deterministic ranking.
