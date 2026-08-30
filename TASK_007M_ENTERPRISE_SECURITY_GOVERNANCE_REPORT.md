# Task 007M — Enterprise Security & Governance

## Scope

Task 007M adds security posture visibility, request identity, browser/API security headers and a safe mutation audit trail on top of Task 007L.

## Backend

- New model/table: `security_audit_events`.
- New Alembic revision: `b3c8d7e6f5a4` after `a9b7c6d5e4f3`.
- New governance API:
  - `GET /api/v1/projects/{project_id}/governance`
  - `GET /api/v1/projects/{project_id}/governance/audit`
- New middleware adds `X-Request-ID` and security headers.
- POST/PUT/PATCH/DELETE calls under `/api/v1` are audited without bodies or secrets.
- Audit writes are fail-open and cannot break the business request.

## Frontend

New project tab `Gouvernance` provides:

- security score;
- configured controls;
- external LLM/embedding indicators;
- RBAC capability matrix;
- recent project mutation audit trail.

## Security design

The release intentionally does not claim that a development Docker Compose environment is production-certified. External AI providers are surfaced as governance warnings so the deployment policy can decide whether project content may leave the platform.

## Release

Backend/frontend release marker: `007M`.
