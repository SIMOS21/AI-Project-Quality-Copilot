<#
.SYNOPSIS
    Creates deployment/production.env with strong local secrets.

.DESCRIPTION
    This script never prints generated secrets. Existing production.env is
    preserved unless -Force is supplied.
#>
param(
    [string]$ApiBaseUrl = "http://localhost:8000/api/v1",
    [string]$FrontendOrigin = "http://localhost:3000",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Template = Join-Path $RepoRoot "deployment\production.env.example"
$Destination = Join-Path $RepoRoot "deployment\production.env"

function New-UrlSafeSecret([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
}

function Set-EnvValue([string]$Text, [string]$Key, [string]$Value) {
    $pattern = "(?m)^$([regex]::Escape($Key))=.*$"
    if (-not [regex]::IsMatch($Text, $pattern)) {
        throw "Missing key in production template: $Key"
    }
    return [regex]::Replace($Text, $pattern, "$Key=$Value", 1)
}

if (-not (Test-Path -LiteralPath $Template)) {
    throw "Production template not found: $Template"
}
if ((Test-Path -LiteralPath $Destination) -and -not $Force) {
    throw "production.env already exists. Use -Force only if rotating deployment secrets intentionally."
}

$text = Get-Content -LiteralPath $Template -Raw
$text = Set-EnvValue $text "APP_RELEASE" "008"
$text = Set-EnvValue $text "POSTGRES_PASSWORD" (New-UrlSafeSecret 32)
$text = Set-EnvValue $text "JWT_SECRET_KEY" (New-UrlSafeSecret 48)
$text = Set-EnvValue $text "NEXT_PUBLIC_API_BASE_URL" $ApiBaseUrl
$text = Set-EnvValue $text "CORS_ORIGINS" ('["' + $FrontendOrigin + '"]')

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($Destination, $text, $utf8NoBom)
Write-Host "Production environment created: deployment/production.env" -ForegroundColor Green
Write-Host "Generated secrets were written to disk and were not printed." -ForegroundColor Green
Write-Host "Review external AI provider settings before deployment." -ForegroundColor Yellow
Write-Host "If you reuse an existing ai-project-quality-copilot_db_data volume, take a verified backup and deploy with -PromoteExistingDatabase so the generated PostgreSQL password is synchronized in place." -ForegroundColor Yellow
