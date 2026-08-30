# Task 007O — Enterprise Acceptance & Hardening

## Goal

Freeze the reliability contract before production/deployment work. 007O does not replace the final E2E campaign; it makes that campaign deterministic, observable and repeatable.

## Added

- `GET /api/v1/health/live`: process liveness without dependency coupling.
- `GET /api/v1/health/ready`: PostgreSQL + Redis readiness.
- `GET /api/v1/projects/{project_id}/acceptance/readiness`: authenticated, non-destructive project readiness snapshot.
- Redis Agent-worker heartbeat with TTL and Docker health enforcement.
- Safe generic 500 response path with request/security headers preserved.
- Project `Validation` workspace.
- `scripts/final-acceptance.ps1` machine-readable acceptance runner.
- `scripts/verify-task-007o.ps1` release/source deployment verifier.

## Readiness contract

Blocking failures are reserved for capabilities required for the application to work correctly: PostgreSQL, Redis, pgvector in PostgreSQL, asynchronous Agent worker when enabled, an active corpus, completed processing, chunks and minimum embedding coverage.

Warnings surface production hardening or demo-completeness gaps without inventing a failure: development JWT secret, ClamAV profile, missing benchmark/quality/Agent history, and stale mission signals.

## Database

No migration. Alembic head remains `b3c8d7e6f5a4` from Task 007M.
