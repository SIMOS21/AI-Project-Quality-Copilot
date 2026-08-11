# Task 007J — Production Mission Orchestration & Agent UX

## Base

Task 007J is built on the complete Task 007I Decision-Grade RAG Chat. It keeps
the 007H/007I retrieval and Chat behaviour and focuses on the production gap
revealed by real Agent runs.

## Problems reproduced before the fix

1. A Chat analysis transferred to Agents could exceed 500 characters while
   `agent_runs.objective` was still `VARCHAR(500)`. PostgreSQL therefore returned
   `StringDataRightTruncation` and the mission POST failed with HTTP 500.
2. Agent execution was synchronous. A long RAG/LLM mission kept the HTTP request
   open and an interrupted request could leave a run apparently `running` for
   hours.
3. There was no production cancellation/retry lifecycle or heartbeat-based stale
   recovery.
4. The frontend could show a generic API-connectivity message that did not
   distinguish an actual network problem from a server-side business failure.
5. Findings and actions were technically traceable but not yet presented as a
   sufficiently operational decision dossier.

## Delivered architecture

```text
Browser
  | POST mission
  v
FastAPI -------------------------------> PostgreSQL
  | creates queued run (HTTP 202)          mission state / audit / evidence
  v
Redis queue
  |
  v
agent-worker (configurable concurrency)
  |
  +--> project snapshot
  +--> quality snapshot
  +--> hybrid multi-source evidence retrieval
  +--> structured finding consolidation
  +--> grounded synthesis
  +--> controlled corrective actions
  |
  v
completed / failed / cancelled
```

The browser no longer has to hold a long request open. The dedicated worker uses
Redis as a small durable dispatch boundary while mission truth remains in
PostgreSQL.

## Mission lifecycle

Supported states:

```text
queued -> running -> completed
                 -> failed
                 -> cancelling -> cancelled
queued -----------------------> cancelled
failed/cancelled -> retry -> new queued run
```

Each run records:

- mission type and analysis depth;
- mission configuration (period and document scope);
- queue/start/completion timestamps;
- progress stage, message and percentage;
- heartbeat;
- cancellation request, actor and reason;
- attempt count;
- safe failure message.

Only one active mission is accepted per project by the application service, and a
PostgreSQL partial unique index enforces the same invariant under concurrent
requests. Duplicated Redis messages do not execute a run twice.

## Cancellation, timeout and stale recovery

Running missions check for cancellation at safe checkpoints between major
analysis stages. A queued mission can be cancelled immediately. A running mission
transitions to `cancelling` and is finalized as `cancelled` at the next checkpoint.
Already persisted evidence/findings remain available for audit.

A configurable execution timeout protects long missions. The worker also scans
for running/cancelling rows whose heartbeat is stale and moves them to `failed`,
so abandoned rows no longer block the project indefinitely.

Cancellation is cooperative rather than process-killing: a provider HTTP call
already in progress is allowed to reach its configured timeout before the next
checkpoint is evaluated.

## Database migration

Revision: `e4c7b2a9d105`  
Previous revision: `d9e7f4a2b610`

Main changes:

- `agent_runs.objective`: `VARCHAR(500)` -> `TEXT`;
- expanded run status constraint;
- mission type/depth/configuration;
- progress and heartbeat fields;
- cancellation metadata;
- nullable `started_at` for queued runs;
- automatic closure of legacy pre-007J `running` rows during migration, because a deployment restart cannot safely resume the old synchronous request;
- structured `agent_findings.analysis` JSON;
- partial unique index preventing multiple active missions for the same project.

This permanently fixes the production mismatch between the Chat-to-Agent handoff
and the old 500-character persistence limit. The API/UI still impose a bounded
4,000-character user input for predictable prompt size.

## Structured decision output

Findings can now expose:

- observed fact;
- gap;
- probable cause;
- impact;
- confidence;
- cited evidence.

Corrective action payloads can expose:

- priority;
- recommended owner;
- recommended due delay;
- expected result;
- closure evidence;
- dependencies;
- risk if not done.

Approval and controlled execution are blocked unless the parent mission is
`completed`. Cancelled, failed or still-running missions therefore cannot trigger
sensitive follow-up execution.

## Frontend improvements

### Mission composer

- professional mission types (longitudinal, risks, delivery, documentation, custom);
- concise/standard/deep analysis depth;
- optional start/end year;
- 4,000-character business objective;
- visible pre-execution plan;
- persisted local draft;
- immediate navigation to the queued run.

### Agent workspace

