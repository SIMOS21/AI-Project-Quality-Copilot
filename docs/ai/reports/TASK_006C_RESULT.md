# Task 006C Result

## Status

Implemented and validated in the available execution environment.

Task 006C adds a project-scoped grounded RAG chat, mandatory persisted
citations, an LLM-provider abstraction, and a complete Next.js chat page. It
preserves the deterministic quality engine as the only source of official
quality scores.

## Existing architecture inspected

The implementation extends the validated Task 006B repository and reuses:

- JWT authentication and project-level access masking;
- PostgreSQL, SQLAlchemy, Alembic, and Redis configuration;
- active/current/processed document selection;
- curated document chunks and source metadata;
- Task 006A embeddings and pgvector index;
- Task 006B lexical/vector/hybrid retrieval and optional reranking;
- the existing typed frontend API client and project workspace layout.

No alternative backend, database, or frontend framework was introduced.

## Architecture implemented

```text
Project chat page
       |
Typed chat API client
       |
FastAPI project-scoped chat endpoints
       |
Chat service
  |          |             |
History   Task 006B     LLM provider
storage   retrieval     abstraction
  |          |         /      |       \
Postgres  pgvector   local  OpenRouter NVIDIA NIM
                      grounded   / OpenAI-compatible
```

The response path is:

```text
question
-> project authorization
-> hybrid/vector/lexical retrieval
-> bounded escaped source context
-> LLM generation
-> citation-marker validation
-> persist user message, assistant message and citation snapshots
-> return grounded answer or deterministic refusal
```

## Database and migration

Alembic revision:

```text
d3c7a9e5f204_add_rag_chat.py
```

New tables:

- `chat_conversations`;
- `chat_messages`;
- `chat_citations`.

Stored citation snapshots include:

- source rank;
- chunk, document, and version identifiers;
- filename and version number;
- chunk index and source kind;
- page, sheet, and section;
- quoted evidence;
- retrieval or reranking score.

Conversation and message records preserve provider/model and knowledge-base
version metadata for auditability. Conversations use logical archival.

## Endpoints implemented

```text
POST   /api/v1/projects/{project_id}/chat/conversations
GET    /api/v1/projects/{project_id}/chat/conversations
GET    /api/v1/projects/{project_id}/chat/conversations/{conversation_id}
POST   /api/v1/projects/{project_id}/chat/conversations/{conversation_id}/messages
DELETE /api/v1/projects/{project_id}/chat/conversations/{conversation_id}
```

The OpenAPI schema exposes three chat paths and five operations.

## LLM providers

Implemented providers:

- `local_grounded`: deterministic development/test provider, no API key;
- `openrouter`: OpenAI-compatible Chat Completions adapter;
- `nvidia_nim`: OpenAI-compatible Chat Completions adapter;
- `openai_compatible`: configurable compatible endpoint.

The adapter accepts an API version root or a complete `/chat/completions`
endpoint. OpenRouter-specific attribution headers are optional and configurable.
Provider failures are converted to safe API errors without returning API keys,
remote response bodies, or internal stack traces.

## Grounding and citation controls

Implemented controls:

- retrieved document text is treated as untrusted input;
- source attributes and content are HTML-escaped before prompt construction;
- the system instruction explicitly forbids following commands inside sources;
- the model is limited to supplied project evidence;
- only source identifiers present in the current context are valid;
- every substantive answer line must contain a source marker;
- partially uncited, uncited, and out-of-range outputs are rejected;
- insufficient evidence produces a fixed refusal message;
- citation records are derived from server-side retrieval results, not from
  model-provided filenames or locations;
- archived projects and conversations are read-only;
- project access is masked as not found for unauthorized users;
- configurable limits bound questions, context, history, top-k, message count,
  provider timeouts, and output size.

These controls reduce risk but do not make LLM output a substitute for the
deterministic quality engine or human review.

## Frontend implemented

New route:

```text
/projects/[projectId]/chat
```

The project navigation now includes **Chat IA**.

The page includes:

