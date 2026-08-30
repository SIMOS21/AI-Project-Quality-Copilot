<#
.SYNOPSIS
    Creates a consistent application backup: PostgreSQL + raw document storage.

.NOTES
    Redis is intentionally excluded because it contains cache/queue state, not
    authoritative project data.
#>
param(
    [string]$EnvFile = "deployment/production.env",
    [string]$OutputDirectory = "artifacts/backups"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
if (-not [System.IO.Path]::IsPathRooted($EnvFile)) { $EnvFile = Join-Path $RepoRoot $EnvFile }
if (-not (Test-Path -LiteralPath $EnvFile)) { throw "Production env file not found: $EnvFile" }
if (-not [System.IO.Path]::IsPathRooted($OutputDirectory)) { $OutputDirectory = Join-Path $RepoRoot $OutputDirectory }

$prefix = @(
    "compose", "--env-file", $EnvFile,
    "-f", "docker-compose.yml", "-f", "docker-compose.production.yml",
    "--profile", "security"
)
function Invoke-DockerExe([string[]]$Arguments) {
    & docker.exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "docker command failed: $($Arguments -join ' ')" }
}

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupDir = Join-Path $OutputDirectory "aqc-$timestamp"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

$cmdArgs = $prefix + @("ps", "-q", "db")
$dbId = (& docker.exe @cmdArgs | Select-Object -First 1)
$cmdArgs = $prefix + @("ps", "-q", "backend")
$backendId = (& docker.exe @cmdArgs | Select-Object -First 1)
if (-not $dbId -or -not $backendId) { throw "db/backend containers must be running before backup." }

$dbUser = (& docker.exe exec $dbId printenv POSTGRES_USER).Trim()
$dbName = (& docker.exe exec $dbId printenv POSTGRES_DB).Trim()
if (-not $dbUser -or -not $dbName) { throw "Could not resolve PostgreSQL container settings." }

$dbTmp = "/tmp/aqc-$timestamp.dump"
$rawTmp = "/tmp/aqc-raw-$timestamp.tar.gz"
Invoke-DockerExe @("exec", $dbId, "pg_dump", "-Fc", "-U", $dbUser, "-d", $dbName, "-f", $dbTmp)
Invoke-DockerExe @("cp", "${dbId}:${dbTmp}", (Join-Path $backupDir "database.dump"))
Invoke-DockerExe @("exec", $dbId, "rm", "-f", $dbTmp)

Invoke-DockerExe @("exec", $backendId, "tar", "-C", "/app/storage", "-czf", $rawTmp, "raw")
Invoke-DockerExe @("cp", "${backendId}:${rawTmp}", (Join-Path $backupDir "raw-storage.tar.gz"))
Invoke-DockerExe @("exec", $backendId, "rm", "-f", $rawTmp)

$dbFile = Join-Path $backupDir "database.dump"
$rawFile = Join-Path $backupDir "raw-storage.tar.gz"
if ((Get-Item $dbFile).Length -le 0 -or (Get-Item $rawFile).Length -le 0) { throw "Backup output is empty." }

$manifest = [ordered]@{
    release = "008"
    created_at = (Get-Date).ToString("o")
    database = "database.dump"
    raw_storage = "raw-storage.tar.gz"
    redis = "excluded-non-authoritative"
    database_sha256 = (Get-FileHash -Algorithm SHA256 $dbFile).Hash.ToLowerInvariant()
    raw_storage_sha256 = (Get-FileHash -Algorithm SHA256 $rawFile).Hash.ToLowerInvariant()
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $backupDir "manifest.json") -Encoding utf8
Write-Host "Production backup created: $backupDir" -ForegroundColor Green
Write-Host "PostgreSQL and raw storage checksums recorded in manifest.json." -ForegroundColor Green
