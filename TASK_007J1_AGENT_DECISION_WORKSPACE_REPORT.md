# Task 007J.1 — Agent Decision Workspace UX

## Objective

This patch keeps the Task 007J backend/API contract and asynchronous mission lifecycle, while redesigning the Agent run dossier into a compact decision workspace. It specifically addresses the long-page and weak information-hierarchy issues observed on the real PACC Casablanca mission output.

## Main changes

- Executive mission scorecard: findings, critical findings, actions, and source counts.
- Five focused workspace tabs: **Vue exécutive**, **Constats**, **Plan d’actions**, **Preuves**, and **Audit**.
- Executive overview with mission objective, sourced synthesis, confidence, duration, coverage, top risks, and top actions.
- Severity filtering for findings, with expand-all / collapse-all controls.
- Action cards prioritize owner, recommended due date, expected result, closure evidence, and risk if untreated.
- Detailed rationale, dependencies, lifecycle, and controlled execution are hidden behind progressive disclosure to reduce vertical noise.
- Dedicated evidence library grouped by finding, using the existing auditable evidence metadata and expandable source excerpts.
- Plan/tool trace and audit events moved into a dedicated Audit tab instead of occupying permanent screen space.
- The “new similar mission” composer is collapsed by default and opened on demand.
- Existing approve/reject/prepare execution/rollback flows remain available.
- Existing cancellation/retry lifecycle remains unchanged.
- Strict TypeScript fix for `MISSION_TEMPLATES[0]` under `noUncheckedIndexedAccess`.
- React polling dependency warning on the Agents list page removed.
- Added `scripts/verify-task-007j1.ps1` with ASCII-safe source checks.

## Compatibility

- No new database migration.
- No API contract change.
- Backend release remains Task 007J.
- The patch is intended to be applied on top of a working Task 007J repository.
- Existing PostgreSQL/pgvector data and Docker volumes are not touched.

## Validation performed in the build workspace

- Confirmed a single Alembic revision `e4c7b2a9d105` exists in the package.
- Confirmed strict TypeScript non-null markers are present for `MISSION_TEMPLATES[0]`.
- Confirmed the Agents polling hook uses a stable boolean dependency.
- Confirmed all 007J.1 workspace markers are present.
- TypeScript syntax parsing produced no TS1xxx parse diagnostics.
- A full npm dependency install/build could not be completed in the generation environment because npm registry access returned `EAI_AGAIN`; final `docker compose build frontend` must therefore be run in the target Windows/Docker environment.

## Recommended target validation

1. `docker compose build frontend`
2. `docker compose up -d`
3. `docker compose ps`
4. `./scripts/verify-task-007j1.ps1`
5. Open an existing completed Agent run and test all five tabs.
6. Test findings filters and expand/collapse.
7. Test approve/reject on a pending action.
8. Test evidence expansion.
9. Test “Nouvelle mission similaire”.
10. Confirm existing cancel/retry behavior still works on a new mission.
