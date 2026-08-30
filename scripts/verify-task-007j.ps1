[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Checks = @(
    @{ Path = "backend\app\models\agent.py"; Pattern = "class AgentRunStatus" },
    @{ Path = "backend\app\models\agent.py"; Pattern = "objective: Mapped[str] = mapped_column(Text" },
    @{ Path = "backend\app\workers\agent_worker.py"; Pattern = "execute_queued_agent_run" },
    @{ Path = "backend\app\api\v1\agents.py"; Pattern = "/projects/{project_id}/agents/runs/{run_id}/cancel" },
    @{ Path = "frontend\components\agents\agent-mission-composer.tsx"; Pattern = "analysisDepth" },
    @{ Path = "frontend\app\(app)\projects\[projectId]\agents\runs\[runId]\page.tsx"; Pattern = "cancelAgentRun" },
    @{ Path = "frontend\components\agents\finding-card.tsx"; Pattern = "observed_fact" },
    @{ Path = "frontend\app\(app)\projects\[projectId]\chat\page.tsx"; Pattern = "slice(0, 4000)" }
)

foreach ($Check in $Checks) {
    if (-not (Test-Path -LiteralPath $Check.Path)) {
        throw "Missing required file: $($Check.Path)"
    }
    $Content = Get-Content -LiteralPath $Check.Path -Raw -Encoding UTF8
    if (-not $Content.Contains($Check.Pattern)) {
        throw "Expected marker '$($Check.Pattern)' not found in $($Check.Path)"
    }
    Write-Host "OK: $($Check.Path)" -ForegroundColor Green
}

& "$PSScriptRoot\check-dev.ps1"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$head = (docker compose exec -T backend alembic current 2>&1 | Out-String)
if ($head -notmatch "e4c7b2a9d105") {
    throw "Unexpected Alembic revision. Expected e4c7b2a9d105. Output: $head"
}
Write-Host "OK: Alembic head e4c7b2a9d105" -ForegroundColor Green

$dbUser = (docker compose exec -T db printenv POSTGRES_USER).Trim()
$dbName = (docker compose exec -T db printenv POSTGRES_DB).Trim()
$objectiveType = (docker compose exec -T db psql -U $dbUser -d $dbName -tAc "SELECT data_type FROM information_schema.columns WHERE table_name='agent_runs' AND column_name='objective';").Trim()
if ($objectiveType -ne "text") {
    throw "agent_runs.objective must be TEXT, received '$objectiveType'."
}
Write-Host "OK: agent_runs.objective is TEXT" -ForegroundColor Green

$workerId = (docker compose ps -q agent-worker | Select-Object -First 1)
if ([string]::IsNullOrWhiteSpace($workerId)) {
    throw "Agent worker container is missing."
}
$workerRunning = (docker inspect --format "{{.State.Running}}" $workerId).Trim()
if ($workerRunning -ne "true") {
    throw "Agent worker is not running."
}
Write-Host "OK: Agent worker is running" -ForegroundColor Green

$openApi = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -TimeoutSec 8
$cancelPath = "/api/v1/projects/{project_id}/agents/runs/{run_id}/cancel"
$retryPath = "/api/v1/projects/{project_id}/agents/runs/{run_id}/retry"
if ($openApi.paths.PSObject.Properties.Name -notcontains $cancelPath) { throw "Cancel endpoint missing from OpenAPI." }
if ($openApi.paths.PSObject.Properties.Name -notcontains $retryPath) { throw "Retry endpoint missing from OpenAPI." }
Write-Host "OK: Agent cancel/retry endpoints exposed" -ForegroundColor Green

Write-Host ""
Write-Host "Task 007J source, migration, worker and deployed release are aligned." -ForegroundColor Green
