<#
.SYNOPSIS
  Non-destructive base/runtime smoke test for AI Project Quality Copilot release 008.

.DESCRIPTION
  Verifies the five base Docker services, public and in-container health endpoints,
  PostgreSQL/pgvector, Redis, and the effective NVIDIA release configuration.
  Native command exit codes are checked explicitly. Secrets are never printed.

  For the production security profile (ClamAV, production hard gates and live
  external-provider connectivity), use:
    .\scripts\final-acceptance.ps1 -Production
#>
[CmdletBinding()]
param(
    [int]$HttpTimeoutSeconds = 15,
    [switch]$SkipProviderSmoke
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Step([string]$Label) {
    Write-Host "`n=== $Label ===" -ForegroundColor Cyan
}

function Invoke-NativeChecked(
    [string]$Executable,
    [string[]]$Arguments,
    [string]$FailureMessage
) {
    $output = & $Executable @Arguments 2>&1
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        $detail = ($output | Out-String).Trim()
        if ($detail) {
            throw "$FailureMessage (exit=$code): $detail"
        }
        throw "$FailureMessage (exit=$code)."
    }
    return $output
}

function Invoke-ComposeChecked([string[]]$Arguments) {
    return Invoke-NativeChecked "docker" (@("compose") + $Arguments) "docker compose $($Arguments -join ' ') failed"
}

function Invoke-ComposePythonChecked(
    [string]$Service,
    [string]$Code,
    [string]$FailureMessage
) {
    # Windows PowerShell 5.x can mangle multi-line strings passed through
    # docker.exe -> compose -> python -c. Encode the snippet as Base64 so the
    # native command receives a single-line argument with deterministic content.
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Code))
    $launcher = "import base64; exec(compile(base64.b64decode('$encoded'), '<aqc-smoke>', 'exec'))"
    return Invoke-ComposeChecked @("exec", "-T", $Service, "python", "-c", $launcher)
}

function Assert-ServiceHealthy([string]$Service) {
    $id = (Invoke-ComposeChecked @("ps", "-q", $Service) | Select-Object -First 1)
    if ([string]::IsNullOrWhiteSpace([string]$id)) {
        throw "$Service container is missing."
    }
    $running = (Invoke-NativeChecked "docker" @("inspect", "--format", "{{.State.Running}}", [string]$id) "Could not inspect $Service running state" | Out-String).Trim()
    $health = (Invoke-NativeChecked "docker" @("inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}", [string]$id) "Could not inspect $Service health" | Out-String).Trim()
    if ($running -ne "true") { throw "$Service is not running." }
    if ($health -ne "healthy") { throw "$Service health=$health (expected healthy)." }
    Write-Host "$Service=healthy" -ForegroundColor Green
}

Step "Docker Compose configuration"
Invoke-ComposeChecked @("config", "--quiet") | Out-Null
Write-Host "compose=valid" -ForegroundColor Green

Step "Docker services"
Invoke-ComposeChecked @("ps") | Out-Host
foreach ($service in @("db", "redis", "backend", "agent-worker", "frontend")) {
    Assert-ServiceHealthy $service
}

Step "Backend health"
$live = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/live" -TimeoutSec $HttpTimeoutSeconds
if (-not $live.success -or [string]$live.data.release -ne "008") {
    throw "Backend liveness/release check failed."
}
$ready = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/ready" -TimeoutSec $HttpTimeoutSeconds
if (-not $ready.success -or $ready.data.database -ne "ok" -or $ready.data.redis -ne "ok") {
    throw "Backend readiness dependency check failed."
}
Write-Host "backend release=008 database=ok redis=ok" -ForegroundColor Green

Step "Frontend health"
$frontend = Invoke-WebRequest -Uri "http://localhost:3000/healthz" -UseBasicParsing -TimeoutSec $HttpTimeoutSeconds
if ($frontend.StatusCode -ne 200 -or [string]$frontend.Headers["X-AQC-Release"] -ne "008") {
    throw "Frontend public health/release check failed."
}
$internalFrontend = (Invoke-ComposeChecked @(
    "exec", "-T", "frontend", "node", "-e",
    "fetch('http://127.0.0.1:3000/healthz').then(async r=>{if(!r.ok)process.exit(2);const d=await r.json();if(d.release!=='008')process.exit(3);console.log('frontend-internal=ok')}).catch(()=>process.exit(1))"
) | Out-String).Trim()
if ($internalFrontend -notmatch "frontend-internal=ok") {
    throw "Frontend container-internal health check failed."
}
Write-Host "frontend public/internal=ok release=008" -ForegroundColor Green

