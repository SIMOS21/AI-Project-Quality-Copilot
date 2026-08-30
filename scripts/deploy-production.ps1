<#
.SYNOPSIS
    Builds and starts the production-like Task 008 Docker stack.

.DESCRIPTION
    For a fresh deployment, run without extra switches.

    When an existing ai-project-quality-copilot_db_data volume is reused, the
    generated production PostgreSQL password must also be applied to the role
    stored inside that existing cluster. Use -PromoteExistingDatabase only
    after taking and verifying a backup. The password is sent to psql over
    stdin and is never printed.
#>
param(
    [string]$EnvFile = "deployment/production.env",
    [switch]$NoBuild,
    [switch]$PromoteExistingDatabase,
    [int]$TimeoutSeconds = 240
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
if (-not [System.IO.Path]::IsPathRooted($EnvFile)) { $EnvFile = Join-Path $RepoRoot $EnvFile }

function Read-EnvMap([string]$Path) {
    $map = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#') -or -not $trimmed.Contains('=')) { continue }
        $parts = $trimmed.Split('=', 2)
        $map[$parts[0].Trim()] = $parts[1].Trim()
    }
    return $map
}

function Invoke-Native([string]$Executable, [string[]]$Arguments, [string]$FailureMessage) {
    $output = & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw $FailureMessage }
    return $output
}

& "$PSScriptRoot\production-preflight.ps1" -EnvFile $EnvFile
if ($LASTEXITCODE -ne 0) { throw "Production preflight failed." }

$envMap = Read-EnvMap $EnvFile
$targetDbUser = [string]$envMap["POSTGRES_USER"]
$targetDbName = [string]$envMap["POSTGRES_DB"]
$targetDbPassword = [string]$envMap["POSTGRES_PASSWORD"]
if (-not $targetDbUser -or -not $targetDbName -or -not $targetDbPassword) {
    throw "Production PostgreSQL settings are incomplete."
}

$prefix = @(
    "compose", "--env-file", $EnvFile,
    "-f", "docker-compose.yml", "-f", "docker-compose.production.yml",
    "--profile", "security"
)

function Invoke-Compose([string[]]$Arguments) {
    $all = $prefix + $Arguments
    $output = & docker @all
    if ($LASTEXITCODE -ne 0) { throw "docker $($all -join ' ') failed with exit code $LASTEXITCODE" }
    return $output
}

function Wait-ServiceHealthy([string]$Service, [int]$Timeout) {
    $deadline = (Get-Date).AddSeconds($Timeout)
    $lastState = "missing"
    while ((Get-Date) -lt $deadline) {
        $id = (Invoke-Compose @("ps", "-q", $Service) | Select-Object -First 1)
        if ($id) {
            $running = (& docker inspect --format "{{.State.Running}}" $id).Trim()
            if ($LASTEXITCODE -ne 0) { throw "Could not inspect $Service container." }
            $health = (& docker inspect --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}" $id).Trim()
            if ($LASTEXITCODE -ne 0) { throw "Could not inspect $Service health." }
            $lastState = $health
            if ($running -eq "true" -and ($health -eq "healthy" -or $health -eq "none")) {
                return $id
            }
        }
        Start-Sleep -Seconds 3
    }
    throw "$Service did not become healthy within ${Timeout}s (last state: $lastState)."
}

# ---------------------------------------------------------------------------
# Existing database promotion
# ---------------------------------------------------------------------------
# Docker's official PostgreSQL image applies POSTGRES_PASSWORD only when the
# data directory is initialized. Reusing an existing db_data volume with a new
# production.env password would therefore make the backend unable to connect.
# Detect that situation before the full stack is recreated.
$dbVolumeName = "ai-project-quality-copilot_db_data"

# Capture docker output completely before filtering it in PowerShell.
# Filtering a native command through Select-Object -First can close the pipe
# early and produce a false non-zero docker exit code.
$dbVolumes = @(& docker volume ls -q)
$dockerVolumeExitCode = $LASTEXITCODE

if ($dockerVolumeExitCode -ne 0) {
    throw "Could not inspect Docker volumes (docker volume ls exit code $dockerVolumeExitCode)."
}

$existingDbVolume = (
    $dbVolumes |
    Where-Object { $_.Trim() -eq $dbVolumeName } |
    Select-Object -First 1
)

