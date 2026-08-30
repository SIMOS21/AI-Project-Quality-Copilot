# Release 008 — Final Stable Delivery

This archive is the clean delivery build of **AI Project Quality Copilot**.

## Important

- No live `.env`, production credential file, Git history, local database, cache, or hotfix backup is included.
- Start from `.env.example` for local configuration.
- For the production profile, generate the ignored environment with `scripts/setup-production-env.ps1` and provide valid NVIDIA credentials locally.
- When preserving an existing P172926 PostgreSQL/pgvector volume, do **not** run `docker compose down -v`.

## Final workstation verification

```powershell
.\scripts\production-preflight.ps1
.\scripts\deploy-production.ps1
.\scripts\final-acceptance.ps1 -Production
```

See `FINAL_STABILIZATION_REPORT.md`, `FINAL_VALIDATION_REPORT.md`, and `FINAL_VALIDATION_RESULTS.txt` for the validated source state and environment-dependent checks.

## Integrated analysis cycle

The project overview now exposes two orchestration modes while preserving every specialist page for audit and troubleshooting:

- **Analyse rapide**: document readiness → knowledge-base indexing → deterministic quality → technical validation.
- **Analyse complète**: the quick cycle plus controlled Agent analysis → RAG benchmark → professional report refresh → technical validation.

The orchestrator never imports, approves, executes, or closes corrective actions automatically. Agent recommendations remain behind the existing human validation workflow.

## Final user-facing terminology

Development task identifiers and build-oriented labels have been removed from the business UI. Internal release/version checks remain available to the application for compatibility control, but are no longer exposed as development vocabulary in the normal project workflow.
