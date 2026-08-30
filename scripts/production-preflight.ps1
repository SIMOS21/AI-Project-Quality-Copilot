<#
.SYNOPSIS
    Validates Task 008 production deployment configuration before Docker starts.
#>
param(
    [string]$EnvFile = "deployment/production.env",
    [switch]$SkipDockerConfig
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not [System.IO.Path]::IsPathRooted($EnvFile)) {
    $EnvFile = Join-Path $RepoRoot $EnvFile
}
if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Production env file not found: $EnvFile. Run scripts/setup-production-env.ps1 first."
}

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

function Require-Key($Map, [string]$Key) {
    if (-not $Map.ContainsKey($Key) -or [string]::IsNullOrWhiteSpace([string]$Map[$Key])) {
        throw "Missing production setting: $Key"
    }
    return [string]$Map[$Key]
}

function Is-Placeholder([string]$Value) {
    $lower = $Value.ToLowerInvariant()
    foreach ($marker in @(
        'change_me', 'change-me', 'replace-me', 'replace-with',
        'dev-only-placeholder', 'placeholder', 'example-key', 'dummy'
    )) {
        if ($lower.Contains($marker)) { return $true }
    }
    return $false
}

$envMap = Read-EnvMap $EnvFile
$criticalProcessKeys = @(
    "APP_RELEASE", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB",
    "JWT_SECRET_KEY", "NEXT_PUBLIC_API_BASE_URL", "CORS_ORIGINS",
    "FILE_SECURITY_SCAN_ENABLED", "FILE_SECURITY_CLAMAV_MODE",
    "CHAT_QUOTA_ENABLED", "CHAT_QUOTA_REQUESTS_PER_HOUR", "CHAT_QUOTA_TOKENS_PER_DAY", "CHAT_QUOTA_FAIL_OPEN",
    "CHAT_SEMANTIC_CACHE_ENABLED", "CHAT_SEMANTIC_CACHE_FAIL_OPEN",
    "AGENT_ASYNC_ENABLED",
    "EMBEDDING_PROVIDER", "EMBEDDING_MODEL", "EMBEDDING_DIMENSIONS",
    "EMBEDDING_API_BASE_URL", "EMBEDDING_API_KEY",
    "RERANK_PROVIDER", "RERANK_MODEL", "RERANK_API_BASE_URL", "RERANK_API_KEY",
    "LLM_PROVIDER", "LLM_MODEL", "LLM_API_BASE_URL", "LLM_API_KEY",
    "LLM_FALLBACK_PROVIDER"
)
foreach ($key in $criticalProcessKeys) {
    $processValue = [Environment]::GetEnvironmentVariable($key, "Process")
    if ($processValue -and $envMap.ContainsKey($key) -and $processValue -ne [string]$envMap[$key]) {
        throw "Process environment variable $key overrides deployment/production.env with a different value. Clear it before deployment."
    }
}
$release = Require-Key $envMap "APP_RELEASE"
if ($release -ne "008") { throw "APP_RELEASE must be 008, received $release" }

$dbPassword = Require-Key $envMap "POSTGRES_PASSWORD"
if ($dbPassword.Length -lt 24 -or (Is-Placeholder $dbPassword) -or $dbPassword -eq "postgres") {
    throw "POSTGRES_PASSWORD must be a generated non-default value of at least 24 characters."
}

$jwtSecret = Require-Key $envMap "JWT_SECRET_KEY"
if ($jwtSecret.Length -lt 48 -or (Is-Placeholder $jwtSecret)) {
    throw "JWT_SECRET_KEY must be a generated value of at least 48 characters."
}

$apiUrl = Require-Key $envMap "NEXT_PUBLIC_API_BASE_URL"
if (-not ($apiUrl.StartsWith('http://') -or $apiUrl.StartsWith('https://'))) {
    throw "NEXT_PUBLIC_API_BASE_URL must be an absolute HTTP(S) URL."
}

$corsRaw = Require-Key $envMap "CORS_ORIGINS"
if ($corsRaw -eq "*" -or $corsRaw.Contains('"*"')) {
    throw "Wildcard CORS is forbidden in production."
}
try {
    $cors = $corsRaw | ConvertFrom-Json
} catch {
    throw 'CORS_ORIGINS must be a JSON array, for example ["https://app.example.com"].'
}
if (@($cors).Count -lt 1) { throw "CORS_ORIGINS must contain at least one trusted origin." }

if ((Require-Key $envMap "FILE_SECURITY_SCAN_ENABLED").ToLowerInvariant() -ne "true") {
    throw "FILE_SECURITY_SCAN_ENABLED must be true."
}
if ((Require-Key $envMap "FILE_SECURITY_CLAMAV_MODE").ToLowerInvariant() -ne "required") {
    throw "FILE_SECURITY_CLAMAV_MODE must be required."
}
if ((Require-Key $envMap "CHAT_QUOTA_ENABLED").ToLowerInvariant() -ne "true") {
    throw "CHAT_QUOTA_ENABLED must be true."
}
if ((Require-Key $envMap "CHAT_QUOTA_FAIL_OPEN").ToLowerInvariant() -ne "false") {
    throw "CHAT_QUOTA_FAIL_OPEN must be false."
}
if ((Require-Key $envMap "AGENT_ASYNC_ENABLED").ToLowerInvariant() -ne "true") {
    throw "AGENT_ASYNC_ENABLED must be true."
}
if ((Require-Key $envMap "CHAT_SEMANTIC_CACHE_ENABLED").ToLowerInvariant() -eq "true" -and
    (Require-Key $envMap "CHAT_SEMANTIC_CACHE_FAIL_OPEN").ToLowerInvariant() -ne "false") {
    throw "CHAT_SEMANTIC_CACHE_FAIL_OPEN must be false when semantic cache is enabled."
}

