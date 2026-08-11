# Task 007K.1 — Scientific Benchmark Stabilization

## Objective

Stabilize the first real 007K benchmark before moving to corrective-action management. The task focuses on scientific interpretability, a larger PACC evaluation corpus, explicit benchmark modes, automatic strategy recommendation and UTF-8-safe presentation.

## Delivered

- UTF-8-clean Evaluation page labelled **007K.1**.
- Benchmark mode selector: Auto, Gold PACC v1, Regression Agent, Smoke.
- Gold PACC v1: **40 cases** across factual, temporal, multi-document, governance, planning, finance, risks, results, restructuring and information-absent categories.
- 36 answerable retrieval cases + 4 no-answer controls.
- Deterministic resolution of expected PACC filenames and optional chunk anchors from curated anchor terms.
- One relevance unit per case: exact chunks when chunk gold exists, otherwise document-level gold.
- Explicit definitions/tooltips for Precision@5, Recall@5/10, MRR, nDCG@10 and Hit@10.
- Transparent benchmark score and automatic recommended strategy.
- Recommendation does not force reranking to win.
- Category and difficulty badges in the evaluation set.
- Existing Business Quality Intelligence and LLM observability retained.
- No new database migration: 007K JSON columns already persist the additional metadata.

## Recommendation formula

`0.30*nDCG@10 + 0.25*MRR + 0.20*Recall@10 + 0.15*Precision@5 + 0.10*Hit@10`

Latency is a tie-breaker only.

## Gold benchmark caveat

Expected source documents are curated. Chunk anchors are resolved deterministically from expected documents plus anchor terms. The benchmark is therefore stronger than the Agent-derived regression suite while remaining reproducible. For a publication-grade experiment, a second human reviewer should validate the chunk anchors and adjudicate disagreements.

## Validation performed in the build workspace

- Python compilation of 007K.1 schemas, service, API and new tests: passed.
- JSON validation: 40 cases, 36 answerable, 4 no-answer controls.
- Source UTF-8/mojibake scan on new 007K.1 files: passed.
- Full pytest could not run in the isolated artifact environment because runtime dependency `pwdlib` is not installed there. The user's Docker environment remains the authoritative integration test environment.

## Expected local validation

1. Build frontend/backend/agent-worker.
2. Confirm `/api/v1/health` release is `007K.1`.
3. Run `scripts/verify-task-007k1.ps1`.
4. Open PACC Casablanca > Evaluation.
5. Select **Gold PACC v1** or **Auto** and launch one run.
6. Confirm 40 persisted cases, 36 scored retrieval cases and four no-answer controls.
7. Confirm exactly one retrieval strategy is marked **Recommandée**.
