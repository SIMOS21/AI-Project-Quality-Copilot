$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

function Assert-Contains([string]$Path, [string]$Pattern) {
    $content = Get-Content -LiteralPath $Path -Raw
    if ($content -notmatch [regex]::Escape($Pattern)) {
        throw "Expected marker [$Pattern] not found in [$Path]"
    }
}

$runPage = Join-Path $root "frontend/app/(app)/projects/[projectId]/agents/runs/[runId]/page.tsx"
$composer = Join-Path $root "frontend/components/agents/agent-mission-composer.tsx"
$finding = Join-Path $root "frontend/components/agents/finding-card.tsx"

Assert-Contains $runPage "type AgentWorkspaceTab"
Assert-Contains $runPage "workspaceTabs"
Assert-Contains $runPage "activeTab"
Assert-Contains $runPage "evidenceSourceKey"
Assert-Contains $composer "MISSION_TEMPLATES[0]!.objective"
Assert-Contains $finding "export function EvidenceSource"

Write-Host "Task 007J.1 UX markers are present." -ForegroundColor Green
