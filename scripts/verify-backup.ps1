<#
.SYNOPSIS
    Verifies a Task 008 backup manifest and SHA-256 checksums without restoring it.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupDirectory
)

$ErrorActionPreference = "Stop"
$BackupDirectory = (Resolve-Path -LiteralPath $BackupDirectory).Path
$manifestPath = Join-Path $BackupDirectory "manifest.json"
if (-not (Test-Path -LiteralPath $manifestPath)) { throw "manifest.json not found." }

$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if ([string]$manifest.release -ne "008") { throw "Backup release is not 008." }

$dbFile = Join-Path $BackupDirectory ([string]$manifest.database)
$rawFile = Join-Path $BackupDirectory ([string]$manifest.raw_storage)
foreach ($path in @($dbFile, $rawFile)) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Backup file missing: $path" }
    if ((Get-Item -LiteralPath $path).Length -le 0) { throw "Backup file is empty: $path" }
}

$dbHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dbFile).Hash.ToLowerInvariant()
$rawHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $rawFile).Hash.ToLowerInvariant()
if ($dbHash -ne [string]$manifest.database_sha256) { throw "database.dump SHA-256 mismatch." }
if ($rawHash -ne [string]$manifest.raw_storage_sha256) { throw "raw-storage.tar.gz SHA-256 mismatch." }

Write-Host "Task 008 backup verification passed." -ForegroundColor Green
Write-Host "Database and raw storage SHA-256 checksums match the manifest." -ForegroundColor Green
