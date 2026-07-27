<#
.SYNOPSIS
    Sets up environment files, validates the Compose configuration, and
    starts the full stack in the background.

.DESCRIPTION
    Runs setup-env.ps1, then `docker compose config` to validate syntax,
    then `docker compose up --build -d`, then prints `docker compose ps`.
    Exits with a non-zero code if any step fails.
#>

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Description,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )

    Write-Host "==> $Description"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed with exit code $LASTEXITCODE"
    }
}

try {
    & (Join-Path $PSScriptRoot "setup-env.ps1")

    Invoke-Checked -Description "Validating docker compose configuration" -Command {
        docker compose config | Out-Null
    }

    Invoke-Checked -Description "Building and starting the stack" -Command {
        docker compose up --build -d
    }

    Invoke-Checked -Description "Listing service status" -Command {
        docker compose ps
    }

    Write-Host "`nStack started. Run scripts\check-dev.ps1 to verify health, or scripts\stop-dev.ps1 to stop it."
}
catch {
    Write-Error $_
    exit 1
}
