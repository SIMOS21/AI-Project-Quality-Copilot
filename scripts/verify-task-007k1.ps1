$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$RelativePath, [string]$Pattern) {
    $path = Join-Path $root $RelativePath
    $content = Get-Content -LiteralPath $path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$path]"
    }
}

Assert-Contains "frontend\app\(app)\projects\[projectId]\evaluation\page.tsx" "Evaluation Lab 007K.1"
Assert-Contains "frontend\app\(app)\projects\[projectId]\evaluation\page.tsx" "Gold PACC v1"
Assert-Contains "frontend\app\(app)\projects\[projectId]\evaluation\page.tsx" "recommendation_reasons"
Assert-Contains "backend\app\services\evaluation_service.py" "_resolve_pacc_gold_cases"
Assert-Contains "backend\app\services\evaluation_service.py" "_apply_strategy_recommendation"
Assert-Contains "backend\app\services\evaluation_service.py" "007K.1-binary-relevance-v1"
Assert-Contains "backend\app\schemas\evaluation.py" 'suite_kind: Literal["auto", "smoke", "regression", "gold"]'
Assert-Contains "backend\app\core\config.py" 'default="007K.1"'

$goldPath = Join-Path $root "backend\app\evaluation_suites\pacc_p149995_gold_v1.json"
$gold = Get-Content -LiteralPath $goldPath -Raw | ConvertFrom-Json
if ($gold.cases.Count -ne 40) {
    throw "Expected 40 PACC gold cases, got $($gold.cases.Count)."
}
$answerable = @($gold.cases | Where-Object { $_.answerable -eq $true }).Count
$noAnswer = @($gold.cases | Where-Object { $_.answerable -eq $false }).Count
if ($answerable -ne 36 -or $noAnswer -ne 4) {
    throw "Expected 36 answerable and 4 no-answer cases; got $answerable and $noAnswer."
}

$sourceRoots = @(
    (Join-Path $root "frontend\app\(app)\projects\[projectId]\evaluation"),
    (Join-Path $root "backend\app\evaluation_suites")
)
$badPattern = "{0}|{1}|{2}" -f [char]0x00C3, [char]0x00C2, [char]0x00E2
$badEncoding = Get-ChildItem -LiteralPath $sourceRoots -Recurse -File | Select-String -Pattern $badPattern
if ($badEncoding) {
    throw "Mojibake markers found in 007K.1 source files."
}

$healthUrl = "http://" + "localhost:8000/api/v1/health"
$openApiUrl = "http://" + "localhost:8000/openapi.json"
$health = Invoke-RestMethod -Uri $healthUrl -Method Get
if ($health.data.release -ne "007K.1") {
    throw "Backend release mismatch. Expected 007K.1, got $($health.data.release)."
}
$openapi = Invoke-RestMethod -Uri $openApiUrl -Method Get
$evaluationRoutes = @($openapi.paths.PSObject.Properties.Name | Where-Object { $_ -match "/evaluation/" })
if ($evaluationRoutes.Count -lt 4) {
    throw "Expected at least four evaluation API routes, got $($evaluationRoutes.Count)."
}

Write-Host "Task 007K.1 source, gold suite, metrics, UTF-8 and deployed release are aligned." -ForegroundColor Green
