[CmdletBinding()]
param(
    [string]$ProjectId = "",
    [string]$Email = "",
    [SecureString]$Password,
    [string]$ExpectedRelease = "",
    [string]$ExpectedAlembicHead = "",
    [switch]$RunFullSuite,
    [switch]$Production,
    [switch]$SkipProviderSmoke,
    [string]$EnvFile = "deployment/production.env",
    [string]$OutputDirectory = "artifacts\acceptance"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$resolvedRelease = $ExpectedRelease
$resolvedAlembicHead = $ExpectedAlembicHead
$results = [System.Collections.Generic.List[object]]::new()

if ($Production) {
    if (-not [System.IO.Path]::IsPathRooted($EnvFile)) {
        $EnvFile = Join-Path $root $EnvFile
    }
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        throw "Production env file not found: $EnvFile"
    }
    $composePrefix = @(
        "compose", "--env-file", $EnvFile,
        "-f", "docker-compose.yml", "-f", "docker-compose.production.yml",
        "--profile", "security"
    )
} else {
    $composePrefix = @("compose")
}

function Invoke-Compose([string[]]$Arguments) {
    $all = $composePrefix + $Arguments
    $output = & docker @all
    if ($LASTEXITCODE -ne 0) {
        throw "docker $($all -join ' ') failed with exit code $LASTEXITCODE"
    }
    return $output
}

function Invoke-ContainerPython(
    [string]$Service,
    [string]$Code
) {
    # PowerShell on Windows can corrupt multiline python -c payloads and
    # embedded quotes when passing them through docker.exe. Encode the
    # source first so docker receives a single safe ASCII argument.
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Code)
    $encoded = [Convert]::ToBase64String($bytes)
    $bootstrap = "import base64; exec(compile(base64.b64decode('$encoded'), '<acceptance>', 'exec'))"
    return Invoke-Compose @(
        "exec", "-T", $Service,
        "python", "-c", $bootstrap
    )
}

function Add-Result([string]$Name, [string]$Status, [string]$Detail) {
    $results.Add([pscustomobject]@{
        name = $Name
        status = $Status
        detail = $Detail
    }) | Out-Null
    $color = if ($Status -eq "PASS") { "Green" } elseif ($Status -eq "WARN") { "Yellow" } else { "Red" }
    Write-Host ("[{0}] {1} - {2}" -f $Status, $Name, $Detail) -ForegroundColor $color
}

function Invoke-Check([string]$Name, [scriptblock]$Body) {
    try {
        $detail = & $Body
        Add-Result $Name "PASS" ([string]$detail)
    } catch {
        Add-Result $Name "FAIL" $_.Exception.Message
    }
}

New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

Invoke-Check "docker-compose-config" {
    Invoke-Compose @("config", "--quiet") | Out-Null
    if ($Production) { "valid production merged compose" } else { "valid base compose" }
}

Invoke-Check "docker-services" {
    $required = @("db", "redis", "backend", "agent-worker", "frontend")
    if ($Production) { $required += "clamav" }
    foreach ($service in $required) {
        $id = (Invoke-Compose @("ps", "-q", $service) | Select-Object -First 1)
        if ([string]::IsNullOrWhiteSpace($id)) { throw "$service container missing" }
        $running = (docker inspect --format "{{.State.Running}}" $id).Trim()
        if ($LASTEXITCODE -ne 0) { throw "could not inspect $service" }
        if ($running -ne "true") { throw "$service is not running" }
        $health = (docker inspect --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}" $id).Trim()
        if ($LASTEXITCODE -ne 0) { throw "could not inspect $service health" }
        if ($health -ne "healthy" -and $health -ne "none") { throw "$service health=$health" }
    }
    "all required services running"
}

Invoke-Check "backend-liveness" {
    $response = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/live" -TimeoutSec 10
    if (-not $response.success) { throw "liveness failed" }
    if ($resolvedRelease -and $response.data.release -ne $resolvedRelease) {
        throw "expected release $resolvedRelease received $($response.data.release)"
    }
    $script:resolvedRelease = [string]$response.data.release
    "release=$($response.data.release)"
}

Invoke-Check "backend-readiness" {
    $response = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health/ready" -TimeoutSec 10
    if (-not $response.success -or $response.data.database -ne "ok" -or $response.data.redis -ne "ok") {
        throw "dependency readiness failed"
    }
    "database=ok redis=ok"
}

Invoke-Check "frontend-health-release" {
    $response = Invoke-WebRequest -Uri "http://localhost:3000/healthz" -UseBasicParsing -TimeoutSec 10
    if ($response.StatusCode -ne 200) { throw "HTTP $($response.StatusCode)" }
    $release = [string]$response.Headers["X-AQC-Release"]
    if (-not $resolvedRelease) { throw "backend release was not resolved" }
    if ($release -ne $resolvedRelease) { throw "backend=$resolvedRelease frontend=$release" }
    "release=$release"
}

