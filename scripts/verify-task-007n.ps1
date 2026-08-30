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

$schema = Join-Path $root "backend/app/schemas/reporting.py"
$service = Join-Path $root "backend/app/services/reporting_service.py"
$api = Join-Path $root "backend/app/api/v1/reporting.py"
$test = Join-Path $root "backend/tests/test_reporting.py"
$page = Join-Path $root "frontend/app/(app)/projects/[projectId]/reports/page.tsx"
$client = Join-Path $root "frontend/lib/api/reporting.ts"
$types = Join-Path $root "frontend/types/reporting.ts"
$header = Join-Path $root "frontend/components/projects/project-header.tsx"

@($schema, $service, $api, $test, $page, $client, $types, $header) | ForEach-Object { Assert-File $_ }

Assert-Contains $schema "ProfessionalReportPreview"
Assert-Contains $service "def build_professional_report"
Assert-Contains $service "def render_pdf"
Assert-Contains $service "def render_docx"
Assert-Contains $api '"/projects/{project_id}/reports/preview"'
Assert-Contains $api '"/projects/{project_id}/reports/export/{format_}"'
Assert-Contains $page "Professional Reporting"
Assert-Contains $client "downloadProfessionalReport"
Assert-Contains $header 'label: "Rapports"'
Assert-Contains (Join-Path $root "backend/app/core/config.py") 'default="007N"'
Assert-Contains (Join-Path $root "scripts/setup-env.ps1") '"007N"'

$sourceFiles = @($schema, $service, $api, $page, $client, $types)
foreach ($sourceFile in $sourceFiles) {
    $content = Get-Content -LiteralPath $sourceFile -Raw
    if ($content -match "Ã|Â|â€™|â€œ|â€|ðŸ") {
        throw "Encoding marker found in $sourceFile"
    }
}

$health = Invoke-RestMethod -Uri "http://localhost:8000/api/v1/health" -Method Get -TimeoutSec 10
if ($health.data.release -ne "007N") {
    throw "Backend release mismatch. Expected 007N, got $($health.data.release)"
}

$openapi = Invoke-RestMethod -Uri "http://localhost:8000/openapi.json" -Method Get -TimeoutSec 10
$paths = @($openapi.paths.PSObject.Properties.Name)
foreach ($requiredPath in @(
    "/api/v1/projects/{project_id}/reports/preview",
    "/api/v1/projects/{project_id}/reports/export/{format_}"
)) {
    if ($paths -notcontains $requiredPath) {
        throw "Deployed OpenAPI route missing: $requiredPath"
    }
}

$previous = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$alembicOutput = @(docker compose exec -T backend alembic current 2>&1) | ForEach-Object { "$_" }
$exitCode = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($exitCode -ne 0) {
    throw "Alembic current failed with exit code $exitCode"
}
if (($alembicOutput -join "`n") -notmatch "b3c8d7e6f5a4") {
    throw "Alembic current is not Task 007M head. Task 007N intentionally adds no migration."
}

Write-Host "Task 007N reporting source, exports, API, release and database head are aligned." -ForegroundColor Green
