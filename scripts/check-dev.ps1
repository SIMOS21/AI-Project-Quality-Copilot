<# Checks stack health and frontend/backend release alignment. #>
$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
$ExitCode = 0
$ExpectedRelease = if ($env:APP_RELEASE) { $env:APP_RELEASE } else { "007K.1" }
Write-Host "== docker compose ps =="
docker compose ps
if ($LASTEXITCODE -ne 0) { $ExitCode = 1 }
Write-Host "`n== Agent worker status =="
$workerStatus = docker compose ps agent-worker --format json 2>$null
if ($LASTEXITCODE -ne 0 -or -not $workerStatus) { Write-Host "Agent worker is not running." -ForegroundColor Red; $ExitCode = 1 }
else { Write-Host "Agent worker detected." -ForegroundColor Green }
Write-Host "`n== Backend health and release =="
try {
    $health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health" -TimeoutSec 8
    $backendRelease = [string]$health.data.release
    if (-not $health.success -or $health.data.database -ne "ok" -or $health.data.redis -ne "ok") { throw "Backend dependencies are not healthy." }
    Write-Host "Backend healthy. Release: $backendRelease" -ForegroundColor Green
    if ($backendRelease -ne $ExpectedRelease) { Write-Host "Backend release mismatch. Expected $ExpectedRelease, received $backendRelease." -ForegroundColor Red; $ExitCode = 1 }
} catch { Write-Host "Backend health check failed: $($_.Exception.Message)" -ForegroundColor Red; $ExitCode = 1 }
Write-Host "`n== Frontend health and release =="
try {
    $response = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 8
    $frontendRelease = [string]$response.Headers["X-AQC-Release"]
    if ($response.StatusCode -ne 200) { throw "Frontend returned HTTP $($response.StatusCode)." }
    Write-Host "Frontend responding. Release: $frontendRelease" -ForegroundColor Green
    if ($frontendRelease -ne $ExpectedRelease) { Write-Host "Frontend release mismatch. Expected $ExpectedRelease, received $frontendRelease." -ForegroundColor Red; $ExitCode = 1 }
} catch { Write-Host "Frontend check failed: $($_.Exception.Message)" -ForegroundColor Red; $ExitCode = 1 }
Write-Host ""
if ($ExitCode -eq 0) { Write-Host "All checks passed. Frontend and backend release: $ExpectedRelease" -ForegroundColor Green }
else { Write-Host "One or more checks failed. Re-run .\scripts\start-dev.ps1 -ForceRebuild" -ForegroundColor Red }
exit $ExitCode
