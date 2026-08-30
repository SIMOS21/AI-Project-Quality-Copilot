[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Checks = @(
    @{ Path = "backend\app\api\v1\evaluation.py"; Pattern = "/evaluation/runs" },
    @{ Path = "backend\app\services\evaluation_service.py"; Pattern = "precision_at_5" },
    @{ Path = "backend\app\services\evaluation_service.py"; Pattern = "ndcg_at_10" },
    @{ Path = "backend\app\services\evaluation_service.py"; Pattern = "build_quality_intelligence" },
    @{ Path = "backend\app\models\evaluation.py"; Pattern = "evaluation_runs" },
    @{ Path = "backend\migrations\versions\f1a2b3c4d5e6_add_evaluation_runs.py"; Pattern = 'revision = "f1a2b3c4d5e6"' },
    @{ Path = "frontend\app\(app)\projects\[projectId]\evaluation\page.tsx"; Pattern = "Evaluation Lab 007K" },
    @{ Path = "frontend\components\projects\project-header.tsx"; Pattern = "evaluation" },
    @{ Path = "frontend\lib\api\evaluation.ts"; Pattern = "createEvaluationRun" },
    @{ Path = "backend\app\core\config.py"; Pattern = 'default="007K"' }
)

foreach ($Check in $Checks) {
    if (-not (Test-Path -LiteralPath $Check.Path)) {
        throw "Missing required file: $($Check.Path)"
    }
    $Content = Get-Content -LiteralPath $Check.Path -Raw -Encoding UTF8
    if (-not $Content.Contains($Check.Pattern)) {
        throw "Expected marker [$($Check.Pattern)] not found in [$($Check.Path)]"
    }
    Write-Host "OK: $($Check.Path)" -ForegroundColor Green
}

& "$PSScriptRoot\check-dev.ps1"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$head = (docker compose exec -T backend alembic current 2>&1 | Out-String)
if ($head -notmatch "f1a2b3c4d5e6") {
    throw "Unexpected Alembic revision. Expected f1a2b3c4d5e6. Output: $head"
}
Write-Host "OK: Alembic head f1a2b3c4d5e6" -ForegroundColor Green

$dbUser = (docker compose exec -T db printenv POSTGRES_USER).Trim()
$dbName = (docker compose exec -T db printenv POSTGRES_DB).Trim()
$tableExists = (docker compose exec -T db psql -U $dbUser -d $dbName -tAc "SELECT to_regclass('public.evaluation_runs') IS NOT NULL;").Trim()
if ($tableExists -ne "t") {
    throw "evaluation_runs table is missing."
}
Write-Host "OK: evaluation_runs table exists" -ForegroundColor Green

$openApi = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -TimeoutSec 8
$requiredPaths = @(
    "/api/v1/projects/{project_id}/evaluation/runs",
    "/api/v1/projects/{project_id}/evaluation/runs/latest",
    "/api/v1/projects/{project_id}/evaluation/quality-intelligence",
    "/api/v1/projects/{project_id}/evaluation/runs/{run_id}/report"
)
foreach ($Path in $requiredPaths) {
    if ($openApi.paths.PSObject.Properties.Name -notcontains $Path) {
        throw "Evaluation endpoint missing from OpenAPI: $Path"
    }
}
Write-Host "OK: Evaluation endpoints exposed" -ForegroundColor Green

Write-Host ""
Write-Host "Task 007K source, benchmark, quality intelligence, migration and deployed release are aligned." -ForegroundColor Green
