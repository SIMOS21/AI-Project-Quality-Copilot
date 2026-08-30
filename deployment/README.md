# Release 008 production deployment runbook

This directory contains the single-host production profile for **AI Project Quality
Copilot release 008**. The production profile is deliberately fail-closed: ClamAV
scanning is mandatory, Chat quotas and response-cache failures do not silently
bypass Redis, the asynchronous Agent worker is required, and only the validated
external AI stack is accepted.

## 1. Prepare configuration

```powershell
.\scripts\setup-production-env.ps1
notepad .\deployment\production.env
.\scripts\production-preflight.ps1
```

`setup-production-env.ps1` generates strong PostgreSQL/JWT secrets without
printing them. Replace all NVIDIA API-key placeholders in
`deployment/production.env` before deployment. Never commit that file.

The validated release 008 AI identity is:

```text
Embedding : nvidia_nim / nvidia/nemotron-3-embed-1b / 2048
Reranker  : nvidia_nim / nvidia/llama-nemotron-rerank-vl-1b-v2
LLM       : nvidia_nim / nvidia/nemotron-3-nano-30b-a3b
Fallback  : none
```

Production preflight also requires explicit CORS, mandatory ClamAV, enabled
quotas, fail-closed Redis behavior and non-placeholder credentials.

## 2. Fresh deployment

```powershell
.\scripts\deploy-production.ps1
```

The deployment script builds the application images, starts the merged Compose
security profile, waits for all required health checks, verifies the single
Alembic head, checks ClamAV connectivity, and performs a **minimal live request to
each external AI provider**. Invalid/expired provider credentials therefore fail
the deployment instead of surfacing later in Chat/Search.

## 3. Reusing an existing PostgreSQL volume

Do **not** run a production promotion against an existing database until a backup
has been created and verified. Docker's PostgreSQL image does not apply a new
`POSTGRES_PASSWORD` to an already-initialized volume automatically.

```powershell
.\scripts\backup-production.ps1
.\scripts\verify-backup.ps1 -BackupDirectory .\artifacts\backups\aqc-YYYYMMDD-HHMMSS
.\scripts\deploy-production.ps1 -PromoteExistingDatabase
```

`-PromoteExistingDatabase` synchronizes the configured PostgreSQL role password
in place without printing it. If the existing role/database names differ, the
operation fails safely; use an explicit migration/restore instead of forcing it.

Never use `docker compose down -v` when authoritative data must be preserved.

## 4. Final acceptance

After deployment:

```powershell
.\scripts\final-acceptance.ps1 -Production
```

For authenticated project checks:

```powershell
.\scripts\final-acceptance.ps1 `
  -Production `
  -ProjectId "<PROJECT_UUID>" `
  -Email "<ADMIN_OR_PROJECT_MANAGER_EMAIL>"
# Password is requested as a SecureString.
```

The acceptance runner checks merged Compose, service health, frontend/backend
release alignment, security headers, Alembic, pgvector, production hard gates,
ClamAV, external-provider connectivity, backend/worker provider identity, critical
OpenAPI routes and (when credentials are supplied) the main project workspaces.
It writes Markdown and JSON evidence under `artifacts/acceptance/`.

Use `-SkipProviderSmoke` only for an explicitly offline diagnostic. A production
release should not be declared accepted while that check is skipped.

## 5. Backup scope

Authoritative backup scope is:

- PostgreSQL data;
- raw document storage.

Redis is intentionally excluded because it contains transport/cache state rather
than authoritative project records. The Agent worker reconciles DB-authoritative
queued runs back into Redis after transport loss/restart.

## 6. Internet edge

This repository provides a hardened **single-host application stack**, not public
TLS termination. For Internet exposure, place frontend/API behind an
organization-managed HTTPS reverse proxy/load balancer, restrict direct host
ports with the host firewall, and configure HTTPS values for
`NEXT_PUBLIC_API_BASE_URL` and `CORS_ORIGINS`.
