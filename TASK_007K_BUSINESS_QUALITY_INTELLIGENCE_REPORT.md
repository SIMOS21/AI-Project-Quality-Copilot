# Task 007K — Business Quality Intelligence & RAG/LLM Benchmark

## Objective

Task 007K turns the retrieval/LLM architecture into an experimentally measurable system and
separates technical pipeline health from evidence-backed business quality signals.

## New backend capabilities

- persisted `evaluation_runs` history;
- evidence-anchored benchmark cases bootstrapped from the latest completed Agent mission;
- lexical vs vector vs hybrid RRF vs hybrid + reranking comparison;
- Precision@5, Recall@5, Recall@10, MRR, nDCG@10, Hit@10, mean latency and p95 latency;
- per-case top-result trace with document/chunk/page and relevance grade;
- LLM groundedness, citation coverage/integrity, hallucination proxy, latency, tokens, cache,
  fallback and repair telemetry;
- optional token-price-based cost estimation without hardcoding provider prices;
- live Business Quality Intelligence with technical, documentary, governance, planning, risk,
  finance, scope and performance dimensions;
- explicit `not_assessed` state for uncovered business dimensions;
- exportable JSON evaluation report.

## New API

- `POST /api/v1/projects/{project_id}/evaluation/runs`
- `GET /api/v1/projects/{project_id}/evaluation/runs/latest`
- `GET /api/v1/projects/{project_id}/evaluation/runs`
- `GET /api/v1/projects/{project_id}/evaluation/quality-intelligence`
- `GET /api/v1/projects/{project_id}/evaluation/runs/{run_id}/report`

## Persistence

New Alembic revision:

`f1a2b3c4d5e6_add_evaluation_runs.py`

Down revision: `e4c7b2a9d105`.

The new table stores only evaluation configuration, anchored case IDs, metrics and snapshots.
It does not store provider secrets or raw LLM request payloads.

## Frontend

A new project tab **Évaluation** provides:

- decision-readiness scorecard;
- technical/documentary/business score separation;
- evidence-backed dimension cards;
- retrieval benchmark comparison table;
- nDCG ranking visualization;
- LLM operational quality metrics;
- performance/token/cost telemetry;
- benchmark history and JSON export.

## Benchmark provenance

The default suite is intentionally called `agent_evidence_bootstrap`, not a human gold set.
It reuses citations already persisted by a completed controlled Agent mission and is suitable
for regression and architecture comparison. A manually curated gold suite can be submitted
through the API using `cases` with explicit relevant document/chunk IDs.

## Validation performed in the build environment

- Python compilation of backend application and Alembic migrations: PASS.
- Direct SQLite smoke test of Quality Intelligence: PASS.
- Direct SQLite smoke test of Agent-evidence bootstrap and four-strategy metric aggregation: PASS.
- Frontend TypeScript parser reached the new page without syntax/parser errors; full Next.js
  dependency resolution could not be executed in the isolated build environment because the
  uploaded source excludes the complete local `node_modules` tree and external package access
  is unavailable.
- Full repository pytest could not run in the isolated environment because `pwdlib` and other
  runtime packages cannot be downloaded. The added test module is included for execution in the
  project's Docker environment.

## Local validation

```powershell
.\scripts\start-dev.ps1 -ForceRebuild
.\scripts\verify-task-007k.ps1
docker compose exec backend alembic current
docker compose exec backend pytest -q tests/test_evaluation.py
```

Expected Alembic head: `f1a2b3c4d5e6`.

Then open the PACC project, choose **Évaluation**, and run the benchmark. The existing completed
Agent mission should provide the initial evidence-anchored regression suite automatically.
