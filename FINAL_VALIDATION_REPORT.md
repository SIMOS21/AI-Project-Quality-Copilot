# AI Project Quality Copilot — Release 008 Production Final v2

Date: 2026-08-27

## Objective

This pass re-audits the consolidated release 008 source as a production candidate rather than continuing the earlier incremental patches. The review covers the known runtime defects observed on the workstation, AI-provider failure handling, Chat/Agent grounding, configuration parity, Docker health, production hard gates, frontend dependency security, and the automated regression suite.

The package is intentionally secret-free. Live credentials must exist only in ignored local environment files.

## Corrections consolidated from the previous final build

### Chat / RAG

- Grounded generation pipeline retained and regression-tested: provider generation → citation validation → bounded repair → validator-feedback repair → deterministic sanitizer → business-semantic guard → section completeness → safe fallback.
- Citation ranges such as `[S2-S4]` / `[S2–S4]` are normalized before validation.
- Independent factual units must carry valid source citations; one cited sentence cannot implicitly validate unrelated claims.
- Unsupported factual units are removed rather than published.
- Delay semantics remain protected: `In Progress`, `Not Yet Due`, and a future target are not treated as delays without explicit evidence.
- Duplicate/near-duplicate findings in long answers are consolidated while preserving citations.
- Requested numbered sections are preserved; missing evidence is represented as an explicit information gap instead of invented content.
- Long-form answer budget remains `LLM_MAX_OUTPUT_TOKENS=2800`.
- Quota defaults were raised to a production-usable baseline: 120 requests/hour and 1,000,000 tokens/day; production remains fail-closed.
- Provider failures now surface safe, actionable error codes/messages instead of an opaque generic Chat/Search failure.

### AI provider availability / authentication

The workstation revealed a real failure mode: an invalid/expired NVIDIA credential returned HTTP 401 and previously surfaced only after the user opened Chat/Search. The release now includes multiple protections:

- granular embedding/reranker/LLM authentication, rate-limit, configuration, unavailable, and invalid-response errors;
- frontend user-facing provider error translations without exposing credentials or vendor response bodies;
- Agent retrieval failures are mapped to safe Agent-domain provider failures;
- `scripts/verify-release-008-final.ps1` now performs a minimal live embedding + reranker + LLM smoke by default (use `-SkipProviderSmoke` only for an explicit offline diagnostic);
- production deploy/acceptance scripts already fail before acceptance if live provider connectivity/credentials are invalid.

No API key is bundled in the release.

### Validated production AI identity

Release 008 production now fails closed if the configured production model/provider identity drifts away from the validated stack:

- Embeddings: `nvidia_nim` / `nvidia/nemotron-3-embed-1b` / 2048 dimensions
- Embedding endpoint: `https://integrate.api.nvidia.com/v1`
- Reranker: `nvidia_nim` / `nvidia/llama-nemotron-rerank-vl-1b-v2`
- Reranker endpoint: `https://ai.api.nvidia.com`
- LLM: `nvidia_nim` / `nvidia/nemotron-3-nano-30b-a3b`
- LLM endpoint: `https://integrate.api.nvidia.com/v1`
- Fallback provider: `none`

Development remains provider-neutral, but `ENVIRONMENT=production` rejects an unvalidated production provider/model/endpoint combination.

### Docker / environment consistency

- Root `.env.example`, `backend/.env.example`, Docker Compose and production examples were reconciled.
- Compose now forwards environment/debug/logging/CORS and the previously omitted retrieval query-expansion/diversity/complex-query knobs.
- Backend and worker inherit the same AI/runtime configuration.
- Quota/cache fail-open defaults are aligned.
- A regression test now checks that root example settings are actually wired into Compose and that root/backend AI examples remain consistent.

### Frontend runtime / health / UI layering

- Next standalone server is explicitly bound to `0.0.0.0:3000`.
- The Docker health probe targets `127.0.0.1:3000/healthz`, which now succeeds inside the container as well as through the published host port.
- The profile/Admin dropdown stacking defect is fixed: the desktop header remains positioned above dashboard content and the dropdown uses a higher z-index.
- Dedicated `/healthz` remains unauthenticated and release-aware.

### Frontend security maintenance

- Runtime Next.js was upgraded from `15.5.20` to the patched Maintenance LTS `15.5.21`.
- `package-lock.json`, `@next/env`, and platform SWC optional packages were updated to the matching 15.5.21 artifacts.
- A release regression test prevents accidental downgrade of the runtime Next.js version.

Vercel's July 2026 security release identifies 15.5.21 as the Maintenance LTS security update for the 15.5 line.

### Final Agent / Evaluation bootstrap stabilization

The final pass also fixes the production defect observed on the P172926 Agent workflow before Evaluation bootstrap:

- Agent grounding no longer treats Markdown section headings (for example `Constats documentés`, `Risques documentés`, `Limites`, `Recommandations`) as uncited factual claims.
- Narrow evidence-gap sentences can remain uncited only when they explicitly state that the sources do not establish a fact; factual claims still require `[Sx]`.
- The Agent evidence classifier is accent-insensitive and bilingual (French/English) for schedule, governance, finance, risk, scope-change and achievement evidence.
- Retrieval category `objective` is mapped to the Agent `achievement` taxonomy instead of being discarded.
- English World Bank / ISR financial and risk evidence is no longer collapsed into the non-publishable `documentation` bucket.
- Regression tests cover promotion of real financial evidence into persisted Agent findings, allowing evidence-anchored Evaluation cases to be bootstrapped from completed missions.

### Documents / Search / Quality / Acceptance / Reporting

