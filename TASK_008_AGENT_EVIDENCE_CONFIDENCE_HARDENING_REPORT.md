# Task 008 — Agent Evidence / Finding Confidence Hardening

## Goal

Correct the production-readiness defect where `business_relevance` (a chunk-ranking heuristic)
was exposed as if it were the confidence of a business finding.

## Root cause

Before this patch:

```text
retrieval hit -> business_relevance -> max(scores) -> finding.analysis.confidence
```

That meant one weak chunk at 0.24 could create a finding with 24% confidence, while four
independent longitudinal chunks around 0.27 still produced only 27% confidence.

A second issue forced at least one search result per evidence dimension, even when the hit was
weak. A returned result also prevented a coverage gap merely because it existed, regardless of
its relevance.

## Changes

### 1. Professional evidence gate

`backend/app/services/professional_evidence_service.py`

- Added `PROFESSIONAL_EVIDENCE_MIN_RELEVANCE = 0.18`.
- Evidence below the threshold is not allowed into the Agent professional-evidence bundle.
- Requested year scope is applied before diversity/top-k selection.
- Coverage gaps are now based on credible, in-period evidence rather than any raw hit.
- Low-quality telemetry counts relevance filtering without misclassifying out-of-period evidence.

### 2. Finding confidence v2

`backend/app/services/agent_service.py`

Finding confidence is now separate from retrieval relevance. The bounded deterministic formula
uses:

- best and mean evidence relevance;
- number of corroborating evidence items;
- distinct-document diversity;
- distinct-year diversity;
- consistency of material lifecycle/status signals;
- a single-source penalty;
- a weak-evidence penalty.

Constants:

- `AGENT_FINDING_MIN_CONFIDENCE = 0.35`
- `AGENT_ACTION_MIN_CONFIDENCE = 0.55`

The analysis payload now includes:

- `confidence_method = evidence_corroboration_v2`
- `confidence_components`

so the score is auditable.

### 3. Publication gate

A professional document finding is published only if:

- the computed finding confidence is at least 0.35; and
- direct lifecycle evidence exists for categories particularly prone to false positives:
  `scope_change`, `schedule`, and `risk`.

For example, a modest `scope_change` hit must contain a `restructured` or `cancelled` status
signal unless it is independently very strong.

### 4. Action gate

Category-specific corrective actions are proposed only when the corresponding published finding
has confidence >= 0.55.

The action payload records:

- `source_finding_confidence`
- `confidence_gate`

The generic human-validation action remains available because it is intentionally conservative
and human-in-the-loop.

### 5. Ambiguous `report` keyword

The English noun `report` was removed as a schedule/delay classifier signal. It could incorrectly
classify phrases such as `Implementation Status and Results Report` as a planning delay.

More specific terms are used instead, including `reporté`, `reportée`, `postponed`, `delayed`,
and `overdue`.

### 6. UI explainability

`frontend/components/agents/finding-card.tsx`

- Evidence cards now say `Pertinence du passage`, clearly separating retrieval relevance from
  finding confidence.
- Expanded finding cards explain the confidence using evidence/document/year counts and the best
  evidence relevance.

`frontend/types/domain.ts` now types the confidence-component payload.

## Expected behavior on P172926

The exact values depend on the newly retrieved evidence, but the expected qualitative behavior is:

- a single generic Finance passage around 24% relevance should no longer automatically become a
  published Finance finding;
- four consistent delayed-financial-reporting passages across several ISR documents/years should
  receive materially higher finding confidence than any one chunk alone;
- a weak `scope_change` retrieval hit without direct restructuring/cancellation evidence should
  not create `Périmètre et baseline modifiés`;
- category-specific actions should no longer be generated from low-confidence findings;
- missing/weak evidence dimensions should appear as coverage gaps instead of false coverage.

## Validation performed in the patch environment

Passed:

```text
python -m py_compile
  backend/app/retrieval/evidence_analysis.py
  backend/app/services/professional_evidence_service.py
  backend/app/services/agent_service.py
  backend/tests/test_agent_evidence_confidence.py
  backend/tests/test_evidence_analysis.py
```

Isolated smoke checks executed against the actual helper functions extracted from source:

```text
single weak evidence confidence: 0.190
4-document / 4-year delayed evidence confidence: 0.693
finding publication gate: 0.350
action gate: 0.550
weak generic scope-change direct support: False
direct restructured scope-change support: True
professional evidence threshold: 0.180
pre-selection period / relevance filtering: OK
```

The complete pytest suite could not be executed in the artifact environment because the installed
Python environment lacked `pwdlib`, and outbound package installation was unavailable. Run the
commands below in the project's normal Docker/local environment where requirements are installed.

## Local validation commands

```powershell
python -m py_compile .\backend\app\retrieval\evidence_analysis.py
python -m py_compile .\backend\app\services\professional_evidence_service.py
python -m py_compile .\backend\app\services\agent_service.py

docker compose up -d --build --force-recreate backend agent-worker frontend

docker compose exec backend pytest -q `
  tests/test_agent_evidence_confidence.py `
  tests/test_evidence_analysis.py `
  tests/test_professional_evidence.py
```

Then rerun exactly the same P172926 longitudinal Agent mission and compare:

- number of findings;
- confidence per finding;
- evidence/document/year diversity;
- generated actions;
- absence/presence of `Périmètre et baseline modifiés`;
- provider footer (`nvidia_nim · nvidia/nemotron-3-nano-30b-a3b`).