if ($existingDbVolume) {
    if (-not $PromoteExistingDatabase) {
        throw (
            "Existing PostgreSQL volume '$dbVolumeName' detected. " +
            "A newly generated POSTGRES_PASSWORD is not automatically applied to an initialized PostgreSQL cluster. " +
            "Take and verify a backup, then rerun: .\scripts\deploy-production.ps1 -PromoteExistingDatabase"
        )
    }

    Write-Host "Existing PostgreSQL data volume detected; promoting credentials in place." -ForegroundColor Yellow
    Write-Host "Stopping application writers before database credential synchronization..." -ForegroundColor Yellow
    # 'stop' is safe when a service is already stopped; do not remove volumes.
    Invoke-Compose @("stop", "backend", "agent-worker") | Out-Null

    # Recreate/start only the DB with the production environment. Existing
    # PGDATA is preserved; environment variables do not reinitialize it.
    Invoke-Compose @("up", "-d", "db") | Out-Null
    $dbId = Wait-ServiceHealthy "db" ([Math]::Min($TimeoutSeconds, 120))

    # Role/database changes are intentionally not supported automatically. If
    # either name differs from the initialized cluster, psql fails safely and
    # the operator must perform an explicit migration/restore instead.
    $safeRole = '"' + $targetDbUser.Replace('"', '""') + '"'
    $safePassword = "'" + $targetDbPassword.Replace("'", "''") + "'"
    $sql = "ALTER ROLE $safeRole WITH PASSWORD $safePassword;"
    $psqlArgs = @(
        "exec", "-i", $dbId,
        "psql", "-v", "ON_ERROR_STOP=1",
        "-U", $targetDbUser,
        "-d", $targetDbName
    )
    $null = ($sql | & docker @psqlArgs)
    if ($LASTEXITCODE -ne 0) {
        throw (
            "Could not synchronize the production PostgreSQL role password. " +
            "Confirm POSTGRES_USER/POSTGRES_DB match the existing cluster or restore from a verified backup."
        )
    }
    Write-Host "Existing PostgreSQL role password synchronized without exposing the secret." -ForegroundColor Green
}

if (-not $NoBuild) {
    Invoke-Compose @("build", "backend", "agent-worker", "frontend") | Out-Null
}
Invoke-Compose @("up", "-d", "--remove-orphans") | Out-Null

$required = @("db", "redis", "clamav", "backend", "agent-worker", "frontend")
foreach ($service in $required) {
    $null = Wait-ServiceHealthy $service $TimeoutSeconds
}

$cmdArgs = $prefix + @("exec", "-T", "backend", "sh", "-lc", "alembic heads 2>/dev/null")
$heads = (& docker @cmdArgs | Out-String).Trim()
if ($LASTEXITCODE -ne 0) { throw "alembic heads failed" }
$headIds = @([regex]::Matches($heads, "[0-9a-f]{12}") | ForEach-Object { $_.Value } | Select-Object -Unique)
if ($headIds.Count -ne 1) { throw "Expected exactly one Alembic head." }
$cmdArgs = $prefix + @("exec", "-T", "backend", "sh", "-lc", "alembic current 2>/dev/null")
$current = (& docker @cmdArgs | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $current -notmatch $headIds[0]) { throw "Database revision does not match Alembic head $($headIds[0])." }

# Production scanner must be reachable, not merely configured.
$scannerArgs = $prefix + @(
    "exec", "-T", "backend", "python", "-c",
    "import os,socket; s=socket.create_connection((os.environ['CLAMAV_HOST'],int(os.environ['CLAMAV_PORT'])),5); s.close(); print('clamav=tcp-ok')"
)
$scannerResult = (& docker @scannerArgs | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $scannerResult -notmatch "clamav=tcp-ok") {
    throw "ClamAV is required but the backend cannot reach the scanner."
}

# Fail fast if external AI credentials/routes are invalid. This deliberately
# performs one tiny request per provider and never prints API keys.
$providerSmokeCode = @'
from app.core.config import get_settings
from app.embeddings.factory import get_embedding_provider
from app.reranking.factory import get_reranker
from app.llm.factory import get_llm_provider
from app.llm.base import LLMMessage

s = get_settings()
embedding = get_embedding_provider(s)
vector = embedding.embed_query(["production provider connectivity check"])[0]
assert len(vector) == s.embedding_dimensions
reranker = get_reranker(s)
scores = reranker.score("quality project", ["quality project evidence", "unrelated text"] )
assert len(scores) == 2
llm = get_llm_provider(s)
completion = llm.complete([LLMMessage(role="user", content="Reply exactly OK.")])
assert completion.text.strip()
print("ai-providers=ok")
'@
# PowerShell on Windows can corrupt multiline python -c payloads passed through docker.exe.
# Encode the provider smoke source as Base64 and send a single ASCII bootstrap argument.
$providerBytes = [System.Text.Encoding]::UTF8.GetBytes($providerSmokeCode)
$providerEncoded = [Convert]::ToBase64String($providerBytes)
$providerBootstrap = "import base64; exec(compile(base64.b64decode('$providerEncoded'), '<provider-smoke>', 'exec'))"
$providerArgs = $prefix + @("exec", "-T", "backend", "python", "-c", $providerBootstrap)
$providerSmokeResult = (& docker @providerArgs | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $providerSmokeResult -notmatch "ai-providers=ok") {
    throw "External AI provider smoke test failed. Verify provider credentials, quotas, endpoints and network access."
}

$health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/ready" -TimeoutSec 15
if (-not $health.success -or [string]$health.data.release -ne "008") {
    throw "Backend readiness/release check failed after deployment."
}
$frontend = Invoke-WebRequest -Uri "http://localhost:3000/healthz" -UseBasicParsing -TimeoutSec 15
if ($frontend.StatusCode -ne 200 -or [string]$frontend.Headers["X-AQC-Release"] -ne "008") {
    throw "Frontend health/release check failed after deployment."
}

Write-Host "Task 008 deployment is healthy." -ForegroundColor Green
Write-Host "Alembic head: $($headIds[0])" -ForegroundColor Green
Write-Host "Next: run scripts/final-acceptance.ps1 -Production." -ForegroundColor Cyan
