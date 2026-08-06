<#
.SYNOPSIS
    Stops the Docker Compose stack.

.PARAMETER RemoveVolumes
    Also removes the named database and Redis volumes (full reset).
    This deletes all local PostgreSQL and Redis data.

.EXAMPLE
    .\stop-dev.ps1
.EXAMPLE
    .\stop-dev.ps1 -RemoveVolumes
#>

param(
    [switch]$RemoveVolumes
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

try {
    if ($RemoveVolumes) {
        Write-Host "Stopping stack and removing volumes (database and Redis data will be deleted)..."
        docker compose down -v
    }
    else {
        Write-Host "Stopping stack..."
        docker compose down
    }

    if ($LASTEXITCODE -ne 0) {
        throw "docker compose down failed with exit code $LASTEXITCODE"
    }

    Write-Host "Stack stopped."
}
catch {
    Write-Error $_
    exit 1
}