Invoke-Check "security-headers" {
    $response = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/health/live" -UseBasicParsing -TimeoutSec 10
    foreach ($header in @("X-Request-ID", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy")) {
        if (-not $response.Headers[$header]) { throw "missing $header" }
    }
    "required API headers present"
}

Invoke-Check "alembic-head" {
    $headsText = (Invoke-Compose @("exec", "-T", "backend", "sh", "-lc", "alembic heads 2>/dev/null") | Out-String).Trim()
    $headRevisions = @([regex]::Matches($headsText, "[0-9a-f]{12}") | ForEach-Object { $_.Value } | Select-Object -Unique)
    if ($headRevisions.Count -ne 1) { throw "expected one Alembic head; received $($headRevisions.Count)" }
    $actualHead = [string]$headRevisions[0]
    if ($resolvedAlembicHead -and $actualHead -ne $resolvedAlembicHead) {
        throw "expected head $resolvedAlembicHead; source head is $actualHead"
    }
    $script:resolvedAlembicHead = $actualHead
    $current = (Invoke-Compose @("exec", "-T", "backend", "sh", "-lc", "alembic current 2>/dev/null") | Out-String).Trim()
    if ($current -notmatch $actualHead) { throw "database current revision does not match head $actualHead" }
    $current
}

Invoke-Check "pgvector" {
    $dbUser = (Invoke-Compose @("exec", "-T", "db", "printenv", "POSTGRES_USER") | Out-String).Trim()
    $dbName = (Invoke-Compose @("exec", "-T", "db", "printenv", "POSTGRES_DB") | Out-String).Trim()
    if (-not $dbUser -or -not $dbName) { throw "PostgreSQL settings unavailable" }
    $version = (Invoke-Compose @("exec", "-T", "db", "psql", "-U", $dbUser, "-d", $dbName, "-tAc", "SELECT extversion FROM pg_extension WHERE extname='vector';") | Out-String).Trim()
    if ([string]::IsNullOrWhiteSpace($version)) { throw "pgvector extension missing" }
    "vector=$version"
}

if ($Production) {
    Invoke-Check "production-runtime-hard-gates" {
        $code = @'
from app.core.config import get_settings
s=get_settings()
assert s.environment.strip().lower() == "production"
assert s.debug is False
assert s.file_security_scan_enabled is True
assert s.file_security_clamav_mode == "required"
assert s.chat_quota_enabled is True
assert s.chat_quota_fail_open is False
assert s.chat_semantic_cache_fail_open is False
assert s.agent_async_enabled is True
print("production-hard-gates=ok")
'@
        $result = (Invoke-ContainerPython "backend" $code | Out-String).Trim()
        if ($result -notmatch "production-hard-gates=ok") { throw "runtime production hard gates are not active" }
        $result
    }

    Invoke-Check "clamav-connectivity" {
        $code = "import os,socket; s=socket.create_connection((os.environ['CLAMAV_HOST'],int(os.environ['CLAMAV_PORT'])),5); s.close(); print('clamav=tcp-ok')"
        $result = (Invoke-ContainerPython "backend" $code | Out-String).Trim()
        if ($result -notmatch "clamav=tcp-ok") { throw "backend cannot reach ClamAV" }
        $result
    }

    if (-not $SkipProviderSmoke) {
        Invoke-Check "external-ai-provider-smoke" {
            $code = @'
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
print("embedding=ok rerank=ok llm=ok")
'@
            $result = (Invoke-ContainerPython "backend" $code | Out-String).Trim()
            if ($result -notmatch "embedding=ok rerank=ok llm=ok") { throw "provider smoke result incomplete" }
            $result
        }
    } else {
        Add-Result "external-ai-provider-smoke" "WARN" "Skipped by -SkipProviderSmoke."
    }
}

Invoke-Check "provider-identity-consistency" {
    $code = @'
from app.core.config import get_settings
s=get_settings()
print("|".join([
    str(s.app_release),
    str(s.embedding_provider), str(s.embedding_model), str(s.embedding_dimensions),
    str(s.rerank_provider), str(s.rerank_model),
    str(s.llm_provider), str(s.llm_model), str(s.llm_max_output_tokens),
    str(s.llm_fallback_provider),
]))
'@
    $backendIdentity = (Invoke-ContainerPython "backend" $code | Out-String).Trim()
    $workerIdentity = (Invoke-ContainerPython "agent-worker" $code | Out-String).Trim()
    if (-not $backendIdentity -or $backendIdentity -ne $workerIdentity) {
        throw "backend/worker AI identities differ"
    }
    "backend=worker; $backendIdentity"
}

Invoke-Check "openapi-critical-routes" {
    $api = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -TimeoutSec 10
    $paths = @($api.paths.PSObject.Properties.Name)
    $required = @(
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/api/v1/projects/{project_id}/documents",
        "/api/v1/projects/{project_id}/embeddings/status",
        "/api/v1/projects/{project_id}/search",
        "/api/v1/projects/{project_id}/agents/runs",
        "/api/v1/projects/{project_id}/evaluation/runs",
        "/api/v1/projects/{project_id}/actions",
        "/api/v1/projects/{project_id}/governance",
        "/api/v1/projects/{project_id}/reports/preview",
        "/api/v1/projects/{project_id}/acceptance/readiness"
    )
    $missing = @($required | Where-Object { $paths -notcontains $_ })
    if ($missing.Count -gt 0) { throw "missing routes: $($missing -join ', ')" }
    "$($required.Count) critical routes present"
}

$token = $null
if ($Email) {
    if ($null -eq $Password) {
        $Password = Read-Host "Acceptance account password" -AsSecureString
    }
    Invoke-Check "authentication" {
        $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Password)
        try {
            $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
            $body = @{ email = $Email; password = $plainPassword } | ConvertTo-Json
            $login = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/auth/login" -ContentType "application/json" -Body $body -TimeoutSec 15
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
            $plainPassword = $null
            $body = $null
        }
        if (-not $login.success -or -not $login.data.access_token) { throw "login did not return a token" }
        $script:token = [string]$login.data.access_token
        "authenticated"
    }
} else {
    Add-Result "authentication" "WARN" "Email not supplied; authenticated deployment checks skipped."
}