The consolidated release keeps the previously validated fixes:

- document classification can be corrected after import without mutating historical file content/checksum;
- KB version increments only when classification really changes, invalidating stale knowledge-base-derived state;
- Search warns when only low-credibility candidates are available;
- quality alerts expose measurement/threshold/window context where available;
- unassessed business dimensions render as `— / Non évalué`, not misleading `0/100`;
- Acceptance encoding/mojibake issues are repaired;
- Chat PDF/DOCX exports render structured Markdown content and a verified-sources appendix.

### Production deployment hardening

- `production-preflight.ps1` now enforces the exact validated NVIDIA provider/model/endpoints for release 008.
- production continues to require explicit trusted CORS, strong JWT/database credentials, mandatory ClamAV, enabled quotas, fail-closed Redis behavior, async Agent worker and no unvalidated LLM fallback;
- existing PostgreSQL volume promotion remains guarded and requires backup/verification before credential synchronization;
- deployment performs ClamAV connectivity, Alembic head/current, provider smoke and frontend/backend health checks before reporting success.

## Automated validation completed in the sandbox

| Check | Result |
|---|---|
| Backend pytest excluding PostgreSQL-only integration marker | **PASS — 345 passed, 3 deselected** |
| Chat grounding / semantic / export regressions | PASS |
| Agent evidence confidence / lifecycle / provider-failure regressions | PASS |
| Auth / RBAC / projects / documents / processing | PASS |
| Retrieval / query planner / evidence analysis | PASS |
| Embedding / reranker / LLM adapter unit tests | PASS |
| Quality / evaluation / governance / actions / reporting / acceptance | PASS |
| Production configuration hard-gate tests | PASS |
| Cross-file release configuration regression tests | PASS |
| Python `compileall` — app/tests/migrations | PASS |
| Alembic graph | PASS — single head `b3c8d7e6f5a4` |
| FastAPI import and critical route registration | PASS |
| Docker Compose + production override YAML parse | PASS |
| Frontend TypeScript/TSX syntax parser | PASS — 82 files, 0 parse errors |
| Active source secret pattern scan | PASS — no live NVIDIA/OpenAI/private-key material |
| Active source encoding scan | PASS; legacy verification scripts only contain mojibake strings as detection patterns |
| Next runtime security version invariant | PASS — 15.5.21 |

## Checks that still require the target workstation

The sandbox has no Docker daemon, no PostgreSQL service, no npm registry access and no user's NVIDIA credential. Therefore these checks are deliberately **not** reported as passed here:

1. Docker image build with `npm ci` / `pip install` from the external registries;
2. container health for db/redis/backend/agent-worker/frontend/ClamAV;
3. the 3 PostgreSQL-specific integration/concurrency tests;
4. live NVIDIA embedding/rerank/LLM requests using the user's valid credential;
5. full frontend `npm run lint`, `npm run type-check`, `npm run build`, and `npm audit` on the target network;
6. authenticated end-to-end checks against the user's retained P172926 database/volumes.

These are environment-dependent acceptance checks, not source checks.

## Mandatory workstation acceptance sequence

### Base stack / existing local data

Do **not** remove Docker volumes when preserving P172926.

```powershell
docker compose up -d --build

docker compose ps

.\scripts\verify-release-008-final.ps1
```

The last script now includes live NVIDIA provider smoke. If the NVIDIA key is invalid/expired, it must fail here before a user discovers the problem through Chat.

### Full production profile

Create the ignored production environment and replace NVIDIA placeholders with valid keys:

```powershell
.\scripts\setup-production-env.ps1
notepad .\deployment\production.env
.\scripts\production-preflight.ps1
```

For a fresh production deployment:

```powershell
.\scripts\deploy-production.ps1
.\scripts\final-acceptance.ps1 -Production
```

For reuse of an existing authoritative database volume, create and verify a backup before using the documented `-PromoteExistingDatabase` path.

### Authenticated P172926 functional acceptance

Run the acceptance script with project/admin credentials, then visually exercise:

- 8 documents and existing indexed knowledge base;
- Quality;
- Search provenance and weak-evidence state;
- Chat sourced answer + anti-hallucination + long-form completeness;
- Chat PDF and Word exports;
- Agent non-regression, evidence/confidence and mission lifecycle;
- corrective Actions approval/rejection/audit;
- Evaluation/Benchmark;
- Governance;
- Reports;
- Acceptance/Readiness.

No reindex is required when the database is already migrated to release 008 and its 2048-dimensional NVIDIA knowledge base is complete. Upgrading a legacy 1024-dimensional database requires migration `c4f1a8e9d203` followed by a full reindex.

## Residual architectural limitations (not hidden as bugs)

- Live external AI availability, quotas and credentials remain external dependencies; the release detects them early but cannot make an invalid vendor credential valid.
- JWT is currently held by the browser client rather than an HttpOnly session-cookie architecture. RBAC/JWT checks are enforced server-side, but an HttpOnly/BFF session design would be a future defense-in-depth improvement.
- The repository intentionally does not include a destructive automatic production restore script; backup artifacts are checksummed and restoration/promotion is operator-controlled.
- Internet-facing TLS termination is expected to be provided by an organization-managed reverse proxy/load balancer, as documented in `deployment/README.md`.

## Conclusion

All reproducible source/runtime defects found in this review were corrected in the v2 production candidate, and the complete non-PostgreSQL backend regression suite passes. The source is clean and configuration drift is now guarded by tests and production preflight checks. Final production acceptance still requires the explicit workstation checks above because Docker/PostgreSQL/npm/NVIDIA are external to this sandbox.
