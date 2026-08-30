"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { triggerBrowserDownload } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import {
  downloadProfessionalReport,
  getProfessionalReportPreview,
  type ProfessionalReportFormat,
} from "@/lib/api/reporting";
import { formatDate } from "@/lib/formatters";
import type { Project } from "@/types/domain";
import type { ProfessionalReportPreview, ReportQualityScore } from "@/types/reporting";

interface PageData {
  project: Project;
  report: ProfessionalReportPreview;
}

function score(value: number | null): string {
  return value === null ? "N/A" : `${Math.round(value)}`;
}

function percent(value: number | null): string {
  return value === null ? "n/a" : `${value.toFixed(1)} %`;
}

function dimensionTone(status: ReportQualityScore["status"]): "green" | "amber" | "red" | "neutral" {
  if (status === "good") return "green";
  if (status === "watch") return "amber";
  if (status === "critical") return "red";
  return "neutral";
}


function findingSeverityLabel(value: string): string {
  if (value === "critical") return "Critique";
  if (value === "high") return "Élevé";
  if (value === "medium") return "Moyen";
  if (value === "low") return "Faible";
  return "Info";
}

function benchmarkStrategyHasSignal(strategy: ProfessionalReportPreview["benchmark"]["strategies"][number]): boolean {
  return [
    strategy.benchmark_score, strategy.precision_at_5, strategy.recall_at_10,
    strategy.mrr, strategy.ndcg_at_10, strategy.hit_rate_at_10,
  ].some((value) => typeof value === "number" && value > 0.0001);
}

function PageSkeleton() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-44 rounded-2xl" />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-28 rounded-2xl" />)}
      </div>
      <Skeleton className="h-[520px] rounded-2xl" />
    </div>
  );
}

