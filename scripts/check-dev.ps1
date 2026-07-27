<#
.SYNOPSIS
    Checks that the local stack is up and healthy.

.DESCRIPTION
    Prints `docker compose ps`, calls the backend health endpoint, and
    checks that the frontend responds. Exits non-zero if any check
    fails.
#>

$ErrorActionPreference = "Continue"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$ExitCode = 0

Write-Host "== docker compose ps =="
docker compose ps
if ($LASTEXITCODE -ne 0) {
    Write-Host "docker compose ps failed." -ForegroundColor Red
    $ExitCode = 1
}

Write-Host "`n== Backend health (http://localhost:8000/api/v1/health) =="
try {
    $response = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/health" -UseBasicParsing -TimeoutSec 5
    if ($response.StatusCode -eq 200) {
        Write-Host "Backend healthy (HTTP $($response.StatusCode))." -ForegroundColor Green
    }
    else {
        Write-Host "Backend responded with HTTP $($response.StatusCode)." -ForegroundColor Red
        $ExitCode = 1
    }
}
catch {
    Write-Host "Backend health check failed: $($_.Exception.Message)" -ForegroundColor Red
    $ExitCode = 1
}

Write-Host "`n== Frontend (http://localhost:3000) =="
try {
    $response = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 5
    if ($response.StatusCode -eq 200) {
        Write-Host "Frontend responding (HTTP $($response.StatusCode))." -ForegroundColor Green
    }
    else {
        Write-Host "Frontend responded with HTTP $($response.StatusCode)." -ForegroundColor Red
        $ExitCode = 1
    }
}
catch {
    Write-Host "Frontend check failed: $($_.Exception.Message)" -ForegroundColor Red
    $ExitCode = 1
}

Write-Host ""
if ($ExitCode -eq 0) {
    Write-Host "All checks passed." -ForegroundColor Green
}
else {
    Write-Host "One or more checks failed. See details above." -ForegroundColor Red
}

exit $ExitCode
