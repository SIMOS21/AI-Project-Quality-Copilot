<#
.SYNOPSIS
    Validates and starts the full stack.
.PARAMETER ForceRebuild
    Rebuilds frontend and backend without Docker cache and force-recreates containers.
#>
[CmdletBinding()]
param([switch]$ForceRebuild)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
function Invoke-Checked {
    param([string]$Description,[scriptblock]$Command)
    Write-Host "==> $Description" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Description failed with exit code $LASTEXITCODE" }
}
try {
    & (Join-Path $PSScriptRoot "setup-env.ps1")
    Invoke-Checked "Validating docker compose configuration" { docker compose config --quiet }
    if ($ForceRebuild) {
        Invoke-Checked "Stopping old containers" { docker compose down --remove-orphans }
        Invoke-Checked "Rebuilding frontend, backend and Agent worker without cache" { docker compose build --no-cache backend agent-worker frontend }
        Invoke-Checked "Starting fresh containers" { docker compose up -d --force-recreate }
    } else {
        Invoke-Checked "Building and starting the stack" { docker compose up --build -d }
    }
    Invoke-Checked "Listing service status" { docker compose ps }
    Write-Host "`nStack started. Run scripts\check-dev.ps1 to verify health and release alignment."
} catch { Write-Error $_; exit 1 }