export default function ReportsPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [data, setData] = useState<PageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<ProfessionalReportFormat | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, reportResponse] = await Promise.all([
        getProject(projectId),
        getProfessionalReportPreview(projectId),
      ]);
      setData({ project: projectResponse.data, report: reportResponse.data });
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible de préparer le rapport professionnel.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load]);

  const exportReport = useCallback(async (format: ProfessionalReportFormat) => {
    setDownloading(format);
    try {
      const result = await downloadProfessionalReport(projectId, format);
      triggerBrowserDownload(result.blob, result.filename);
      showToast({ title: `Rapport ${format.toUpperCase()} généré`, description: result.filename, variant: "success" });
    } catch (unknownError) {
      showToast({
        title: "Export impossible",
        description: unknownError instanceof Error ? unknownError.message : "Le rapport n’a pas pu être généré.",
        variant: "error",
      });
    } finally {
      setDownloading(null);
    }
  }, [projectId, showToast]);

  const criticalFindings = useMemo(
    () => data?.report.findings.filter((finding) => finding.severity === "critical" || finding.severity === "high").length ?? 0,
    [data],
  );

  if (loading) return <PageSkeleton />;
  if (!data) {
    return (
      <div className="rounded-2xl border border-danger/20 bg-surface p-8 text-center shadow-card">
        <Icon name="alert" size={30} className="mx-auto text-danger" />
        <h1 className="mt-3 text-lg font-semibold">Reporting inaccessible</h1>
        <p className="mt-2 text-sm text-muted-foreground">{error ?? "Une erreur inattendue s’est produite."}</p>
        <Button className="mt-5" variant="outline" onClick={() => void load()}><Icon name="refresh" size={15} /> Réessayer</Button>
      </div>
    );
  }

  const { project, report } = data;
  const benchmark = report.benchmark;
  const actions = report.action_summary;

  return (
    <div className="space-y-4">
      <ProjectHeader
        project={project}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" loading={downloading === "docx"} onClick={() => void exportReport("docx")}>
              <Icon name="download" size={14} /> Word
            </Button>
            <Button size="sm" variant="outline" loading={downloading === "json"} onClick={() => void exportReport("json")}>
              <Icon name="download" size={14} /> JSON
            </Button>
            <Button size="sm" loading={downloading === "pdf"} onClick={() => void exportReport("pdf")}>
              <Icon name="download" size={14} /> Rapport PDF
            </Button>
          </div>
        }
      />

      <div className="rounded-2xl border border-primary/15 bg-primary-subtle/30 px-5 py-4 shadow-card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-primary">
              <Icon name="file" size={15} /> Reporting professionnel
            </div>
            <h2 className="mt-2 text-lg font-semibold text-foreground">Dossier professionnel d’aide à la décision</h2>
            <p className="mt-1 max-w-3xl text-xs leading-5 text-muted-foreground">
              Snapshot déterministe réunissant qualité, constats Agent, plan d’actions, benchmark RAG/LLM et gouvernance. Aucun nouvel appel LLM n’est déclenché pendant l’export.
            </p>
          </div>
          <div className="text-right text-[11px] text-muted-foreground">
            <p className="font-semibold text-foreground">{report.report_version}</p>
            <p>Généré {formatDate(report.generated_at)}</p>
          </div>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Préparation à la décision" value={score(report.decision_readiness_score)} icon="trend" tone={report.decision_readiness_score == null ? "neutral" : report.decision_readiness_score >= 80 ? "green" : "amber"} description="Préparation à la décision" />
        <MetricCard label="Constats prioritaires" value={criticalFindings} icon="alert" tone={criticalFindings > 0 ? "amber" : "green"} description={`${report.findings.length} constat(s) consolidé(s)`} />
        <MetricCard label="Actions en retard" value={actions.overdue} icon="clock" tone={actions.overdue > 0 ? "red" : "green"} description={`${actions.active} action(s) active(s)`} />
        <MetricCard label="Sécurité" value={report.governance.security_score} icon="shield" tone={report.governance.warning_controls > 0 ? "amber" : "green"} description={`${report.governance.warning_controls} warning(s)`} />
      </div>

      <Card>
        <CardHeader title="Synthèse exécutive" description="Conclusion déterministe du snapshot courant, fondée sur les résultats déjà persistés." />
        <div className="grid gap-5 p-5 xl:grid-cols-[1.45fr_0.55fr]">
          <p className="text-sm leading-7 text-foreground">{report.executive_summary}</p>
          <div className="grid grid-cols-2 gap-2 text-xs">
            {[
              ["Technique", report.technical_score],
              ["Documentaire", report.documentary_score],
              ["Métier", report.business_score],
              ["Préparation décision", report.decision_readiness_score],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-xl border border-border bg-muted/20 p-3">
                <p className="text-[10px] uppercase tracking-[0.12em] text-muted-foreground">{String(label)}</p>
                <p className="mt-2 text-xl font-semibold">{score(value as number | null)}<span className="ml-1 text-[10px] font-normal text-muted-foreground">/100</span></p>
              </div>
            ))}
          </div>
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[1fr_1fr]">
        <Card>
          <CardHeader title="Intelligence qualité" description="Dimensions métier et niveau de preuve associé." />
          <div className="divide-y divide-border">
            {report.quality_dimensions.map((dimension) => (
              <div key={dimension.key} className="px-5 py-4">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold">{dimension.label}</p>
                    <p className="mt-1 text-[11px] leading-5 text-muted-foreground">{dimension.explanation}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <Badge tone={dimensionTone(dimension.status)}>{dimension.score === null ? "Non évalué" : `${Math.round(dimension.score)}/100`}</Badge>
                    <span className="text-[10px] text-muted-foreground">{dimension.evidence_count} preuve(s)</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader title="Couverture & gouvernance" description="Périmètre documentaire et posture de sécurité intégrés au rapport." />
          <div className="grid gap-3 p-5 sm:grid-cols-2">
            {[
              ["Documents actifs", report.document_coverage.active_documents],
              ["Documents traités", report.document_coverage.processed_documents],
              ["Chunks", report.document_coverage.total_chunks],
              ["Couverture", percent(report.document_coverage.processing_coverage_pct)],
              ["Contrôles sécurité", report.governance.active_controls],
              ["Audit 24 h", report.governance.audit_events_24h],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-xl border border-border p-3">
                <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{String(label)}</p>
                <p className="mt-2 text-lg font-semibold">{String(value)}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.05fr_0.95fr]">
        <Card>
          <CardHeader title="Constats prioritaires" description="Dernière mission Agent terminée, triée par sévérité." />
          {report.findings.length === 0 ? (
            <div className="px-5 py-10 text-center text-sm text-muted-foreground">Aucun constat Agent disponible.</div>
          ) : (
            <div className="divide-y divide-border">
              {report.findings.map((finding) => (
                <div key={finding.id} className="px-5 py-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={finding.severity === "critical" ? "red" : finding.severity === "high" ? "amber" : "neutral"}>{findingSeverityLabel(finding.severity)}</Badge>
                    <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{finding.category}</span>
                    {finding.confidence !== null ? <Badge tone="blue">Confiance preuve {Math.round(finding.confidence * 100)}%</Badge> : null}
                    <span className="ml-auto text-[10px] text-muted-foreground">{finding.evidence_count} preuve(s)</span>
                  </div>
                  <p className="mt-2 text-sm font-semibold">{finding.title}</p>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">{finding.description}</p>
                  {finding.evidence_sources.length ? <p className="mt-2 text-[10px] text-muted-foreground">Sources : {finding.evidence_sources.join(" · ")}</p> : null}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title="Plan d’actions" description={`${actions.total} action(s) corrective(s) · ${actions.agent_proposals_pending} proposition(s) Agent en attente · ${actions.completion_rate_pct.toFixed(1)} % clôturées`} />
          <div className="grid grid-cols-4 gap-2 border-b border-border p-4 text-center">
            <div><p className="text-lg font-semibold">{actions.active}</p><p className="text-[10px] text-muted-foreground">Actives</p></div>
            <div><p className="text-lg font-semibold text-danger">{actions.overdue}</p><p className="text-[10px] text-muted-foreground">En retard</p></div>
            <div><p className="text-lg font-semibold">{actions.p1_active}</p><p className="text-[10px] text-muted-foreground">P1 actives</p></div>
            <div><p className="text-lg font-semibold text-success">{actions.verified}</p><p className="text-[10px] text-muted-foreground">Vérifiées</p></div>
          </div>
          {report.priority_actions.length === 0 ? (
            <div className="px-5 py-10 text-center text-sm text-muted-foreground">{actions.agent_proposals_pending > 0 ? `Aucune action corrective enregistrée · ${actions.agent_proposals_pending} proposition(s) Agent en attente de validation humaine.` : "Aucune action corrective enregistrée."}</div>
          ) : (
            <div className="divide-y divide-border">
              {report.priority_actions.map((action) => (
                <div key={action.id} className="px-5 py-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={action.priority === "p1" ? "red" : action.priority === "p2" ? "amber" : "neutral"}>{action.priority.toUpperCase()}</Badge>
                    <Badge tone={action.overdue ? "red" : "neutral"}>{action.overdue ? "En retard" : action.status}</Badge>
                    {action.due_date ? <span className="ml-auto text-[10px] text-muted-foreground">Échéance {action.due_date}</span> : null}
                  </div>
                  <p className="mt-2 text-sm font-semibold">{action.title}</p>
                  <p className="mt-1 text-[11px] text-muted-foreground">{action.owner ?? "Responsable non assigné"} · {action.closure_evidence_count} preuve(s) de clôture</p>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Benchmark RAG / LLM"
          description={benchmark.run_id ? `${benchmark.suite_name ?? "Benchmark"} · ${benchmark.case_count} cas` : "Aucun benchmark terminé"}
          action={benchmark.recommended_strategy ? <Badge tone={benchmark.case_count < 5 ? "amber" : "green"}>{benchmark.case_count < 5 ? `Meilleure sur benchmark limité (${benchmark.case_count} cas)` : "Meilleure sur ce benchmark"} : {benchmark.recommended_strategy}</Badge> : benchmark.strategies.length > 0 && !benchmark.strategies.some(benchmarkStrategyHasSignal) ? <Badge tone="amber">Benchmark non concluant</Badge> : undefined}
        />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse text-xs">
            <thead className="bg-muted/50 text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
              <tr><th className="px-5 py-3">Stratégie</th><th className="px-4 py-3">Score</th><th className="px-4 py-3">Precision@5</th><th className="px-4 py-3">Recall@10</th><th className="px-4 py-3">MRR</th><th className="px-4 py-3">nDCG@10</th><th className="px-4 py-3">Hit@10</th><th className="px-4 py-3">Latence</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {benchmark.strategies.length === 0 ? (
                <tr><td colSpan={8} className="px-5 py-8 text-center text-muted-foreground">Aucune métrique Retrieval disponible.</td></tr>
              ) : benchmark.strategies.map((strategy) => (
                <tr key={strategy.strategy}>
                  <td className="px-5 py-4 font-semibold">{strategy.label} {strategy.recommended ? <Badge tone="green">Meilleure ici</Badge> : null}</td>
                  <td className="px-4 py-4">{percent(strategy.benchmark_score)}</td>
                  <td className="px-4 py-4">{percent(strategy.precision_at_5)}</td>
                  <td className="px-4 py-4">{percent(strategy.recall_at_10)}</td>
                  <td className="px-4 py-4">{percent(strategy.mrr)}</td>
                  <td className="px-4 py-4">{percent(strategy.ndcg_at_10)}</td>
                  <td className="px-4 py-4">{percent(strategy.hit_rate_at_10)}</td>
                  <td className="px-4 py-4">{strategy.avg_latency_ms === null ? "n/a" : `${strategy.avg_latency_ms.toFixed(0)} ms`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="grid gap-2 border-t border-border p-4 sm:grid-cols-4">
          <div className="rounded-xl bg-muted/30 p-3"><p className="text-[10px] text-muted-foreground">Groundedness</p><p className="mt-1 font-semibold">{percent(benchmark.grounded_rate_pct)}</p></div>
          <div className="rounded-xl bg-muted/30 p-3"><p className="text-[10px] text-muted-foreground">Couverture citations</p><p className="mt-1 font-semibold">{percent(benchmark.citation_coverage_pct)}</p></div>
          <div className="rounded-xl bg-muted/30 p-3"><p className="text-[10px] text-muted-foreground">Intégrité citations</p><p className="mt-1 font-semibold">{percent(benchmark.citation_integrity_pct)}</p></div>
          <div className="rounded-xl bg-muted/30 p-3"><p className="text-[10px] text-muted-foreground">Proxy hallucination</p><p className="mt-1 font-semibold">{percent(benchmark.hallucination_proxy_pct)}</p></div>
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Limites du snapshot" description="Points qui réduisent la portée des conclusions et restent visibles dans les exports." />
          <div className="space-y-2 p-5 text-xs leading-5 text-muted-foreground">
            {report.limitations.length === 0 ? <p>Aucune limitation majeure détectée.</p> : report.limitations.map((item, index) => <p key={`${index}-${item}`}>• {item}</p>)}
          </div>
        </Card>
        <Card>
          <CardHeader title="Formats de livraison" description="Les trois exports reposent sur exactement le même snapshot serveur." />
          <div className="grid gap-3 p-5 sm:grid-cols-3">
            <button type="button" onClick={() => void exportReport("pdf")} className="rounded-xl border border-border p-4 text-left transition hover:border-primary/30 hover:bg-primary-subtle">
              <Icon name="file" size={20} className="text-primary" /><p className="mt-3 text-sm font-semibold">PDF</p><p className="mt-1 text-[11px] text-muted-foreground">Présentation et comité de décision.</p>
            </button>
            <button type="button" onClick={() => void exportReport("docx")} className="rounded-xl border border-border p-4 text-left transition hover:border-primary/30 hover:bg-primary-subtle">
              <Icon name="edit" size={20} className="text-primary" /><p className="mt-3 text-sm font-semibold">Word</p><p className="mt-1 text-[11px] text-muted-foreground">Livrable éditable et partageable.</p>
            </button>
            <button type="button" onClick={() => void exportReport("json")} className="rounded-xl border border-border p-4 text-left transition hover:border-primary/30 hover:bg-primary-subtle">
              <Icon name="database" size={20} className="text-primary" /><p className="mt-3 text-sm font-semibold">JSON</p><p className="mt-1 text-[11px] text-muted-foreground">Audit, intégration et reproductibilité.</p>
            </button>
          </div>
        </Card>
      </div>
    </div>
  );
}
