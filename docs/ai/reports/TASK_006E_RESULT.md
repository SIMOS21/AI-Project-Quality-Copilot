# Task 006E Result

## Status

Implemented and validated with deterministic extraction/chunk regression checks.
Local Docker, the complete pytest suite, Ruff, mypy, `npm ci`, ESLint, the full
Next.js type-check, and the production build still need confirmation on the
user's machine.

## Objective

Improve the quality of evidence entering hybrid retrieval and grounded RAG before
introducing controlled agents. The task targets the issues observed during the
NOVA CRM 360 test:

- PDF lines rendered as one word or fragment per line;
- chunks beginning in the middle of a sentence or word;
- flattened tables that were difficult to inspect;
- repeated headers and footers polluting retrieval;
- weak section provenance;
- no reproducible extraction/page-citation benchmark.

## Extraction improvements

### Layout-aware PDF processing

`backend/app/processing/extractors/pdf.py` now:

- extracts ordered text blocks instead of one page-sized string;
- reflows visual line wraps into readable paragraphs;
- detects PDF tables with PyMuPDF and represents them as Markdown tables;
- excludes text blocks overlapping detected tables to avoid duplicate evidence;
- infers headings from relative font size and keeps them as `section_title`;
- removes common running headers and footers near page edges;
- preserves page number, bounding box, block/table index and layout strategy;
- reports table, text-block and skipped-running-text counts.

No OCR was added. Scanned image-only PDFs remain outside this task.

### Text normalization

`backend/app/processing/normalization.py` adds deterministic PDF-style reflow:

- Unicode and control-character cleanup;
- visual line joining;
- lowercase continuation dehyphenation;
- preservation of headings, blank paragraphs and list items.

### Semantic chunking v2

`backend/app/processing/chunking.py` now:

- splits on paragraphs and sentence boundaries;
- keeps table and spreadsheet rows line-oriented;
- packs complete semantic segments up to the configured character limit;
- applies overlap using complete segments;
- avoids ordinary mid-word starts;
- records `chunking_strategy=semantic-v2`, segment count and overlap metadata.

## Search UI

`frontend/app/(app)/projects/[projectId]/search/page.tsx` now normalizes visual
line breaks for display, wraps long content safely and constrains long passages
with an internal scroll area.

## Evaluation fixture

Added:

```text
docs/ai/fixtures/Dossier_Projet_NOVA_CRM_Atlas_Distribution.pdf
docs/ai/fixtures/PLAN_DE_TEST_NOVA_CRM_360.md
docs/ai/evaluation/NOVA_CRM_GOLDEN.json
scripts/evaluate-document-intelligence.py
```

The deterministic benchmark validates expected page provenance for:

- incident `I-021`;
- change request `CR-14`;
- budget totals;
- the production date;
- critical risk `R-04`;
- the Quality Manager evidence.

## Commands executed

```text
python -m compileall -q app tests
python direct document-intelligence assertions
python scripts/evaluate-document-intelligence.py \
  --json-output docs/ai/evaluation/NOVA_CRM_EVALUATION_RESULT.json
TypeScript transpile check for the modified TSX page
line-length inspection for modified Python files
```

## Validation results

```text
Python compilation                         PASS
Direct normalization/chunk/PDF assertions PASS
NOVA CRM golden provenance evaluation     PASS — 6/6
Expected PDF page count                    PASS — 8/8
Layout extraction                          70 units
Semantic-v2 chunks                         70 chunks
Detected PDF tables                        22
Removed running headers/footers             8
Modified TSX transpilation                 PASS
Changed Python lines over 100 chars          0
```

The evaluation result is stored in:

```text
docs/ai/evaluation/NOVA_CRM_EVALUATION_RESULT.json
```

## Full checks not executed in this environment

The complete backend test suite could not be run because the runtime did not
contain all project dependencies (`pwdlib`, `psycopg`, Redis client) and external
package installation was unavailable. Docker was not used here. The frontend
package installation and complete Next.js build were also not executed.

Run locally:

```powershell
docker compose up -d --build
docker compose exec backend alembic upgrade head
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\scripts\test-all.ps1 `
  -SkipDocker
```

Task 006E introduces no database migration.

## Reprocessing requirement

Existing documents retain their old chunks until they are processed again.
For each validation document:

```text
Documents → Reprocess
Treatments → Reindex embeddings
```

Reprocessing increments the project knowledge-base version, which invalidates
stale embedding/cache namespaces through the existing architecture.

## Known limitations

- no OCR for scanned or image-only PDFs;
- complex merged-cell tables may still require a specialized layout engine;
- heading inference is heuristic;
- very long unbroken tokens may still require deterministic hard slicing;
- the benchmark evaluates extraction and page provenance, not LLM answer quality;
- multilingual PDF typography may require additional fixture coverage.

## Recommended next task

**Task 007A — Controlled Quality Analysis Agent**:

- read-only agent planner;
- explicit tool allow-list;
- project-scoped retrieval, quality and document tools;
- deterministic approval gates;
- action proposal rather than autonomous database mutation;
- complete audit trail and agent-run UI.
