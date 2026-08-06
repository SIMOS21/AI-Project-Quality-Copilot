[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Checks = @(
    @{
        Path = "frontend\components\agents\agent-mission-composer.tsx"
        Pattern = "export function AgentMissionComposer"
    },
    @{
        Path = "frontend\app\(app)\projects\[projectId]\agents\page.tsx"
        Pattern = "<AgentMissionComposer"
    },
    @{
        Path = "frontend\app\(app)\projects\[projectId]\chat\page.tsx"
        Pattern = "answerMode"
    },
    @{
        Path = "frontend\app\(app)\projects\[projectId]\search\page.tsx"
        Pattern = "toggleDocument"
    },
    @{
        Path = "backend\app\services\professional_evidence_service.py"
        Pattern = "retrieve_professional_evidence"
    }
)

foreach ($Check in $Checks) {
    if (-not (Test-Path -LiteralPath $Check.Path)) {
        throw "Missing required file: $($Check.Path)"
    }

    $Content = Get-Content `
        -LiteralPath $Check.Path `
        -Raw `
        -Encoding UTF8

    if (-not $Content.Contains($Check.Pattern)) {
        throw "Expected marker '$($Check.Pattern)' not found in $($Check.Path)"
    }

    Write-Host "OK: $($Check.Path)" -ForegroundColor Green
}

& "$PSScriptRoot\check-dev.ps1"

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Task 007G source markers and deployed release are aligned." `
    -ForegroundColor Green