- automatic polling of active runs;
- active-mission banner and progress;
- queue/running/cancelling/cancelled state labels;
- cancel and retry controls;
- structured finding cards with collapsible evidence;
- richer corrective-action cards;
- action controls only after successful completion.

### API error UX

True browser/network failures now use a connectivity-specific message while HTTP
API errors continue to surface their server-provided safe message/code.

## API additions

```text
POST /api/v1/projects/{project_id}/agents/runs/{run_id}/cancel
POST /api/v1/projects/{project_id}/agents/runs/{run_id}/retry
```

Creating/retrying a mission returns HTTP `202 Accepted` when asynchronous Agent
execution is enabled. The synchronous path is intentionally retained for isolated
tests and explicit non-Docker use.

## Runtime configuration

```env
AGENT_ASYNC_ENABLED=true
AGENT_QUEUE_KEY=aqc:agent:runs
AGENT_WORKER_POLL_SECONDS=5
AGENT_WORKER_CONCURRENCY=2
AGENT_RUN_TIMEOUT_SECONDS=900
AGENT_STALE_HEARTBEAT_SECONDS=180
```

## Main files added

- `backend/app/workers/agent_queue.py`
- `backend/app/workers/agent_worker.py`
- `backend/migrations/versions/e4c7b2a9d105_add_agent_mission_lifecycle.py`
- `backend/tests/test_agent_mission_lifecycle.py`
- `scripts/verify-task-007j.ps1`

## Main files updated

- `backend/app/models/agent.py`
- `backend/app/repositories/agent_repository.py`
- `backend/app/services/agent_service.py`
- `backend/app/api/v1/agents.py`
- `backend/app/schemas/agent.py`
- `backend/app/services/professional_evidence_service.py`
- `backend/app/core/config.py`
- `docker-compose.yml`
- `.env.example`
- `backend/.env.example`
- `frontend/.env.example`
- `scripts/setup-env.ps1`
- `scripts/start-dev.ps1`
- `scripts/check-dev.ps1`
- `scripts/test-all.ps1`
- `scripts/verify-task-007i.ps1`
- `frontend/types/domain.ts`
- `frontend/lib/api/agents.ts`
- `frontend/lib/api/client.ts`
- `frontend/components/agents/agent-mission-composer.tsx`
- `frontend/components/agents/agent-labels.ts`
- `frontend/components/agents/finding-card.tsx`
- `frontend/app/(app)/projects/[projectId]/agents/page.tsx`
- `frontend/app/(app)/projects/[projectId]/agents/runs/[runId]/page.tsx`
- `frontend/app/(app)/projects/[projectId]/chat/page.tsx`

## Validation performed in the build environment

- backend test suite: **229 passed, 3 skipped**;
- dedicated Agent lifecycle/action tests included in that suite;
- Python compilation: all application and migration files compiled successfully;
- Alembic graph: one head, `e4c7b2a9d105`;
- PostgreSQL offline migration SQL generation: successful;
- Agent OpenAPI registration: cancel/retry routes present;
- Docker Compose YAML parsed with `agent-worker` present;
- modified TypeScript/TSX files passed TypeScript syntax transpilation.

A full Next.js production build could not be rerun in the artifact environment
because the internal npm mirror did not contain one transitive tarball
(`yocto-queue@0.1.0`). This is an environment/package-registry limitation, not a
source diagnostic. The previous Task 007I production build was successful on the
target Windows/Docker environment; Task 007J includes a local verification script
to validate the real target stack after extraction.

## Windows acceptance sequence

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-dev.ps1 -ForceRebuild
.\scripts\verify-task-007j.ps1
docker compose ps
```

Then validate a real Chat -> Agent flow:

1. Create a long sourced Chat analysis and choose **Créer une mission**.
2. Confirm the Agent composer retains the long objective (>500 chars).
3. Launch the mission and confirm immediate navigation to a `queued`/`running` run.
4. Confirm progress updates without keeping the launch request open.
5. Cancel one running mission and confirm `cancelling -> cancelled`.
6. Retry it and confirm a new run is created.
7. Let a mission complete and review structured findings/actions.
8. Confirm action approval/execution is unavailable on failed/cancelled runs and
   remains human-controlled on completed runs.

## Next recommended product task

Task 007K should formalize **Business Quality Intelligence & Evaluation**:

- gold-question retrieval benchmark for lexical vs vector vs hybrid/RRF;
- Precision/Recall@K, MRR, nDCG and latency;
- LLM groundedness/citation/hallucination/latency/cost evaluation;
- separation of technical pipeline score from business attention/quality signals;
- benchmark dashboard and exportable evaluation report.

This gives quantitative justification for the RAG/LLM choices before final
production hardening and PFA reporting.
