# Task 007M — Enterprise Security & Governance

Task 007M adds a presentation-ready governance layer without changing the existing RAG, Agent or corrective-action semantics.

## Controls

- JWT authentication with database revalidation of the active user.
- Server-side RBAC and project access masking.
- Argon2 password hashing and generic authentication failures.
- Secure ingestion posture including optional/required ClamAV mode visibility.
- Human-in-the-loop safeguards for Agent execution and corrective-action closure.
- Request IDs and security headers on API and frontend responses.
- Append-only audit events for API mutations.
- Safe audit policy: request bodies, JWTs, passwords, document content and IP addresses are never persisted.
- Provider egress indicators for LLM and embedding providers.

## Governance workspace

`/projects/{projectId}/governance` exposes:

- security posture score;
- active/warning controls;
- current access scope;
- AI provider egress status;
- RBAC matrix reflecting the current server-side access model;
- recent mutation audit trail.

## Audit semantics

Audit storage is deliberately fail-open: an audit persistence failure is logged but never changes the result of the business request. This avoids an observability subsystem causing a production outage.
