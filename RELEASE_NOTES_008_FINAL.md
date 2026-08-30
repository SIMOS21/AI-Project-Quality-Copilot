# Release 008 Production Final v2 — AI Project Quality Copilot

## What changed in this production re-audit

- Consolidated all Chat grounding, temporal semantics, completeness and professional PDF/DOCX export fixes.
- Preserved the hardened Agent evidence/confidence/corroboration pipeline.
- Fixed frontend container binding and Docker health (`0.0.0.0:3000` + internal `/healthz`).
- Fixed Admin/profile dropdown layering over dashboard content.
- Added actionable provider authentication/rate-limit/unavailable errors across Chat/Search/processing and Agent retrieval paths.
- Added live NVIDIA embedding + reranker + LLM smoke to the base release verifier so an invalid/expired key is detected before users open Chat.
- Reconciled `.env.example`, backend example and Docker Compose runtime knobs, including query-expansion/diversity settings and quota/cache defaults.
- Production now rejects drift from the release 008 validated NVIDIA provider/model/endpoints.
- Raised production Chat quota example/defaults to 120 requests/hour and 1,000,000 tokens/day while keeping fail-closed behavior.
- Updated Next.js runtime from 15.5.20 to the patched Maintenance LTS 15.5.21 and updated matching lockfile/SWC metadata.
- Added regression tests for production provider identity, endpoint safety, Compose/env parity and frontend health invariants.

- Fixed Agent finding publication for English World Bank / ISR evidence and retrieval `objective` → Agent `achievement` mapping.
- Fixed Agent grounding false positives on structural Markdown headings while preserving strict citation requirements for factual claims.
- Preserved the stable Chat path after removing experimental post-generation financial consistency guards; deterministic financial snapshot retrieval remains available in the professional evidence layer.

## Validation

- 345 backend tests passed; 3 PostgreSQL-specific tests are reserved for the target workstation.
- Python compilation passes.
- Single Alembic head: `b3c8d7e6f5a4`.
- Frontend TS/TSX syntax parse: 82 files, 0 parse errors.
- Docker Compose YAML parse passes for base and production override.
- No live API keys or private keys are included.

## Before declaring the deployment accepted

Use a valid, rotated NVIDIA credential only in an ignored `.env` / `deployment/production.env`, then run:

```powershell
.\scripts\verify-release-008-final.ps1
```

For the hardened production profile:

```powershell
.\scripts\production-preflight.ps1
.\scripts\deploy-production.ps1
.\scripts\final-acceptance.ps1 -Production
```

Do not use `docker compose down -v` when the existing P172926 database/document volumes must be preserved.

See `FINAL_VALIDATION_REPORT.md` and `deployment/README.md` for the complete procedure and remaining environment-dependent checks.
