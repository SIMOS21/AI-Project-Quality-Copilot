$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

Assert-Contains (Join-Path $root "backend/app/api/v1/acceptance.py") "/projects/{project_id}/acceptance/readiness"
Assert-Contains (Join-Path $root "backend/app/services/acceptance_service.py") "agent_worker"
Assert-Contains (Join-Path $root "backend/app/workers/agent_worker.py") "_publish_worker_heartbeat"
Assert-Contains (Join-Path $root "backend/app/api/v1/health.py") "/health/live"
Assert-Contains (Join-Path $root "backend/app/api/v1/health.py") "/health/ready"
Assert-Contains (Join-Path $root "backend/app/main.py") "INTERNAL_SERVER_ERROR"
Assert-Contains (Join-Path $root "frontend/app/(app)/projects/[projectId]/acceptance/page.tsx") "Enterprise Acceptance & Hardening"
Assert-Contains (Join-Path $root "frontend/components/projects/project-header.tsx") 'label: "Validation"'
Assert-Contains (Join-Path $root "backend/app/core/config.py") 'default="007O"'
Assert-Contains (Join-Path $root "scripts/setup-env.ps1") '"007O"'

$health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/ready" -TimeoutSec 10
if (-not $health.success -or $health.data.release -ne "007O") {
    throw "Backend readiness/release mismatch."
}

$live = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/live" -TimeoutSec 10
if (-not $live.success -or $live.data.status -ne "ok") {
    throw "Backend liveness failed."
}

$frontend = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 10
if ($frontend.StatusCode -ne 200) {
    throw "Frontend is not responding with HTTP 200."
}
if ([string]$frontend.Headers["X-AQC-Release"] -ne "007O") {
    throw "Frontend release mismatch."
}

$openapi = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -TimeoutSec 10
$paths = @($openapi.paths.PSObject.Properties.Name)
if ($paths -notcontains "/api/v1/projects/{project_id}/acceptance/readiness") {
    throw "Acceptance route is not present in deployed OpenAPI."
}

Write-Host "Task 007O acceptance, hardening, heartbeat and deployed release are aligned." -ForegroundColor Green