$embeddingProvider = (Require-Key $envMap "EMBEDDING_PROVIDER").ToLowerInvariant()
if ($embeddingProvider -ne "nvidia_nim") {
    throw "EMBEDDING_PROVIDER must be nvidia_nim for the validated release 008 production profile."
}
if ((Require-Key $envMap "EMBEDDING_MODEL") -ne "nvidia/nemotron-3-embed-1b") {
    throw "EMBEDDING_MODEL does not match the validated release 008 model."
}
if ((Require-Key $envMap "EMBEDDING_DIMENSIONS") -ne "2048") {
    throw "EMBEDDING_DIMENSIONS must be 2048 for release 008 hotfix."
}
$embeddingUrl = (Require-Key $envMap "EMBEDDING_API_BASE_URL").TrimEnd('/')
if ($embeddingUrl -ne "https://integrate.api.nvidia.com/v1") {
    throw "EMBEDDING_API_BASE_URL must match the validated NVIDIA endpoint."
}
$embeddingKey = Require-Key $envMap "EMBEDDING_API_KEY"
if (Is-Placeholder $embeddingKey) { throw "EMBEDDING_API_KEY is still a placeholder." }

$rerankProvider = (Require-Key $envMap "RERANK_PROVIDER").ToLowerInvariant()
if ($rerankProvider -ne "nvidia_nim") {
    throw "RERANK_PROVIDER must be nvidia_nim for the validated release 008 production profile."
}
if ((Require-Key $envMap "RERANK_MODEL") -ne "nvidia/llama-nemotron-rerank-vl-1b-v2") {
    throw "RERANK_MODEL does not match the validated release 008 model."
}
$rerankUrl = (Require-Key $envMap "RERANK_API_BASE_URL").TrimEnd('/')
if ($rerankUrl -ne "https://ai.api.nvidia.com") {
    throw "RERANK_API_BASE_URL must match the validated NVIDIA endpoint."
}
$rerankKey = Require-Key $envMap "RERANK_API_KEY"
if (Is-Placeholder $rerankKey) { throw "RERANK_API_KEY is still a placeholder." }

$llmProvider = (Require-Key $envMap "LLM_PROVIDER").ToLowerInvariant()
if ($llmProvider -ne "nvidia_nim") {
    throw "LLM_PROVIDER must be nvidia_nim for the validated release 008 production profile."
}
if ((Require-Key $envMap "LLM_MODEL") -ne "nvidia/nemotron-3-nano-30b-a3b") {
    throw "LLM_MODEL does not match the validated release 008 model."
}
$llmKey = Require-Key $envMap "LLM_API_KEY"
if (Is-Placeholder $llmKey) { throw "LLM_API_KEY is still a placeholder." }
$llmUrl = (Require-Key $envMap "LLM_API_BASE_URL").TrimEnd('/')
if ($llmUrl -ne "https://integrate.api.nvidia.com/v1") {
    throw "LLM_API_BASE_URL must match the validated NVIDIA endpoint."
}
$fallbackProvider = (Require-Key $envMap "LLM_FALLBACK_PROVIDER").ToLowerInvariant()
if ($fallbackProvider -ne "none") {
    throw "LLM_FALLBACK_PROVIDER must be none for the validated release 008 production profile."
}

$quotaRequests = 0
if (-not [int]::TryParse((Require-Key $envMap "CHAT_QUOTA_REQUESTS_PER_HOUR"), [ref]$quotaRequests) -or $quotaRequests -lt 1) {
    throw "CHAT_QUOTA_REQUESTS_PER_HOUR must be a positive integer."
}
$quotaTokens = 0L
if (-not [long]::TryParse((Require-Key $envMap "CHAT_QUOTA_TOKENS_PER_DAY"), [ref]$quotaTokens) -or $quotaTokens -lt 1000) {
    throw "CHAT_QUOTA_TOKENS_PER_DAY must be an integer >= 1000."
}

if (-not $SkipDockerConfig) {
    $dockerArgs = @(
        "compose", "--env-file", $EnvFile,
        "-f", "docker-compose.yml", "-f", "docker-compose.production.yml",
        "--profile", "security", "config", "--quiet"
    )
    & docker @dockerArgs
    if ($LASTEXITCODE -ne 0) { throw "Merged Docker Compose production configuration is invalid." }
}

Write-Host "Task 008 production preflight passed." -ForegroundColor Green
Write-Host "Release: 008 | CORS: explicit | ClamAV: required | quota fail-open: false" -ForegroundColor Green