- responsive conversation list;
- create and archive conversation actions;
- conversation history;
- suggested project questions;
- hybrid, semantic, and lexical retrieval modes;
- optional reranking;
- send-on-Enter and multiline Shift+Enter behavior;
- pending user message and generation indicator;
- prevention of conversation-switch races during generation;
- grounded and insufficient-evidence badges;
- copy-answer feedback;
- expandable source cards;
- filename, version, page/sheet/section, quote, and source rank;
- loading, empty, error, retry, archived-project, and read-only states;
- mobile/tablet/desktop responsive behavior.

## Files added

Backend:

```text
backend/app/llm/__init__.py
backend/app/llm/base.py
backend/app/llm/factory.py
backend/app/llm/local_grounded.py
backend/app/llm/openai_compatible.py
backend/app/models/chat.py
backend/app/repositories/chat_repository.py
backend/app/schemas/chat.py
backend/app/services/chat_service.py
backend/app/api/v1/chat.py
backend/migrations/versions/d3c7a9e5f204_add_rag_chat.py
backend/tests/test_chat.py
backend/tests/test_llm_providers.py
```

Frontend:

```text
frontend/lib/api/chat.ts
frontend/app/(app)/projects/[projectId]/chat/page.tsx
```

Configuration and integration files were updated without adding secrets.

## Environment variables added

```text
LLM_PROVIDER
LLM_MODEL
LLM_API_BASE_URL
LLM_API_KEY
LLM_REQUEST_TIMEOUT_SECONDS
LLM_TEMPERATURE
LLM_MAX_OUTPUT_TOKENS
CHAT_MAX_QUESTION_CHARS
CHAT_MAX_CONTEXT_CHARS
CHAT_MAX_HISTORY_MESSAGES
CHAT_MAX_MESSAGES_PER_CONVERSATION
CHAT_DEFAULT_TOP_K
CHAT_MAX_TOP_K
OPENROUTER_SITE_URL
OPENROUTER_APP_TITLE
```

## Validation performed

### Backend tests

Command executed with isolated SQLite and temporary test-only compatibility
stubs for dependencies unavailable in the sandbox:

```text
pytest -q
```

Result:

```text
171 passed, 3 skipped in 12.83s
```

The three skipped tests are existing PostgreSQL integration tests that require a
disposable live PostgreSQL instance.

### Python compilation

```text
python -m compileall -q app tests migrations
```

Result: PASS.

### Alembic PostgreSQL SQL generation

```text
alembic upgrade head --sql
```

Result: PASS. The generated chain reaches:

```text
b8f4d1c2e907 -> d3c7a9e5f204
```

and includes all three chat tables and their indexes/constraints.

### OpenAPI registration

Result: PASS.

```text
3 chat paths
5 chat operations
```

### Frontend static checks available in the sandbox

- TypeScript/TSX parser check on all modified frontend files: PASS;
- internal `@/` import resolution for modified files: PASS;
- no temporary type-check stubs retained in the project.

## Validation not executable in this sandbox

The sandbox did not provide Docker and could not install frontend dependencies
from the npm registry. Therefore the following are intentionally left for the
local Docker/Windows environment and are not claimed as passed here:

```text
npm ci
npm run lint
npm run type-check
npm run build
npm audit
docker compose up -d --build
docker compose exec backend alembic upgrade head
scripts/test-all.ps1
```

## Known limitations

- Responses are non-streaming in this task.
- The local deterministic provider is only for development and testing; it is
  not a semantic production LLM.
- Citation validation confirms marker coverage and server-side source identity,
  but cannot mathematically prove that every generated sentence is entailed by
  its cited passage. Human review remains necessary for consequential use.
- Dedicated processing and retrieval-debug pages are not part of Task 006C;
  the chat page consumes those backend capabilities.
- Semantic response caching and invalidation are not implemented yet.
- Tool-using agents are not implemented yet.
- External provider privacy, retention, rate limits, cost, and model availability
  depend on the selected provider and deployment configuration.

## Recommended next task

Task 006D should harden production LLM operations:

- provider health/status endpoint without exposing secrets;
- controlled model configuration;
- token and cost telemetry;
- retries with bounded exponential backoff;
- rate limiting and per-project quotas;
- optional streaming with disconnect cancellation;
- semantic cache keyed by project knowledge-base version;
- admin-facing provider configuration guidance.

After that, Task 007 can introduce narrowly scoped, auditable agents whose tools
cannot override deterministic quality decisions.
