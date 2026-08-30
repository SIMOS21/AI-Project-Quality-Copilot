$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

$runPage = Join-Path $root "frontend/app/(app)/projects/[projectId]/agents/runs/[runId]/page.tsx"
$finding = Join-Path $root "frontend/components/agents/finding-card.tsx"

Assert-Contains $runPage "summaryExpanded"
Assert-Contains $runPage "Agent UX polish: compact decision-first workspace"
Assert-Contains $runPage "run.completed_at ?"
Assert-Contains $finding "Compact finding cards: decision signal first, detail on demand."
Assert-Contains $finding "Ouvrir le constat"
Assert-Contains $finding "Voir les sources"

Write-Host "Task 007J.2 UX markers are present." -ForegroundColor Green

