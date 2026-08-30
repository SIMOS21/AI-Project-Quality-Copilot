[CmdletBinding()]
param(
    [switch]$SkipInstall,
    [switch]$SkipDocker
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Invoke-Step {
    param([string]$Name, [scriptblock]$Command)
    Write-Host "`n== $Name ==" -ForegroundColor Cyan
    & $Command
    if (-not $?) {
        throw "$Name failed."
    }
}

& "$PSScriptRoot\setup-env.ps1"

if (-not $SkipDocker) {
    Invoke-Step "Validate Docker Compose" { docker compose config --quiet }
    Invoke-Step "Build and start stack" { docker compose up --build -d }

    Write-Host "Waiting for services to become healthy..." -ForegroundColor Yellow

    function Test-ComposeServiceReady {
        param([Parameter(Mandatory = $true)][string]$Service)

        $containerId = (docker compose ps -q $Service 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($containerId)) {
            return $false
        }

        $isRunning = (docker inspect --format "{{.State.Running}}" $containerId 2>$null).Trim()
        if ($LASTEXITCODE -ne 0 -or $isRunning -ne "true") {
            return $false
        }

        $healthStatus = (
            docker inspect `
                --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}" `
                $containerId 2>$null
        ).Trim()

        if ($LASTEXITCODE -ne 0) {
            return $false
        }

        return $healthStatus -eq "healthy" -or $healthStatus -eq "none"
    }

    $requiredServices = @("db", "redis", "backend", "agent-worker", "frontend")
    $deadline = (Get-Date).AddMinutes(3)
    $healthy = $false

    do {
        $notReady = @(
            foreach ($service in $requiredServices) {
                if (-not (Test-ComposeServiceReady -Service $service)) {
                    $service
                }
            }
        )

        if ($notReady.Count -eq 0) {
            $healthy = $true
            break
        }

        Write-Host ("Still waiting for: " + ($notReady -join ", ")) -ForegroundColor DarkYellow
        Start-Sleep -Seconds 5
    } while ((Get-Date) -lt $deadline)

    Invoke-Step "Show service status" { docker compose ps }

    if (-not $healthy) {
        foreach ($service in $requiredServices) {
            $containerId = (docker compose ps -q $service 2>$null | Select-Object -First 1)
            if (-not [string]::IsNullOrWhiteSpace($containerId)) {
                Write-Host "`nHealth details for $service" -ForegroundColor Yellow
                docker inspect `
                    --format "{{json .State}}" `
                    $containerId
            }
        }

        docker compose logs --tail 150
        throw "Docker services did not become healthy within three minutes."
    }

    Invoke-Step "Apply PostgreSQL migrations" { docker compose exec -T backend alembic upgrade head }
    Invoke-Step "Verify backend health" {
        $health = Invoke-RestMethod "http://localhost:8000/api/v1/health"
        $health | ConvertTo-Json -Depth 8
        if (-not $health.success -or $health.data.database -ne "ok" -or $health.data.redis -ne "ok") {
            throw "Backend dependency health is not OK."
        }
    }
    Invoke-Step "Verify pgvector" {
        $dbUser = (docker compose exec -T db printenv POSTGRES_USER).Trim()
        $dbName = (docker compose exec -T db printenv POSTGRES_DB).Trim()
        docker compose exec -T db psql -U $dbUser -d $dbName -tAc `
            "SELECT extversion FROM pg_extension WHERE extname='vector';"
    }
    Invoke-Step "Verify frontend" {
        $response = Invoke-WebRequest "http://localhost:3000" -UseBasicParsing
        if ($response.StatusCode -ne 200) { throw "Frontend returned $($response.StatusCode)." }
    }
}

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python is required for backend test execution."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "Node.js/npm is required for frontend checks."
}

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Invoke-Step "Create backend virtual environment" { python -m venv .venv }
}

if (-not $SkipInstall) {
    Invoke-Step "Install backend test dependencies" {
        & $VenvPython -m pip install --upgrade pip
        & $VenvPython -m pip install -r backend\requirements-dev.txt
    }
}

Push-Location backend
try {
    Invoke-Step "Backend Ruff" { & $VenvPython -m ruff check app tests migrations }
    Invoke-Step "Backend format check" { & $VenvPython -m ruff format --check app tests migrations }
    Invoke-Step "Backend mypy" { & $VenvPython -m mypy app }
    Invoke-Step "Backend full pytest suite" { & $VenvPython -m pytest -v }
} finally {
    Pop-Location
}

Push-Location frontend
try {
    if (-not $SkipInstall) {
        Invoke-Step "Install frontend dependencies" { npm ci }
    }
    Invoke-Step "Frontend lint" { npm run lint }
    Invoke-Step "Frontend type check" { npm run type-check }
    Invoke-Step "Frontend production build" { npm run build }
    Invoke-Step "Frontend dependency audit" { npm audit --audit-level=high }
} finally {
    Pop-Location
}

Write-Host "`nALL REQUESTED CHECKS PASSED" -ForegroundColor Green
