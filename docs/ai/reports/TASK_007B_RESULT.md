# Task 007B Result

## Status

Implemented and validated the controlled execution workflow for approved agent actions.

## Functional scope

- The quality-analysis agent itself remains read-only.
- A proposal must first receive an explicit human approval.
- Execution is a separate operation restricted to administrators and project managers.
- A five-minute one-time challenge is generated before execution.
- Only the challenge-token hash is stored.
- The user must enter the exact server-generated confirmation phrase.
- The backend, not the LLM or browser, selects the executable effect.
- The only allowlisted action is `create_follow_up_task`.
- A successful execution creates an internal follow-up task linked to the project, run, proposal, execution, and actor.
- An executed effect can be rolled back by cancelling the follow-up task.
- Rollback preserves all audit records and does not hard-delete the task.

## Security controls

- No arbitrary LLM-produced command is executable.
- No shell, SQL, filesystem, document, score, user, or configuration mutation is exposed.
- Approval and execution are separate user actions.
- Confirmation tokens are random, one-time, time-limited, and stored only as SHA-256 hashes.
- Confirmation comparisons use constant-time comparison.
- One execution record is allowed per proposal.
- Repeated execution and repeated rollback are rejected.
- Project scoping is enforced on every endpoint.
- Quality managers may approve/reject proposals but are not allowed to execute effects.
- All preparation, success, failure, and rollback events are auditable.

## Backend additions

### Models

- `AgentActionType`
- `AgentExecutionStatus`
- `AgentFollowUpStatus`
- `AgentActionExecution`
- `AgentFollowUpTask`

`AgentActionProposal` now contains:

- `action_type`
- `action_payload`

### API endpoints

- `POST /api/v1/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/prepare`
- `POST /api/v1/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/confirm`
- `POST /api/v1/projects/{project_id}/agents/runs/{run_id}/actions/{action_id}/execution/rollback`

### Migration

- Revision: `c8d4e6f1a205`
- Previous revision: `a7b3c9d2e604`
- New tables:
  - `agent_action_executions`
  - `agent_follow_up_tasks`

## Frontend additions

The Agent run page now supports:

- displaying execution and follow-up-task status;
- preparing an approved action;
- a second-confirmation modal with exact phrase entry;
- an optional execution comment;
- executing the allowlisted effect;
- a professional rollback modal with a required reason;
- refreshed audit information after every operation.

## Additional fixes included

- Restored non-empty root Docker Compose and documentation files from Task 006E.
- Added the missing `formatDateTime` formatter required by the Agent pages.
- Changed Agent evidence retrieval from restrictive lexical matching to hybrid retrieval with broader OR semantics.
- Added one automatic citation-repair attempt before using the deterministic summary fallback.

## Validation performed

### Backend tests

Tests were executed in isolated SQLite batches with temporary dependency stubs only for unavailable environment packages (`pwdlib` and `redis`). Project code was not modified for those stubs.

- Authentication, users, projects, health: **81 passed**
- Documents, processing, document intelligence, data quality: **58 passed**
- Embeddings, retrieval, reranking, LLM runtime, chat: **43 passed**
- Agents and controlled execution: **8 passed**
- Total: **190 passed**
- PostgreSQL-only integration tests: **3 skipped**

### Static validation

- Python compilation: passed
- PostgreSQL Alembic offline SQL generation: passed
- Alembic head: `c8d4e6f1a205`
- OpenAPI registration: 7 Agent operations, including all 3 execution endpoints
- TypeScript/TSX syntax validation: 56 files, 0 syntax errors
- Internal frontend imports used by Task 007B: present

## Not executed in this environment

- Docker Compose runtime against a real PostgreSQL and Redis stack
- Real PostgreSQL migration execution
- `npm ci`, ESLint, full Next.js type-check, and production build

These checks must be run on the target Windows/Docker environment.

## Manual acceptance scenario

1. Run a quality-agent analysis.
2. Approve one proposed action.
3. Click **Préparer l’exécution**.
4. Copy the exact confirmation phrase displayed by the server.
5. Confirm execution.
6. Verify that the execution status becomes `succeeded` and a follow-up task is `open`.
7. Verify `action_execution_prepared` and `action_executed` in the audit log.
8. Click **Annuler l’effet**, enter a reason, and confirm.
9. Verify that the execution becomes `rolled_back` and the follow-up task becomes `cancelled`.
10. Verify `action_rolled_back` in the audit log.

## Recommended next task

Task 007C: follow-up-task workspace, ownership, due dates, status transitions, notifications, and project-level action tracking.
