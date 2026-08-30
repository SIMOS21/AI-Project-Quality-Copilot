# Task 007F — Professional Decision Workspace

## Base

Task 007E — RAG longitudinal reliability.

## Objective

Turn Search, Chat and Agents into three complementary production tools:

- Search: auditable evidence discovery, grouped by document instead of a raw chunk dump.
- Chat: professional grounded answers with explicit answer modes and a safe deterministic evidence brief when the provider explicitly reports insufficient evidence despite retrieved sources.
- Agents: user-configurable business missions producing findings and controlled actions.

## Main changes

### Agents

- Added a visible mission composer on `/projects/[projectId]/agents`.
- Added templates for longitudinal audit, risks/governance, delivery/budget and documentary compliance.
- Added a free-form objective field, validation and a direct launch flow.
- Improved mission history wording and navigation.
- Agent evidence retrieval now uses the real objective and professional evidence dimensions.
- Recommendations are selected from detected evidence themes instead of one generic action.

### Chat

- Added answer modes: direct, analysis, comparison and decision.
- Added professional multi-query evidence orchestration.
- Added explicit response contracts for conclusions, facts, gaps, impacts and recommendations.
- Added a safe deterministic evidence brief only when retrieval has sources and the provider explicitly returns the configured insufficient-evidence sentence.
- Unsupported or improperly cited provider claims remain rejected.

### Search

- Reworked the screen into an evidence workspace.
- Results can be grouped by document or inspected passage by passage.
- Added document filters, coverage years, query-plan visibility and compact previews.
- Raw scores are retained for audit while user-facing labels explain whether a match is strong, useful or exploratory.
- Long raw PDF chunks no longer dominate the default view.

## API and database

- No new route is required.
- No database migration is required.
- Existing chat message requests accept `answer_mode` with a default of `analysis`.
- Existing agent run requests continue to use the objective field.

## Validation performed in this environment

- Python compilation for backend application and tests: passed.
- Static review of modified API schemas and service call chains: passed.
- Alembic graph unchanged; expected head remains `d9e7f4a2b610`.
- ZIP integrity and SHA-256: generated and verified during packaging.

## Validation still required locally

- Docker build with the real npm registry.
- Frontend ESLint, TypeScript and Next.js production build.
- Backend Ruff, mypy and full pytest suite with PostgreSQL/pgvector.
- Functional validation with the PACC Casablanca document set.

## Important security boundary

The deterministic fallback never converts an unsupported LLM answer into a trusted answer. It is used only when the provider returns exactly the configured insufficient-evidence response while retrieval already contains auditable sources. All facts shown by that fallback are extracted from cited retrieved passages.
