"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { Button, buttonClassName } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { HorizontalBars, type ChartDatum } from "@/components/ui/charts";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ProjectStatusBadge } from "@/components/ui/status-badge";
import { ApiError } from "@/lib/api/client";
import { listProjects } from "@/lib/api/projects";
import { getLatestQualityDashboard } from "@/lib/api/quality";
import {
  formatDate,
  formatNumber,
  formatPercent,
  readMetricNumber,
} from "@/lib/formatters";
import type { DataQualityDashboard, Project } from "@/types/domain";

interface QualityProjectRow {
  project: Project;
  dashboard: DataQualityDashboard | null;
}

export default function QualityOverviewPage() {
  const [rows, setRows] = useState<QualityProjectRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [limited, setLimited] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const projectsResponse = await listProjects({ page: 1, pageSize: 100 });
      const projects = projectsResponse.data;
      const sampled = projects.slice(0, 12);
      setLimited(projects.length > sampled.length);
      const results = await Promise.allSettled(
        sampled.map((project) => getLatestQualityDashboard(project.id)),
      );
      setRows(sampled.map((project, index) => {
        const result = results[index];
        return {
          project,
          dashboard: result?.status === "fulfilled" ? result.value.data : null,
        };
      }));
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger la vue qualité.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const stats = useMemo(() => {
    const dashboards = rows.flatMap((row) => row.dashboard ? [row.dashboard] : []);
    const scores = dashboards.flatMap((item) => item.latest_run.technical_score === null ? [] : [item.latest_run.technical_score]);
    const average = scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null;
    const alerts = dashboards.reduce((sum, item) => sum + item.open_alerts_count, 0);
    const requiringAttention = dashboards.filter((item) => (item.latest_run.technical_score ?? 0) < 85 || item.open_alerts_count > 0).length;
    const activeDocuments = dashboards.reduce((sum, item) => sum + (readMetricNumber(item.metrics, "active_documents") ?? 0), 0);
    const processedDocuments = dashboards.reduce((sum, item) => sum + (readMetricNumber(item.metrics, "processed_documents") ?? 0), 0);
    const processedRate = activeDocuments ? (processedDocuments / activeDocuments) * 100 : null;
    return { average, alerts, requiringAttention, activeDocuments, processedRate, evaluated: dashboards.length };
  }, [rows]);

  if (loading) return <PageSkeleton />;
  if (error) return <ErrorState description={error} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />;

  const chartData: ChartDatum[] = rows
    .filter((row) => row.dashboard?.latest_run.technical_score !== null && row.dashboard?.latest_run.technical_score !== undefined)
    .sort((a, b) => (b.dashboard?.latest_run.technical_score ?? 0) - (a.dashboard?.latest_run.technical_score ?? 0))
    .map((row) => {
      const score = row.dashboard?.latest_run.technical_score ?? 0;
      return {
        label: row.project.name,
        value: score,
        tone: score >= 85 ? "success" : score >= 65 ? "warning" : "danger",
      };
    });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Vue transverse"
        title="Qualité du portefeuille"
        description="Comparez les derniers snapshots techniques sans modifier le moteur déterministe ni créer de métriques artificielles."
        actions={<Button variant="secondary" onClick={() => void load()}><Icon name="refresh" size={16} />Actualiser</Button>}
      />

      <div className="flex gap-3 rounded-xl border border-primary/[0.15] bg-primary-subtle px-4 py-3 text-xs leading-5 text-primary">
        <Icon name="info" size={17} className="mt-0.5 shrink-0" />
        <p>Cette page agrège les endpoints projet existants. Aucun endpoint global n’a été ajouté au backend. {limited ? "Pour préserver les performances, les 12 premiers projets accessibles sont comparés." : "Tous les projets accessibles chargés sont comparés."}</p>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Projets évalués" value={formatNumber(stats.evaluated)} icon="projects" description={`${rows.length} projet(s) accessible(s)`} />
        <MetricCard label="Score moyen" value={stats.average === null ? "—" : Math.round(stats.average)} icon="quality" tone={stats.average !== null && stats.average < 65 ? "red" : stats.average !== null && stats.average < 85 ? "amber" : "green"} description="Score technique du pipeline" />
        <MetricCard label="À surveiller" value={formatNumber(stats.requiringAttention)} icon="alert" tone={stats.requiringAttention ? "amber" : "green"} description="Score < 85 ou alerte ouverte" />
        <MetricCard label="Alertes ouvertes" value={formatNumber(stats.alerts)} icon="x-circle" tone={stats.alerts ? "red" : "green"} description="Findings élevés ou critiques" />
        <MetricCard label="Traitement global" value={formatPercent(stats.processedRate)} icon="activity" tone="green" description={`${formatNumber(stats.activeDocuments)} document(s) actif(s)`} />
      </section>

      {rows.length === 0 ? (
        <Card>
          <EmptyState icon="quality" title="Aucun projet à comparer" description="La vue transverse s’alimentera lorsque votre compte aura accès à des projets." action={<Link href="/projects" className={buttonClassName()}><Icon name="projects" size={16} />Voir les projets</Link>} />
        </Card>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[0.75fr_1.25fr]">
          <Card>
            <CardHeader title="Classement technique" description="Dernier score disponible par projet." />
            <div className="p-5">{chartData.length ? <HorizontalBars data={chartData} valueFormatter={(value) => `${Math.round(value)}/100`} /> : <EmptyState compact icon="quality" title="Aucun score disponible" description="Lancez une évaluation depuis chaque espace projet." />}</div>
          </Card>

          <Card className="overflow-hidden">
            <CardHeader title="Comparaison des projets" description="Volumes, alertes et dernier état du pipeline." />
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] border-collapse">
                <caption className="sr-only">Comparaison de qualité des projets</caption>
                <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground"><tr><th className="px-5 py-3">Projet</th><th className="px-4 py-3">Statut</th><th className="px-4 py-3">Score</th><th className="px-4 py-3">Documents</th><th className="px-4 py-3">Traitement</th><th className="px-4 py-3">Alertes</th><th className="px-4 py-3">Évalué le</th><th className="w-14 px-4 py-3"><span className="sr-only">Ouvrir</span></th></tr></thead>
                <tbody className="divide-y divide-border">
                  {rows.map(({ project, dashboard }) => {
                    const active = readMetricNumber(dashboard?.metrics, "active_documents");
                    const processed = readMetricNumber(dashboard?.metrics, "processed_ratio_pct");
                    const score = dashboard?.latest_run.technical_score ?? null;
                    return (
                      <tr key={project.id} className="hover:bg-muted/[0.35]">
                        <td className="px-5 py-4"><p className="max-w-56 truncate text-sm font-semibold text-foreground">{project.name}</p><p className="mt-0.5 text-[10px] text-muted-foreground">KB v{project.knowledge_base_version}</p></td>
                        <td className="px-4 py-4"><ProjectStatusBadge status={project.status} /></td>
                        <td className="px-4 py-4"><span className={`text-sm font-semibold tabular-nums ${score === null ? "text-muted-foreground" : score >= 85 ? "text-success-strong" : score >= 65 ? "text-warning-strong" : "text-danger-strong"}`}>{score === null ? "—" : `${Math.round(score)}/100`}</span></td>
                        <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">{formatNumber(active)}</td>
                        <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">{formatPercent(processed)}</td>
                        <td className="px-4 py-4 text-xs font-semibold tabular-nums text-foreground">{dashboard?.open_alerts_count ?? "—"}</td>
                        <td className="px-4 py-4 text-[10px] text-muted-foreground">{formatDate(dashboard?.latest_run.completed_at ?? dashboard?.latest_run.created_at, true)}</td>
                        <td className="px-4 py-4"><Link href={`/projects/${project.id}/quality`} className={buttonClassName("ghost", "icon")} aria-label={`Ouvrir la qualité de ${project.name}`}><Icon name="chevron-right" size={16} /></Link></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
