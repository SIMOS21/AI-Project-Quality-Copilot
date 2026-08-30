# Task 007L — Corrective Action Management

## Objective

Convert sourced Agent recommendations into an enterprise-style corrective-action register that can be
assigned, prioritized, tracked, evidenced, verified, and audited without weakening the human-control model
introduced by Tasks 007A–007J.

## Delivered

### Backend

- New `CorrectiveAction` and `CorrectiveActionEvent` persistence models.
- New Alembic revision `a9b7c6d5e4f3` on top of `f1a2b3c4d5e6`.
- Full CRUD/read workflow API for project corrective actions.
- Dashboard aggregation for operational KPIs.
- Controlled state machine:
  `to_validate -> open -> in_progress -> completed -> verified`, with blocked/cancelled branches.
- Mandatory actual closure evidence before completion.
- Human validation, completion and verification actor/timestamp capture.
- Idempotent import from completed Agent missions.
- Preservation of recommended owner, due delay, expected result, dependencies, closure requirement and
  risk-if-not-done from Agent action payloads.
- Per-action immutable audit events.
- Project archive protection and existing project-visibility rules reused.

### Frontend

- New **Actions** tab in the project navigation.
- Professional KPI strip.
- Table / Kanban / Timeline views.
- Status, priority and text filters.
- Import from latest completed Agent mission.
- Manual corrective-action creation modal.
- Detailed action sheet with source lineage, owner, due date, dependencies, expected result and risk.
- Closure-evidence capture.
- Controlled transition buttons.
- Audit history.

### Compatibility

The locally validated Task 007K.1 Gold-suite fix is included in this 007L base:
40 Gold cases = 36 answerable + 4 no-answer controls.

## Validation performed in packaging environment

- Python `compileall`: PASS.
- Alembic graph: exactly one head, `a9b7c6d5e4f3`: PASS.
- Service-level SQLite smoke test: Agent import -> validation -> in progress -> evidence -> completion ->
  verification -> dashboard 100%: PASS.
- TypeScript parser pass with `tsc --noResolve`: no syntax diagnostics; unresolved imports are expected because
  the portable project ZIP excludes `node_modules`.
- Full pytest could not be executed in the packaging environment because the external `pwdlib` dependency is
  not installed there. `backend/tests/test_corrective_actions.py` is included for execution in the Docker/local
  development environment.

## Local acceptance criteria

1. `scripts/start-dev.ps1 -ForceRebuild` succeeds.
2. `docker compose exec -T backend alembic current` shows `a9b7c6d5e4f3 (head)`.
3. `scripts/verify-task-007l.ps1` passes.
4. In PACC, **Actions -> Importer depuis Agent** materializes the latest Agent recommendations.
5. Re-import creates no duplicates.
6. A pending action requires validation before work starts.
7. Completion is blocked until closure evidence is added.
8. Completed actions can be human-verified.
9. KPI, Kanban and Timeline views reflect transitions and overdue dates.
