import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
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

export function EvidenceSource({ evidence, index }: { evidence: Record<string, unknown>; index: number }) {
  const kind = stringValue(evidence, "kind");
  const filename = stringValue(evidence, "filename");
  const section = stringValue(evidence, "section_title");
  const sheet = stringValue(evidence, "sheet_name");
  const ruleCode = stringValue(evidence, "rule_code");
  const summary = stringValue(evidence, "summary");
  const quote = stringValue(evidence, "quote");
  const yearValue = evidence.year;
  const year = typeof yearValue === "string"
    ? yearValue
    : typeof yearValue === "number" && Number.isFinite(yearValue)
      ? String(yearValue)
      : null;
  const page = numberValue(evidence, "page_number");
  const score = numberValue(evidence, "score");

  const title = filename || ruleCode || (kind === "document_chunk" ? "Document source" : "Contrôle qualité");
  const location = [
    year ? `Année : ${year}` : null,
    section ? `Section : ${section}` : null,
    sheet ? `Feuille : ${sheet}` : null,
    page !== null ? `Page : ${page}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <details className="group rounded-xl border border-border bg-surface px-3.5 py-3 text-xs">
      <summary className="cursor-pointer list-none">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 truncate font-medium text-foreground">{title}</p>
          <div className="flex items-center gap-2">
            {score !== null ? <Badge tone="blue">Pertinence du passage {relevanceLabel(score)}</Badge> : null}
            <span className="text-[10px] text-muted-foreground">Preuve {index + 1}</span>
          </div>
        </div>
        {location ? <p className="mt-1 text-muted-foreground">{location}</p> : null}
        {summary ? <p className="mt-2 line-clamp-2 leading-5 text-muted-foreground">{summary}</p> : null}
        {kind === "quality_finding" && ruleCode ? <p className="mt-1 text-muted-foreground">Règle contrôlée : {ruleCode}</p> : null}
      </summary>
      {quote ? (
        <div className="mt-3 border-t border-border pt-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Extrait source</p>
          <p className="mt-1 whitespace-pre-wrap leading-5 text-foreground/85">{quote}</p>
        </div>
      ) : null}
    </details>
  );
}

function AnalysisItem({ label, value }: { label: string; value?: string | null }) {
  if (!value) return null;
  return (
    <div className="rounded-xl border border-border bg-muted/35 p-3">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-1 text-xs leading-5 text-foreground">{value}</p>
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
  const confidence = typeof finding.analysis?.confidence === "number" ? finding.analysis.confidence : null;
  const confidenceComponents = finding.analysis?.confidence_components;
  const evidenceCount = confidenceComponents && typeof confidenceComponents.evidence_count === "number"
    ? confidenceComponents.evidence_count
    : null;
  const documentCount = confidenceComponents && typeof confidenceComponents.document_count === "number"
    ? confidenceComponents.document_count
    : null;
  const yearCount = confidenceComponents && typeof confidenceComponents.year_count === "number"
    ? confidenceComponents.year_count
    : null;
  const bestEvidenceRelevance = confidenceComponents
    && typeof confidenceComponents.best_evidence_relevance === "number"
    ? confidenceComponents.best_evidence_relevance
    : null;
  const impact = typeof finding.analysis?.impact === "string" && finding.analysis.impact.trim()
    ? finding.analysis.impact.trim()
    : null;
  const observedFact = typeof finding.analysis?.observed_fact === "string" ? finding.analysis.observed_fact : null;
  const gap = typeof finding.analysis?.gap === "string" ? finding.analysis.gap : null;
  const probableCause = typeof finding.analysis?.probable_cause === "string" ? finding.analysis.probable_cause : null;

  return (
    <article className="px-4 py-4 sm:px-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <button type="button" className="min-w-0 flex-1 text-left" onClick={onToggle} aria-expanded={expanded}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={severityTone(finding.severity)} dot>{severityLabels[finding.severity]}</Badge>
            <Badge>{categoryLabels[finding.category] ?? finding.category}</Badge>
            {confidence !== null ? <Badge tone="blue">Confiance de la preuve {relevanceLabel(confidence)}</Badge> : null}
            <Badge>{finding.evidence.length} preuve{finding.evidence.length > 1 ? "s" : ""}</Badge>
          </div>
          <h4 className="mt-2 text-sm font-semibold leading-6 text-foreground sm:text-base">{finding.title}</h4>
          <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">
            {impact || observedFact || finding.description}
          </p>
        </button>

        <Button variant={expanded ? "secondary" : "outline"} size="sm" className="shrink-0 self-start" onClick={onToggle}>
          <Icon name={expanded ? "chevron-down" : "eye"} size={14} className={expanded ? "rotate-180 transition-transform" : undefined} />
          {expanded ? "Refermer" : "Ouvrir le constat"}
        </Button>
      </div>

      {expanded ? (
        <div className="mt-4 border-t border-border pt-4">
          {confidence !== null && confidenceComponents ? (
            <div className="mb-3 rounded-xl border border-border bg-blue-50/40 px-4 py-3 dark:bg-blue-950/10">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                Pourquoi cette confiance ?
              </p>
              <p className="mt-1 text-xs leading-5 text-foreground/85">
                Score de constat fondé sur la qualité des preuves et leur corroboration
                {evidenceCount !== null ? ` · ${evidenceCount} preuve${evidenceCount > 1 ? "s" : ""}` : ""}
                {documentCount !== null ? ` · ${documentCount} document${documentCount > 1 ? "s" : ""}` : ""}
                {yearCount !== null ? ` · ${yearCount} année${yearCount > 1 ? "s" : ""}` : ""}
                {bestEvidenceRelevance !== null ? ` · meilleure pertinence ${relevanceLabel(bestEvidenceRelevance)}` : ""}.
              </p>
            </div>
          ) : null}

          {(observedFact || gap || probableCause || impact) ? (
            <div className="grid gap-2 md:grid-cols-2">
              <AnalysisItem label="Fait observé" value={observedFact} />
              <AnalysisItem label="Écart" value={gap} />
              <AnalysisItem label="Cause probable" value={probableCause} />
              <AnalysisItem label="Impact potentiel" value={impact} />
            </div>
          ) : null}

          <div className="mt-4 rounded-xl border border-border bg-surface px-4 py-3">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Analyse détaillée</p>
            <MarkdownContent content={finding.description} className="mt-2" />
          </div>

          {finding.evidence.length ? (
            <details className="mt-3 rounded-xl border border-border bg-muted/20 px-3.5 py-3">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-xs font-semibold text-foreground">
                <span>{finding.evidence.length} preuve{finding.evidence.length > 1 ? "s" : ""} auditable{finding.evidence.length > 1 ? "s" : ""}</span>
                <span className="inline-flex items-center gap-1 text-primary">Voir les sources <Icon name="chevron-down" size={13} /></span>
              </summary>
              <div className="mt-3 grid gap-2 lg:grid-cols-2">
                {finding.evidence.map((evidence, index) => (
                  <EvidenceSource key={`${finding.id}-evidence-${index}`} evidence={evidence} index={index} />
                ))}
              </div>
            </details>
          ) : (
            <p className="mt-3 text-xs text-muted-foreground">Constat issu de l’état contrôlé du projet, sans extrait documentaire associé.</p>
          )}
        </div>
      ) : null}
    </article>
  );
}