if ($ProjectId -and $token) {
    $headers = @{ Authorization = "Bearer $token" }
    $projectEndpoints = @(
        @{ name = "project"; path = "/projects/$ProjectId" },
        @{ name = "documents"; path = "/projects/$ProjectId/documents?page=1&page_size=5&is_active=true" },
        @{ name = "embeddings"; path = "/projects/$ProjectId/embeddings/status" },
        @{ name = "quality"; path = "/projects/$ProjectId/data-quality/runs?page=1&page_size=5" },
        @{ name = "agents"; path = "/projects/$ProjectId/agents/runs?page=1&page_size=5" },
        @{ name = "evaluation"; path = "/projects/$ProjectId/evaluation/runs?page=1&page_size=5" },
        @{ name = "actions"; path = "/projects/$ProjectId/actions/dashboard" },
        @{ name = "governance"; path = "/projects/$ProjectId/governance" },
        @{ name = "report-preview"; path = "/projects/$ProjectId/reports/preview" },
        @{ name = "acceptance"; path = "/projects/$ProjectId/acceptance/readiness" }
    )
    foreach ($entry in $projectEndpoints) {
        Invoke-Check ("project-" + $entry.name) {
            $response = Invoke-RestMethod -Uri ("http://localhost:8000/api/v1" + $entry.path) -Headers $headers -TimeoutSec 30
            if (-not $response.success) { throw "API success=false" }
            if ($entry.name -eq "acceptance" -and $response.data.blocking_failures -gt 0) {
                throw "readiness blocked by $($response.data.blocking_failures) criterion/criteria"
            }
            "ok"
        }
    }
} elseif ($ProjectId -or $token) {
    Add-Result "authenticated-project-checks" "WARN" "ProjectId and credentials must both be supplied."
} else {
    Add-Result "authenticated-project-checks" "WARN" "No ProjectId/credentials supplied; project checks skipped."
}

if ($RunFullSuite) {
    Invoke-Check "full-code-quality-suite" {
        & "$PSScriptRoot\test-all.ps1" -SkipDocker
        if ($LASTEXITCODE -ne 0) { throw "test-all.ps1 failed" }
        "backend/frontend checks passed"
    }
}

$failed = @($results | Where-Object status -eq "FAIL").Count
$warned = @($results | Where-Object status -eq "WARN").Count
$passed = @($results | Where-Object status -eq "PASS").Count
$summary = [pscustomobject]@{
    release = $resolvedRelease
    alembic_head = $resolvedAlembicHead
    generated_at = (Get-Date).ToString("o")
    mode = if ($Production) { "production" } else { "base" }
    passed = $passed
    warnings = $warned
    failed = $failed
    project_id = $ProjectId
    results = $results
}

$jsonPath = Join-Path $OutputDirectory "final-acceptance.json"
$mdPath = Join-Path $OutputDirectory "final-acceptance.md"
$summary | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $jsonPath -Encoding UTF8

$lines = @(
    "# AI Project Quality Copilot - Final Acceptance",
    "",
    "Release: $resolvedRelease",
    "Alembic head: $resolvedAlembicHead",
    "Mode: $($summary.mode)",
    "Generated: $($summary.generated_at)",
    "Passed: $passed | Warnings: $warned | Failed: $failed",
    "",
    "| Check | Status | Detail |",
    "|---|---|---|"
)
foreach ($item in $results) {
    $safeDetail = ([string]$item.detail).Replace("|", "/").Replace("`r", " ").Replace("`n", " ")
    $lines += "| $($item.name) | $($item.status) | $safeDetail |"
}
$lines | Set-Content -LiteralPath $mdPath -Encoding UTF8

Write-Host ""
Write-Host "Acceptance report: $mdPath" -ForegroundColor Cyan
Write-Host "Machine-readable report: $jsonPath" -ForegroundColor Cyan
if ($failed -gt 0) {
    Write-Host "FINAL ACCEPTANCE FAILED: $failed failing check(s)." -ForegroundColor Red
    exit 1
}
Write-Host "FINAL ACCEPTANCE PASSED with $warned warning(s)." -ForegroundColor Green
exit 0
