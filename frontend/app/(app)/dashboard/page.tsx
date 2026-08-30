"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { buttonClassName, Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { DonutChart, HorizontalBars, type ChartDatum } from "@/components/ui/charts";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ProcessingStatusBadge, ProjectStatusBadge } from "@/components/ui/status-badge";
import { listDocuments } from "@/lib/api/documents";
import { ApiError } from "@/lib/api/client";
import { listProjects } from "@/lib/api/projects";
import { getLatestQualityDashboard } from "@/lib/api/quality";
import {
  documentTypeLabels,
  formatDate,
  formatNumber,
  formatPercent,
  formatRelativeDate,
  roleLabels,
} from "@/lib/formatters";
import type { DataQualityDashboard, Project, ProjectDocument } from "@/types/domain";

interface DashboardData {
  projects: Project[];
  totalProjects: number;
  documents: Array<ProjectDocument & { projectName: string }>;
  totalDocuments: number;
  processedDocuments: number;
  failedDocuments: number;
  qualities: Array<{ project: Project; dashboard: DataQualityDashboard }>;
}

export default function DashboardPage() {
  const { user, canCreateProject } = useAuth();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const projectResponse = await listProjects({ page: 1, pageSize: 100 });
      const projects = projectResponse.data;
      const sampled = projects.slice(0, 12);
      const [documentResults, qualityResults] = await Promise.all([
        Promise.allSettled(sampled.map((project) => listDocuments(project.id, { page: 1, pageSize: 100 }))),
        Promise.allSettled(sampled.map((project) => getLatestQualityDashboard(project.id))),
      ]);

      let totalDocuments = 0;
      let processedDocuments = 0;
      let failedDocuments = 0;
      const documents: DashboardData["documents"] = [];
      documentResults.forEach((result, index) => {
        if (result.status !== "fulfilled") return;
        const project = sampled[index];
        if (!project) return;
        totalDocuments += Number(result.value.meta.total ?? result.value.data.length);
        processedDocuments += result.value.data.filter((document) => document.version.processing_status === "processed").length;
        failedDocuments += result.value.data.filter((document) => document.version.processing_status === "failed").length;
        documents.push(...result.value.data.map((document) => ({ ...document, projectName: project.name })));
      });
      const qualities: DashboardData["qualities"] = [];
      qualityResults.forEach((result, index) => {
        const project = sampled[index];
        if (result.status === "fulfilled" && project) qualities.push({ project, dashboard: result.value.data });
      });

      setData({
        projects,
        totalProjects: Number(projectResponse.meta.total ?? projects.length),
        documents: documents.sort((a, b) => +new Date(b.updated_at) - +new Date(a.updated_at)),
        totalDocuments,
        processedDocuments,
        failedDocuments,
        qualities,
      });
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger le tableau de bord.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = useMemo(() => {
    const activeProjects = data?.projects.filter((project) => project.status === "active").length ?? 0;
    const scores = data?.qualities
      .map(({ dashboard }) => dashboard.latest_run.technical_score)
      .filter((score): score is number => score !== null) ?? [];
    const averageScore = scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null;
    const alerts = data?.qualities.reduce((sum, item) => sum + item.dashboard.open_alerts_count, 0) ?? 0;
    const processedRate = data?.totalDocuments ? (data.processedDocuments / data.totalDocuments) * 100 : null;
    return { activeProjects, averageScore, alerts, processedRate };
  }, [data]);

  if (loading) return <PageSkeleton />;
  if (error || !data) {
    return <ErrorState description={error ?? "Une erreur inattendue s’est produite."} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />;
  }

  const documentTypeCounts: Record<string, number> = {};
  for (const document of data.documents) {
    documentTypeCounts[document.document_type] = (documentTypeCounts[document.document_type] ?? 0) + 1;
  }
  const documentChart: ChartDatum[] = Object.entries(documentTypeCounts)
    .sort(([, a], [, b]) => b - a)
    .slice(0, 6)
    .map(([type, value], index) => ({
      label: documentTypeLabels[type as keyof typeof documentTypeLabels] ?? type,
      value,
      tone: (["primary", "success", "warning", "purple", "danger", "neutral"] as const)[index % 6],
    }));
  const processingChart: ChartDatum[] = [
    { label: "Traités", value: data.processedDocuments, tone: "success" },
    { label: "En échec", value: data.failedDocuments, tone: "danger" },
    { label: "À traiter", value: Math.max(0, data.totalDocuments - data.processedDocuments - data.failedDocuments), tone: "warning" },
  ];

  return (
    <div className="space-y-7">
      <header className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 px-5 py-6 text-white shadow-card sm:px-7 sm:py-8">
        <div className="absolute -right-20 -top-28 h-72 w-72 rounded-full bg-blue-500/[0.15] blur-3xl" aria-hidden="true" />
        <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-3xl">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-white/10 bg-white/[0.05] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.15em] text-blue-200">Pilotage qualité</span>
              {user ? <span className="text-xs text-slate-400">{roleLabels[user.role]}</span> : null}
            </div>
            <h1 className="mt-4 text-2xl font-semibold tracking-tight sm:text-3xl">Bonjour {user?.full_name.split(" ")[0]}, votre espace est prêt.</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">Surveillez les documents, lancez les contrôles déterministes et concentrez l’équipe sur les anomalies réellement actionnables.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {canCreateProject ? (
              <Link href="/projects?create=1" className={buttonClassName("secondary", "md", "border-white/[0.15] bg-white text-slate-950 hover:bg-slate-100")}>
                <Icon name="plus" size={17} /> Nouveau projet
              </Link>
            ) : null}
            <Link href="/projects" className={buttonClassName("ghost", "md", "border-white/10 bg-white/[0.04] text-white hover:bg-white/10 hover:text-white")}>
              Voir les projets <Icon name="arrow-up-right" size={16} />
            </Link>
          </div>
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5" aria-label="Indicateurs clés">
        <MetricCard label="Projets accessibles" value={formatNumber(data.totalProjects)} icon="projects" description={`${metrics.activeProjects} projet(s) actif(s)`} />
        <MetricCard label="Documents suivis" value={formatNumber(data.totalDocuments)} icon="file" tone="neutral" description="Agrégation des projets récents" />
        <MetricCard label="Taux de traitement" value={formatPercent(metrics.processedRate)} icon="activity" tone="green" description={`${formatNumber(data.processedDocuments)} document(s) traité(s)`} />
        <MetricCard label="Score technique moyen" value={metrics.averageScore === null ? "—" : `${Math.round(metrics.averageScore)}`} icon="quality" tone={metrics.averageScore !== null && metrics.averageScore < 65 ? "red" : metrics.averageScore !== null && metrics.averageScore < 85 ? "amber" : "green"} description="Score pipeline, pas conformité métier" />
        <MetricCard label="Alertes ouvertes" value={formatNumber(metrics.alerts)} icon="alert" tone={metrics.alerts > 0 ? "red" : "green"} description="Anomalies de sévérité élevée" />
      </section>

      {data.projects.length === 0 ? (
        <Card>
          <EmptyState
            icon="folder"
            title="Aucun projet accessible"
            description={canCreateProject ? "Créez votre premier projet pour centraliser les documents et lancer une évaluation technique." : "Votre compte n’est encore rattaché à aucun projet accessible. Contactez un chef de projet ou un administrateur."}
            action={canCreateProject ? <Link href="/projects?create=1" className={buttonClassName()}><Icon name="plus" size={16} />Créer un projet</Link> : undefined}
          />
        </Card>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[1.35fr_0.85fr]">
          <Card className="min-w-0">
            <CardHeader title="Projets récents" description="Activité et dernier état des espaces accessibles." action={<Link href="/projects" className="text-xs font-semibold text-primary hover:underline">Voir tout</Link>} />
            <div className="divide-y divide-border">
              {data.projects.filter((project) => project.status !== "archived").slice(0, 5).map((project) => {
                const quality = data.qualities.find((item) => item.project.id === project.id)?.dashboard;
                return (
                  <Link key={project.id} href={`/projects/${project.id}`} className="group flex items-center gap-4 px-5 py-4 transition hover:bg-muted/[0.55]">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-primary-subtle text-primary"><Icon name="folder" size={18} /></span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-semibold text-foreground group-hover:text-primary">{project.name}</p>
                        <ProjectStatusBadge status={project.status} />
                      </div>
                      <p className="mt-1 truncate text-xs text-muted-foreground">Mis à jour {formatRelativeDate(project.updated_at)}</p>
                    </div>
                    <div className="hidden text-right sm:block">
                      <p className="text-sm font-semibold tabular-nums text-foreground">{quality?.latest_run.technical_score === null || quality?.latest_run.technical_score === undefined ? "—" : Math.round(quality.latest_run.technical_score)}</p>
                      <p className="text-[10px] text-muted-foreground">score technique</p>
                    </div>
                    <Icon name="chevron-right" size={16} className="text-muted-foreground transition group-hover:translate-x-0.5 group-hover:text-primary" />
                  </Link>
                );
              })}
            </div>
          </Card>

          <Card>
            <CardHeader title="État du traitement" description="Répartition actuelle des versions documentaires." />
            <div className="p-5">
              <DonutChart data={processingChart} center={<div><p className="text-2xl font-semibold tabular-nums">{data.totalDocuments}</p><p className="text-[10px] text-muted-foreground">documents</p></div>} />
            </div>
          </Card>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Documents par type" description="Distribution des documents importés sur les projets chargés." />
          <div className="p-5">
            {documentChart.length ? <HorizontalBars data={documentChart} /> : <EmptyState compact icon="file" title="Aucune donnée documentaire" description="Importez des documents pour afficher leur distribution." />}
          </div>
        </Card>

        <Card>
          <CardHeader title="Activité documentaire récente" description="Dernières versions importées ou mises à jour." />
          {data.documents.length ? (
            <div className="divide-y divide-border">
              {data.documents.slice(0, 6).map((document) => (
                <Link key={`${document.id}-${document.current_version}`} href={`/projects/${document.project_id}/documents`} className="flex items-center gap-3 px-5 py-3.5 transition hover:bg-muted/[0.55]">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-border bg-muted text-muted-foreground"><Icon name="file" size={16} /></span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-semibold text-foreground">{document.original_filename}</p>
                    <p className="mt-0.5 truncate text-[10px] text-muted-foreground">{document.projectName} · v{document.current_version} · {formatDate(document.updated_at, true)}</p>
                  </div>
                  <ProcessingStatusBadge status={document.version.processing_status} />
                </Link>
              ))}
            </div>
          ) : (
            <EmptyState compact icon="file" title="Aucune activité récente" description="Les imports et traitements récents apparaîtront ici." />
          )}
        </Card>
      </div>

      <Card className="overflow-hidden border-primary/10 bg-gradient-to-r from-primary-subtle to-surface">
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
          <div className="flex items-start gap-4">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-primary text-white shadow-brand"><Icon name="sparkles" size={20} /></span>
            <div>
              <h2 className="text-sm font-semibold text-foreground">Analyse décisionnelle intégrée</h2>
              <p className="mt-1 max-w-3xl text-xs leading-5 text-muted-foreground">Les projets peuvent désormais enchaîner traitement, qualité, RAG, analyse IA, benchmark, actions et reporting tout en conservant des validations humaines.</p>
            </div>
          </div>
          <span className="shrink-0 rounded-full border border-primary/[0.15] bg-surface px-3 py-1.5 text-[11px] font-semibold text-primary">Workflow intégré</span>
        </div>
      </Card>
    </div>
  );
}
