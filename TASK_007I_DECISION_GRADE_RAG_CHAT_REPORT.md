# Task 007I — Decision-Grade RAG Chat

## Base

Task 007I is built on the complete Task 007H Professional Evidence Explorer.
No database migration was required. Alembic remains at `d9e7f4a2b610`.

## Business objective

Reduce the latency and token cost of complex project questions while preserving
strict grounding, auditability and human-controlled follow-up.

## Delivered capabilities

### Evidence budgets

The request now accepts `response_depth`:

- `fast`: bounded context, up to six selected sources and no remote citation repair;
- `standard`: balanced professional response with eight to ten selected sources;
- `deep`: larger evidence/context budget and optional citation repair.

The backend diversifies selected sources across documents and years before the
prompt is built. Source contents are compacted before being sent to the provider.

### One-call safety path

Fast and standard professional requests use at most one provider generation call.
If citations are absent or invalid, the response is replaced with a deterministic,
database-backed evidence brief. Deep mode may still perform the configured repair
attempt.

### Explicit information-gap detection

Requests for an e-mail address are checked against the selected evidence. When no
address exists, the Chat returns a precise sourced absence statement without an
LLM call. This avoids hallucinated contact details and unnecessary latency.

### Transparent performance

Each assistant message records and displays:

- response profile;
- retrieved and selected evidence counts;
- context size and evidence budget;
- provider call count;
- generation latency;
- response path (`provider`, `deterministic_fallback`, `semantic_cache`, etc.).

### Professional UX

- long answers start with a compact decision view and can be expanded;
- inline `[Sx]` citations scroll to and open the matching source card;
- answers export to DOCX and PDF with a verified-source appendix;
- **Créer une mission** transfers the analysis and source scope into the Agent
  mission composer through the existing session draft mechanism.

## API changes

Existing message endpoints accept:

```json
{
  "response_depth": "fast | standard | deep"
}
```

New endpoint:

```text
GET /api/v1/projects/{project_id}/chat/messages/{message_id}/export?format=docx|pdf
```

## Files added

- `backend/app/services/chat_export_service.py`
- `scripts/verify-task-007i.ps1`
- `TASK_007I_DECISION_GRADE_RAG_CHAT_REPORT.md`

## Main files updated

- `backend/app/services/chat_service.py`
- `backend/app/schemas/chat.py`
- `backend/app/api/v1/chat.py`
- `backend/app/repositories/chat_repository.py`
- `frontend/app/(app)/projects/[projectId]/chat/page.tsx`
- `frontend/components/ui/markdown-content.tsx`
- `frontend/lib/api/chat.ts`
- `frontend/types/domain.ts`

## Validation performed

- backend test groups: **227 passed**;
- PostgreSQL-only tests: **3 skipped** because no PostgreSQL service was available;
- Task 007I Chat tests: **20 passed**;
- DOCX export tested through the API;
- PDF export tested through the API;
- explicit e-mail information-gap path tested with zero provider calls;
- standard invalid-citation path tested with one provider call;
- Python compilation successful;
- 67 TypeScript/TSX files parsed without syntax errors;
- Alembic graph has one head: `d9e7f4a2b610`;
- Docker Compose YAML contains db, Redis, backend, frontend and ClamAV services;
- OpenAPI exposes eight Chat paths including the new export endpoint.

The backend tests were executed with SQLite and temporary compatibility modules
for `redis` and `pwdlib`, which were unavailable from the validation environment's
package mirror. These temporary modules are not included in the deliverable.

## Local validation still required

- Docker build and health checks;
- real PostgreSQL/pgvector execution;
- Ruff and mypy;
- ESLint and full TypeScript check;
- Next.js production build;
- npm audit;
- real-provider latency comparison for fast, standard and deep profiles.
