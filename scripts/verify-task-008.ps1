$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

Assert-Contains (Join-Path $root "backend/app/core/config.py") 'default="008"'
Assert-Contains (Join-Path $root "backend/app/core/config.py") "validate_production_security"
Assert-Contains (Join-Path $root "backend/app/core/config.py") "FILE_SECURITY_CLAMAV_MODE must be required"
Assert-Contains (Join-Path $root "backend/app/core/config.py") "AGENT_ASYNC_ENABLED must be true"
Assert-Contains (Join-Path $root "docker-compose.production.yml") "ENVIRONMENT: production"
Assert-Contains (Join-Path $root "docker-compose.production.yml") "CHAT_QUOTA_FAIL_OPEN"
Assert-Contains (Join-Path $root "deployment/production.env.example") "APP_RELEASE=008"
Assert-Contains (Join-Path $root "scripts/production-preflight.ps1") "Task 008 production preflight passed."
Assert-Contains (Join-Path $root "scripts/deploy-production.ps1") "Task 008 deployment is healthy."
Assert-Contains (Join-Path $root "scripts/backup-production.ps1") "database_sha256"
Assert-Contains (Join-Path $root "scripts/verify-backup.ps1") "Task 008 backup verification passed."
Assert-Contains (Join-Path $root ".gitignore") "deployment/production.env"
if (Test-Path -LiteralPath (Join-Path $root "deployment/production.env")) { throw "Real production.env must not be included in the release artifact." }

Write-Host "Task 008 production configuration, hard gates, deployment and backup markers are present." -ForegroundColor Green
