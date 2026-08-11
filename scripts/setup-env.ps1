<# Safely creates and upgrades local environment files. #>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Copy-IfMissing {
    param([string]$Source, [string]$Destination)
    if (Test-Path $Destination) { Write-Host "Skipping $Destination (already exists)" }
    else { Copy-Item $Source $Destination; Write-Host "Created $Destination" }
}

function Test-EnvKey {
    param([string]$Path, [string]$Key)
    return Select-String -Path $Path -Pattern "^\s*$([regex]::Escape($Key))\s*=" -Quiet
}

function Add-EnvKeyIfMissing {
    param([string]$Path, [string]$Key, [scriptblock]$ValueFactory)
    if (-not (Test-EnvKey -Path $Path -Key $Key)) {
        $value = & $ValueFactory
        Add-Content -Path $Path -Value "`r`n$Key=$value" -Encoding utf8
        Write-Host "Added $Key to $Path"
    }
}

function Set-EnvKeyValue {
    param([string]$Path, [string]$Key, [string]$Value)
    $pattern = "(?m)^\s*$([regex]::Escape($Key))\s*=.*$"
    $content = Get-Content -Raw -Path $Path
    $line = "$Key=$Value"
    if ([regex]::IsMatch($content, $pattern)) {
        $updated = [regex]::Replace($content, $pattern, $line)
        if ($updated -ne $content) {
            Set-Content -Path $Path -Value $updated -Encoding utf8
            Write-Host "Updated $Key in $Path"
        }
    }
    else {
        Add-Content -Path $Path -Value "`r`n$line" -Encoding utf8
        Write-Host "Added $Key to $Path"
    }
}

function New-RandomJwtSecret {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
}

$rootEnv = Join-Path $RepoRoot ".env"
$backendEnv = Join-Path $RepoRoot "backend\.env"
$frontendEnv = Join-Path $RepoRoot "frontend\.env.local"

Copy-IfMissing (Join-Path $RepoRoot ".env.example") $rootEnv
Copy-IfMissing (Join-Path $RepoRoot "backend\.env.example") $backendEnv
Copy-IfMissing (Join-Path $RepoRoot "frontend\.env.example") $frontendEnv

Set-EnvKeyValue $rootEnv "APP_RELEASE" "007K.1"
Add-EnvKeyIfMissing $rootEnv "MAX_UPLOAD_SIZE_BYTES" { "26214400" }
Add-EnvKeyIfMissing $rootEnv "MAX_ARCHIVE_ENTRIES" { "5000" }
Add-EnvKeyIfMissing $rootEnv "MAX_ARCHIVE_UNCOMPRESSED_BYTES" { "104857600" }
Add-EnvKeyIfMissing $rootEnv "AGENT_ASYNC_ENABLED" { "true" }
Add-EnvKeyIfMissing $rootEnv "AGENT_QUEUE_KEY" { "aqc:agent:runs" }
Add-EnvKeyIfMissing $rootEnv "AGENT_WORKER_POLL_SECONDS" { "5" }
Add-EnvKeyIfMissing $rootEnv "AGENT_WORKER_CONCURRENCY" { "2" }
Add-EnvKeyIfMissing $rootEnv "AGENT_RUN_TIMEOUT_SECONDS" { "900" }
Add-EnvKeyIfMissing $rootEnv "AGENT_STALE_HEARTBEAT_SECONDS" { "180" }
Set-EnvKeyValue $backendEnv "APP_RELEASE" "007K.1"
Add-EnvKeyIfMissing $backendEnv "JWT_SECRET_KEY" { New-RandomJwtSecret }
Add-EnvKeyIfMissing $backendEnv "JWT_ALGORITHM" { "HS256" }
Add-EnvKeyIfMissing $backendEnv "ACCESS_TOKEN_EXPIRE_MINUTES" { "60" }
Add-EnvKeyIfMissing $backendEnv "PASSWORD_MIN_LENGTH" { "12" }
Add-EnvKeyIfMissing $backendEnv "RAW_STORAGE_ROOT" { "./storage/raw" }
Add-EnvKeyIfMissing $backendEnv "MAX_UPLOAD_SIZE_BYTES" { "26214400" }
Add-EnvKeyIfMissing $backendEnv "MAX_ARCHIVE_ENTRIES" { "5000" }
Add-EnvKeyIfMissing $backendEnv "MAX_ARCHIVE_UNCOMPRESSED_BYTES" { "104857600" }
Add-EnvKeyIfMissing $backendEnv "AGENT_ASYNC_ENABLED" { "true" }
Add-EnvKeyIfMissing $backendEnv "AGENT_QUEUE_KEY" { "aqc:agent:runs" }
Add-EnvKeyIfMissing $backendEnv "AGENT_WORKER_POLL_SECONDS" { "5" }
Add-EnvKeyIfMissing $backendEnv "AGENT_WORKER_CONCURRENCY" { "2" }
Add-EnvKeyIfMissing $backendEnv "AGENT_RUN_TIMEOUT_SECONDS" { "900" }
Add-EnvKeyIfMissing $backendEnv "AGENT_STALE_HEARTBEAT_SECONDS" { "180" }
Set-EnvKeyValue $frontendEnv "NEXT_PUBLIC_APP_RELEASE" "007K.1"

Write-Host "Environment files are ready. Secrets and local values were preserved; release markers were aligned to 007K.1."