Step "Redis"
$redis = (Invoke-ComposeChecked @("exec", "-T", "redis", "redis-cli", "ping") | Out-String).Trim()
if ($redis -ne "PONG") { throw "Redis ping returned '$redis'." }
Write-Host "redis=PONG" -ForegroundColor Green

Step "PostgreSQL and pgvector"
$dbUser = (Invoke-ComposeChecked @("exec", "-T", "db", "printenv", "POSTGRES_USER") | Out-String).Trim()
$dbName = (Invoke-ComposeChecked @("exec", "-T", "db", "printenv", "POSTGRES_DB") | Out-String).Trim()
if (-not $dbUser -or -not $dbName) { throw "PostgreSQL container settings are unavailable." }
Invoke-ComposeChecked @("exec", "-T", "db", "pg_isready", "-U", $dbUser, "-d", $dbName) | Out-Host
$vectorVersion = (Invoke-ComposeChecked @("exec", "-T", "db", "psql", "-U", $dbUser, "-d", $dbName, "-tAc", "SELECT extversion FROM pg_extension WHERE extname='vector';") | Out-String).Trim()
if (-not $vectorVersion) { throw "pgvector extension is missing." }
Write-Host "pgvector=$vectorVersion" -ForegroundColor Green

Step "Backend / worker AI identity (no credentials)"
$identityCode = @'
from app.core.config import get_settings
s=get_settings()
assert str(s.app_release) == "008"
assert s.embedding_provider == "nvidia_nim"
assert s.embedding_model == "nvidia/nemotron-3-embed-1b"
assert s.embedding_dimensions == 2048
assert s.rerank_provider == "nvidia_nim"
assert s.rerank_model == "nvidia/llama-nemotron-rerank-vl-1b-v2"
assert s.llm_provider == "nvidia_nim"
assert s.llm_model == "nvidia/nemotron-3-nano-30b-a3b"
assert s.llm_max_output_tokens == 2800
assert s.llm_fallback_provider == "none"
print("|".join([
    str(s.app_release),
    s.embedding_provider, s.embedding_model, str(s.embedding_dimensions),
    s.rerank_provider, s.rerank_model,
    s.llm_provider, s.llm_model, str(s.llm_max_output_tokens),
    s.llm_fallback_provider,
]))
'@
$backendIdentity = (Invoke-ComposePythonChecked "backend" $identityCode "Backend AI identity check failed" | Out-String).Trim()
$workerIdentity = (Invoke-ComposePythonChecked "agent-worker" $identityCode "Agent-worker AI identity check failed" | Out-String).Trim()
if (-not $backendIdentity -or $backendIdentity -ne $workerIdentity) {
    throw "Backend/worker release/provider identities differ."
}
Write-Host "backend=worker $backendIdentity" -ForegroundColor Green

if (-not $SkipProviderSmoke) {
    Step "Live NVIDIA provider smoke (no credentials printed)"
    $providerSmokeCode = @'
from app.core.config import get_settings
from app.embeddings.factory import get_embedding_provider
from app.reranking.factory import get_reranker
from app.llm.factory import get_llm_provider
from app.llm.base import LLMMessage

s = get_settings()
embedding = get_embedding_provider(s)
vector = embedding.embed_query(["release provider connectivity check"])[0]
assert len(vector) == s.embedding_dimensions
reranker = get_reranker(s)
scores = reranker.score("project quality", ["project quality evidence", "unrelated passage"])
assert len(scores) == 2
llm = get_llm_provider(s)
completion = llm.complete([LLMMessage(role="user", content="Reply exactly OK.")])
assert completion.text.strip()
print("embedding=ok rerank=ok llm=ok")
'@
    $providerSmoke = (Invoke-ComposePythonChecked "backend" $providerSmokeCode "Live NVIDIA provider smoke failed" | Out-String).Trim()
    if ($providerSmoke -notmatch "embedding=ok rerank=ok llm=ok") {
        throw "Live NVIDIA provider smoke returned an incomplete result."
    }
    Write-Host "embedding=ok rerank=ok llm=ok" -ForegroundColor Green
} else {
    Write-Host "`nLive NVIDIA provider smoke skipped by -SkipProviderSmoke." -ForegroundColor Yellow
}

Write-Host "`nRelease 008 base runtime smoke checks PASSED." -ForegroundColor Green
Write-Host "For production security + authenticated project validation, run: .\scripts\final-acceptance.ps1 -Production" -ForegroundColor Cyan
