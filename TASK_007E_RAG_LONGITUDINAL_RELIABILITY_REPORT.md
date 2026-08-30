# Task 007E — RAG reliability and longitudinal project analysis

## Objective

Task 007E addresses the gaps revealed by the real PACC Casablanca 2017–2026
validation pack:

- valid evidence existed but some enterprise-language searches returned no result;
- the Chat could stop at “insufficient evidence” despite retrieved sources;
- the Agent over-focused on one document instead of comparing several periods;
- the technical quality score could be misread as a business-project score;
- PDF table fragments were not consistently rendered on the Search page.

The task preserves the existing security, project isolation, human approval,
controlled execution and rollback architecture.

## Implemented changes

### 1. Deterministic query planning

A bounded, auditable query planner now:

- normalizes French and English project-quality vocabulary;
- detects complex and longitudinal requests;
- extracts year anchors;
- expands terms such as procurement, budget, delays, governance, climate,
  credit rating and restructuring;
- generates at most the configured number of query variants;
- never sends the query to an LLM for rewriting.

Primary file:

```text
backend/app/retrieval/query_planner.py
```

### 2. Multi-query hybrid retrieval

Vector and lexical retrieval now run across the planned variants. Results are:

- fused with weighted reciprocal-rank fusion;
- deduplicated by normalized content;
- diversified across documents;
- optionally reranked after the first fusion;
- returned with transparent query-plan metadata.

New response metadata includes:

```text
query_variants
expanded_terms
temporal_anchors
query_expansion_applied
diversity_applied
```

No API path was added. The existing project search response was extended in a
backward-compatible manner.

### 3. Complex Chat requests

For complex or temporal questions, Chat now:

- requests a larger evidence set and candidate pool;
- receives the same expanded and diversified retrieval plan;
- is instructed to separate initial targets, observed results, delays,
  cancellations, reallocations and restructurings;
- keeps strict citation validation;
- uses an auditable deterministic evidence digest only when sources exist and
  the provider still returns the exact insufficient-evidence message after
  citation repair.

Uncited, partially cited or fabricated provider output remains rejected.

### 4. Longitudinal Agent analysis

The quality Agent now searches the actual objective plus longitudinal project
vocabulary and uses a broader, diversified evidence set. Tool output records:

```text
query_variants
expanded_terms
temporal_anchors
documents_covered
diversity_applied
```

The synthesis prompt explicitly separates periods and status changes. Evidence
can trigger controlled proposals for:

- delayed-milestone recovery;
- missing governance ownership;
- baseline updates after restructuring;
- human validation of the longitudinal synthesis.

The Agent remains read-only until a human approves and separately confirms an
allowlisted effect.

### 5. Technical score versus business attention

The technical score remains unchanged and continues to measure pipeline health.
A separate deterministic `business_attention_signal` is stored in the existing
quality metrics JSON. It scans processed text for auditable categories:

```text
risk
delay
governance
restructuring
target_result
```

It is explicitly labelled as a heuristic review-priority signal, not a business
quality score, compliance decision or project success grade. No database
migration was required.

### 6. Frontend transparency

The Search page now:

- displays the executed variants, expanded terms and year anchors;
- shows document coverage and whether diversification changed the ranking;
- labels vector, lexical, relative RRF and reranking scores accurately;
- renders result content through the shared safe Markdown/table component.

The Overview and Quality pages now separate:

```text
Technical pipeline score
Business documentary attention signal
```

## Configuration

Added to the root and backend environment examples:

```env
RETRIEVAL_QUERY_EXPANSION_ENABLED=true
RETRIEVAL_QUERY_MAX_VARIANTS=6
RETRIEVAL_DIVERSITY_PER_DOCUMENT=2
RETRIEVAL_COMPLEX_TOP_K=12
RETRIEVAL_COMPLEX_CANDIDATE_K=80
```

## Migration and endpoints

- New migration: none
- Alembic head: `d9e7f4a2b610`
- New endpoint paths: none
- Existing Search and Chat response metadata: extended

## Automated validation performed

Backend tests were executed in isolated SQLite groups because a single full-suite
run exceeded the execution window. PostgreSQL-specific tests were excluded.

| Validation group | Result |
|---|---:|
| Query planner, Retrieval, Chat, Agents, Data Quality | 48 passed |
| Auth, Health, Projects, Documents, RBAC | 107 passed |
| Processing, embeddings, LLM, reranking, upload security, agent execution | 58 passed |
| Total validated non-PostgreSQL tests | 213 passed |
| Python syntax compilation | Passed |
| TypeScript/TSX syntax transpilation | 64 files passed |
| Alembic static head | `d9e7f4a2b610` |
| Docker Compose YAML and required services | Passed |

The test environment lacked the installed `pwdlib`, `redis` and PostgreSQL
runtime dependencies. Minimal compatibility modules were supplied from a
temporary directory only for the SQLite tests; they are not part of this project
or the deliverable.

## Validation still required on the target workstation

- Docker image build;
- PostgreSQL and pgvector integration tests;
- real Alembic migration check;
- Ruff and mypy;
- ESLint and complete TypeScript type checking;
- Next.js production build;
- npm audit;
- functional validation with the PACC Casablanca documents.

`npm ci` could not be completed in the packaging environment because its
internal npm mirror returned HTTP 404 for `yocto-queue@0.1.0`.
