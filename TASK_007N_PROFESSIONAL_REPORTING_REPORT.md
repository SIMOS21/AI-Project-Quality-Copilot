# Task 007N — Professional Reporting

## Objective

Task 007N turns the persisted project intelligence into a deterministic, presentation-ready decision dossier. Reporting does not invoke a new LLM call: the preview and every export are generated from the same server-side snapshot so PDF, Word and JSON remain aligned.

## Backend

New API routes:

- `GET /api/v1/projects/{project_id}/reports/preview`
- `GET /api/v1/projects/{project_id}/reports/export/pdf`
- `GET /api/v1/projects/{project_id}/reports/export/docx`
- `GET /api/v1/projects/{project_id}/reports/export/json`

New modules:

- `app/schemas/reporting.py`
- `app/services/reporting_service.py`
- `app/api/v1/reporting.py`

The report consolidates:

- project identity and knowledge-base version;
- document processing/security coverage;
- Decision Readiness and quality dimensions;
- latest completed Agent findings and evidence source labels;
- corrective-action dashboard and priority actions;
- latest completed Retrieval/LLM benchmark and recommended strategy;
- governance/security posture;
- explicit limitations and methodology.

### Export design

- PDF is generated locally with PyMuPDF already present in the backend dependencies.
- DOCX is generated with `python-docx`, also already present.
- JSON exposes the exact structured snapshot used by both formatted exports.
- Filenames are ASCII-safe to avoid HTTP header encoding problems.
- Empty projects remain reportable: optional Agent, benchmark or action data results in explicit limitations instead of a server error.

## Frontend

New project tab: **Rapports**.

The page provides:

- executive summary;
- Decision Readiness / technical / documentary / business scores;
- document and security coverage;
- quality dimensions with evidence counts;
- priority Agent findings;
- corrective-action summary;
- Retrieval/LLM benchmark table;
- visible snapshot limitations;
- one-click PDF, Word and JSON export.

## Database

Task 007N adds no table and no Alembic revision. The database head intentionally remains:

`b3c8d7e6f5a4` (Task 007M)

This reduces deployment risk because reporting is an on-demand read-only projection of existing persisted data.

## Validation completed during implementation

- Python compilation: passed.
- Reporting service smoke test on an empty SQLite project: passed.
- PDF generation: valid `%PDF` payload; report text extracted successfully.
- DOCX generation: valid Office ZIP payload; document XML contains the expected report sections.
- JSON generation: valid structured snapshot.
- OpenAPI reporting routes: present.
- Backend non-PostgreSQL regression suite: `245 passed, 3 deselected` in the implementation environment. Test-only stubs were used only because the execution sandbox did not contain `pwdlib`/`redis`; production source code was not altered for those stubs.
- TypeScript/TSX parse pass across the frontend sources.
- Mojibake scan on frontend sources: clean.

Runtime Docker/Next production build remains part of the final integrated acceptance campaign requested before the supervisor presentation.

## Release

Backend/frontend runtime release marker: `007N`.
