$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

function Assert-File([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Expected file not found: $Path"
    }
}

$model = Join-Path $root "backend/app/models/corrective_action.py"
$service = Join-Path $root "backend/app/services/corrective_action_service.py"
$api = Join-Path $root "backend/app/api/v1/corrective_actions.py"
$migration = Join-Path $root "backend/migrations/versions/a9b7c6d5e4f3_add_corrective_action_management.py"
$page = Join-Path $root "frontend/app/(app)/projects/[projectId]/actions/page.tsx"
$client = Join-Path $root "frontend/lib/api/actions.ts"
$header = Join-Path $root "frontend/components/projects/project-header.tsx"

@($model, $service, $api, $migration, $page, $client, $header) | ForEach-Object { Assert-File $_ }

Assert-Contains $model "class CorrectiveActionStatus"
Assert-Contains $model "class CorrectiveActionEvent"
Assert-Contains $service "def import_agent_actions"
Assert-Contains $service "CORRECTIVE_ACTION_CLOSURE_EVIDENCE_REQUIRED"
Assert-Contains $api '"/projects/{project_id}/actions/import-agent"'
Assert-Contains $migration 'revision: str = "a9b7c6d5e4f3"'
Assert-Contains $migration 'down_revision: str | None = "f1a2b3c4d5e6"'
Assert-Contains $page "Corrective Action Management"
Assert-Contains $page 'type ViewMode = "table" | "kanban" | "timeline"'
Assert-Contains $client "importAgentCorrectiveActions"
Assert-Contains $header 'label: "Actions"'
Assert-Contains (Join-Path $root "backend/app/core/config.py") 'default="007L"'
Assert-Contains (Join-Path $root "scripts/setup-env.ps1") '"007L"'

$sourceFiles = @($model, $service, $api, $page, $client)
foreach ($sourceFile in $sourceFiles) {
    $content = Get-Content -LiteralPath $sourceFile -Raw
    if ($content -match "Ã|Â|â€™|â€œ|â€|ðŸ") {
        throw "Encoding marker found in $sourceFile"
    }
}

$health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health" -Method Get
if ($health.data.release -ne "007L") {
    throw "Backend release mismatch. Expected 007L, got $($health.data.release)"
}

$openapi = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -Method Get
$paths = @($openapi.paths.PSObject.Properties.Name)
foreach ($requiredPath in @(
    "/api/v1/projects/{project_id}/actions",
    "/api/v1/projects/{project_id}/actions/dashboard",
    "/api/v1/projects/{project_id}/actions/import-agent",
    "/api/v1/projects/{project_id}/actions/{action_id}/transition",
    "/api/v1/projects/{project_id}/actions/{action_id}/evidence"
)) {
    if ($paths -notcontains $requiredPath) {
        throw "Deployed OpenAPI route missing: $requiredPath"
    }
}

$previousPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$alembicOutput = @(docker compose exec -T backend alembic current 2>&1) | ForEach-Object { "$_" }
$alembicExitCode = $LASTEXITCODE
$ErrorActionPreference = $previousPreference
if ($alembicExitCode -ne 0) {
    throw "Alembic current failed with exit code $alembicExitCode"
}
if (($alembicOutput -join "`n") -notmatch "a9b7c6d5e4f3") {
    throw "Alembic current is not Task 007L head."
}

Write-Host "Task 007L source, workflow, API, migration and deployed release are aligned." -ForegroundColor Green
