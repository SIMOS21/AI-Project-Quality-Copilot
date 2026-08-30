[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Checks = @(
    @{ Path = "frontend\app\(app)\projects\[projectId]\chat\page.tsx"; Pattern = "const [responseDepth" },
    @{ Path = "frontend\app\(app)\projects\[projectId]\chat\page.tsx"; Pattern = "exportAnswer" },
    @{ Path = "frontend\components\ui\markdown-content.tsx"; Pattern = "onCitationClick" },
    @{ Path = "backend\app\services\chat_service.py"; Pattern = "ChatEvidenceBudget" },
    @{ Path = "backend\app\services\chat_export_service.py"; Pattern = "export_chat_message" },
    @{ Path = "backend\app\schemas\chat.py"; Pattern = "ChatResponseDepth" }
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

Write-Host ""
Write-Host "Task 007I source markers and deployed release are aligned." -ForegroundColor Green
