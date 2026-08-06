import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { categoryLabels, severityLabels } from "@/components/agents/agent-labels";
import type { AgentFinding, AgentSeverity } from "@/types/domain";

function severityTone(severity: AgentSeverity): BadgeTone {
  if (severity === "critical" || severity === "high") return "red";
  if (severity === "medium") return "amber";
  if (severity === "low") return "blue";
  return "neutral";
}

function stringValue(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function numberValue(record: Record<string, unknown>, key: string): number | null {
  const value = record[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function relevanceLabel(score: number): string {
  if (score >= 0 && score <= 1) return `${Math.round(score * 100)} %`;
  return score.toFixed(3);
}

function EvidenceSource({ evidence, index }: { evidence: Record<string, unknown>; index: number }) {
  const kind = stringValue(evidence, "kind");
  const filename = stringValue(evidence, "filename");
  const section = stringValue(evidence, "section_title");
  const sheet = stringValue(evidence, "sheet_name");
  const ruleCode = stringValue(evidence, "rule_code");
  const page = numberValue(evidence, "page_number");
  const score = numberValue(evidence, "score");

  const title = filename || ruleCode || (kind === "document_chunk" ? "Document source" : "Contrôle qualité");
  const location = [
    section ? `Section : ${section}` : null,
    sheet ? `Feuille : ${sheet}` : null,
    page !== null ? `Page : ${page}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 truncate font-medium text-foreground">{title}</p>
        {score !== null ? <Badge tone="blue">Pertinence {relevanceLabel(score)}</Badge> : null}
      </div>
      {location ? <p className="mt-1 text-muted-foreground">{location}</p> : null}
      {kind === "quality_finding" && ruleCode ? <p className="mt-1 text-muted-foreground">Règle contrôlée : {ruleCode}</p> : null}
      <p className="mt-1 text-[10px] text-muted-foreground">Preuve {index + 1}</p>
    </div>
  );
}

export function FindingCard({
  finding,
  expanded,
  onToggle,
}: {
  finding: AgentFinding;
  expanded: boolean;
  onToggle: () => void;
}) {
  const canCollapse = finding.description.length > 320 || finding.description.includes("\n") || finding.description.includes("|");

  return (
    <article className="px-5 py-5 sm:px-6">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={severityTone(finding.severity)} dot>{severityLabels[finding.severity]}</Badge>
        <Badge>{categoryLabels[finding.category] ?? finding.category}</Badge>
      </div>
      <h4 className="mt-2 text-sm font-semibold text-foreground">{finding.title}</h4>

      <div className="relative mt-2">
        <div className={canCollapse && !expanded ? "max-h-36 overflow-hidden" : ""}>
          <MarkdownContent content={finding.description} />
        </div>
        {canCollapse && !expanded ? (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-surface to-transparent" />
        ) : null}
      </div>

      {canCollapse ? (
        <Button variant="ghost" size="sm" className="mt-2" onClick={onToggle}>
          {expanded ? "Réduire la preuve" : "Afficher la preuve complète"}
        </Button>
      ) : null}

      {finding.evidence.length ? (
        <div className="mt-3 space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            {finding.evidence.length} preuve{finding.evidence.length > 1 ? "s" : ""} auditable{finding.evidence.length > 1 ? "s" : ""}
          </p>
          {finding.evidence.map((evidence, index) => (
            <EvidenceSource key={`${finding.id}-evidence-${index}`} evidence={evidence} index={index} />
          ))}
        </div>
      ) : (
        <p className="mt-3 text-xs text-muted-foreground">Constat issu de l’état contrôlé du projet, sans extrait documentaire associé.</p>
      )}
    </article>
  );
}
