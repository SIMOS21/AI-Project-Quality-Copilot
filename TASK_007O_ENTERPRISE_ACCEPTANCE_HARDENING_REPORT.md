# Task 007O — Enterprise Acceptance & Hardening

## Objective

Task 007O hardens the cumulative 007N platform and prepares one evidence-producing final acceptance campaign. The user explicitly requested that complete end-to-end testing be performed once, after all remaining product work is complete, rather than rebuilding and manually retesting each intermediate lot. For that reason, 007O adds non-destructive readiness checks and final-test infrastructure without claiming that the future deployment has already passed final acceptance.

## Functional additions

### 1. Project Validation workspace

New project tab:

```text
/projects/{projectId}/acceptance
```

It displays:

- overall readiness score;
- blocking failures and warnings;
- frontend/backend release alignment;
- active vs processed documents;
- chunk and embedding coverage;
- completed quality runs;
- completed RAG/LLM benchmark runs;
- completed Agent missions;
- corrective-action coverage;
- grouped platform, data, AI, governance and operations checks.

The page is read-only apart from refresh. It does not create documents, Agent missions, actions or benchmark runs.

### 2. Acceptance API

```text
GET /api/v1/projects/{project_id}/acceptance/readiness
```

The service preserves existing project-access semantics: an inaccessible foreign project is returned as 404 rather than revealing its existence.

Check statuses:

```text
passed
warning
failed
not_applicable
```

Only `failed` checks explicitly tagged `blocking=true` produce an overall `blocked` state.

### 3. Liveness vs readiness

```text
GET /api/v1/health/live
GET /api/v1/health/ready
```

`live` proves that the FastAPI process is running and is intentionally independent of PostgreSQL/Redis. `ready` validates required backend dependencies and is now used by the Docker backend health check. The original `/api/v1/health` endpoint is preserved for compatibility.

### 4. Agent worker heartbeat

The async Agent worker publishes a short-lived Redis heartbeat from an independent daemon thread, so a long-running mission does not make the worker appear dead. Docker's worker health check validates both Redis connectivity and heartbeat freshness.

New settings:

```text
AGENT_WORKER_HEARTBEAT_KEY=aqc:agent:worker:heartbeat
AGENT_WORKER_HEARTBEAT_TTL_SECONDS=30
```

### 5. Safe unexpected-error handling

Unhandled request exceptions are converted to the standard generic error envelope:

```json
{
  "success": false,
  "error": {
    "code": "INTERNAL_SERVER_ERROR",
    "message": "The service encountered an unexpected error.",
    "details": {}
  }
}
```

Internal exception text is logged server-side and is not returned to the client. The governance middleware still adds request identity and browser security headers to the safe 500 response.

### 6. Final acceptance runner

New script:

```text
scripts/final-acceptance.ps1
```

It can validate, after the product is frozen:

- Docker Compose syntax;
- required container running/health state;
- backend liveness/readiness;
- frontend/backend release alignment;
- API security headers;
- exactly one Alembic head and database-current alignment;
- PostgreSQL pgvector extension;
- critical OpenAPI route presence;
- authentication when an email is supplied (password prompted as a SecureString);
- project documents, embeddings, quality, Agents, Evaluation, Actions, Governance, Reports and Acceptance endpoints;
- optional full code-quality/test/build suite.

Outputs:

```text
artifacts/acceptance/final-acceptance.md
artifacts/acceptance/final-acceptance.json
```

## Database and migrations

007O adds no persistence table and no Alembic revision. The head remains:

```text
b3c8d7e6f5a4
```

This intentionally reduces migration risk immediately before deployment and presentation preparation.

## Validation performed while building 007O

The following checks were executed in the artifact environment:

- Python compileall on application and tests: passed.
- Alembic graph inspection: one head, `b3c8d7e6f5a4`.
- OpenAPI import/smoke with isolated SQLite and dependency stubs: acceptance + liveness + readiness routes present.
- Acceptance service calculation smoke: passed.
- New 007O backend tests: 14 passed.
- Existing non-PostgreSQL backend suite with local stubs for unavailable external packages: 252 passed, 3 PostgreSQL-only tests skipped/not executed in the isolated SQLite run.
- TypeScript/TSX syntax parse: 80 files, 0 parse errors.
- Frontend application/component/lib/type mojibake scan: 0 files.

The dependency stubs used only in this isolated artifact environment replace unavailable Redis/password packages and are not part of the delivered source tree. They do not replace the required final Docker build and real PostgreSQL integration campaign on the user's machine.

## Remaining validation intentionally deferred

Per the agreed workflow, the following are not claimed as passed until the final campaign:

- real Docker production builds after all remaining lots are integrated;
- PostgreSQL concurrency/integration tests;
- real Redis/worker heartbeat under the deployed Compose stack;
- complete PACC browser E2E scenario;
- controlled dependency-failure/recovery exercises;
- final PDF/DOCX download verification from the integrated release.

## Release

Backend/frontend runtime release marker:

```text
007O
```
