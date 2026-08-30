$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

Assert-Contains (Join-Path $root "backend/app/core/config.py") 'default="007M"'
Assert-Contains (Join-Path $root "backend/app/api/v1/governance.py") '/governance/audit'
Assert-Contains (Join-Path $root "backend/app/core/governance_middleware.py") 'X-Request-ID'
Assert-Contains (Join-Path $root "backend/app/models/governance.py") 'security_audit_events'
Assert-Contains (Join-Path $root "backend/migrations/versions/b3c8d7e6f5a4_add_security_governance_audit.py") 'down_revision: str | None = "a9b7c6d5e4f3"'
Assert-Contains (Join-Path $root "frontend/components/projects/project-header.tsx") 'Gouvernance'
Assert-Contains (Join-Path $root "frontend/app/(app)/projects/[projectId]/governance/page.tsx") 'Enterprise Security & Governance'
Assert-Contains (Join-Path $root "frontend/next.config.ts") 'X-Frame-Options'
Assert-Contains (Join-Path $root "scripts/setup-env.ps1") '"007M"'

$healthUrl = "http://localhost:8000/api/v1/health"
try {
    $health = Invoke-RestMethod -Uri $healthUrl -Method Get -TimeoutSec 10
    if ($health.data.release -ne "007M") {
        throw "Backend release mismatch. Expected 007M, got $($health.data.release)"
    }
}
catch {
    throw "Health/release verification failed: $($_.Exception.Message)"
}

$previous = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$alembicOutput = @(docker compose exec -T backend alembic current 2>&1) | ForEach-Object { "$_" }
$exitCode = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($exitCode -ne 0) {
    throw "Alembic current failed with exit code $exitCode"
}
if (($alembicOutput -join "`n") -notmatch "b3c8d7e6f5a4") {
    throw "Alembic current is not Task 007M head."
}

Write-Host "Task 007M security, governance, audit, migration and release are aligned." -ForegroundColor Green
