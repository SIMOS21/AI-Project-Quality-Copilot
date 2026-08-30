"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { DonutChart, HorizontalBars, ScoreRing, type ChartDatum } from "@/components/ui/charts";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import {
  FindingStatusBadge,
  QualityRunStatusBadge,
  SeverityBadge,
} from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, triggerBrowserDownload } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import {
  acknowledgeAlert,
  createQualityRun,
  downloadQualityReport,
  getLatestQualityDashboard,
  listAlerts,
  listFindings,
  listQualityRuns,
} from "@/lib/api/quality";
import {
  dimensionLabels,
  documentTypeLabels,
  formatBytes,
  formatDate,
  formatNumber,
  formatPercent,
  readMetricNumber,
  readMetricRecord,
} from "@/lib/formatters";
import type {
  DataQualityAlert,
  DataQualityDashboard,
  DataQualityDimension,
  DataQualityFinding,
  DataQualityFindingStatus,
  DataQualityRun,
  DataQualitySeverity,
  Project,
} from "@/types/domain";

interface QualityPageData {
  project: Project;
  dashboard: DataQualityDashboard | null;
  runs: DataQualityRun[];
  findings: DataQualityFinding[];
  alerts: DataQualityAlert[];
}

function readMetricObject(
  metrics: Record<string, unknown> | null | undefined,
  key: string,
): Record<string, unknown> {
  const value = metrics?.[key];
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function readObjectNumber(value: Record<string, unknown>, key: string): number | null {
  const item = value[key];
  return typeof item === "number" && Number.isFinite(item) ? item : null;
}

function qualityMeasurementLabel(finding: DataQualityFinding): string | null {
  const measured = finding.measured_value ?? {};
  const threshold = finding.threshold ?? {};

  const number = (record: Record<string, unknown>, key: string): number | null => {
    const value = record[key];
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  };

  if (finding.rule_code === "DQ_INGESTION_ERROR_RATE") {
    const events = number(measured, "event_count");
    const errors = number(measured, "error_count");
    const rate = number(measured, "error_rate_pct");
    const maximum = number(threshold, "maximum_error_rate_pct");
    const windowDays = number(measured, "window_days") ?? number(threshold, "window_days");
    if (events !== null || errors !== null || rate !== null || maximum !== null) {
      return `${errors ?? "—"} erreur(s) / ${events ?? "—"} événement(s) · ${formatPercent(rate, 1)} · seuil ≤ ${formatPercent(maximum, 1)}${windowDays !== null ? ` · fenêtre ${formatNumber(windowDays)} j` : ""}`;
    }
  }

  if (finding.rule_code === "DQ_PROCESSING_FAILURE_RATE") {
    const documents = number(measured, "current_versions") ?? number(measured, "document_count");
    const failures = number(measured, "failed_versions") ?? number(measured, "failed_count") ?? number(measured, "failure_count");
    const rate = number(measured, "failure_rate_pct");
    const maximum = number(threshold, "maximum_failure_rate_pct") ?? number(threshold, "maximum_processing_failure_rate_pct");
    if (documents !== null || failures !== null || rate !== null || maximum !== null) {
      return `${failures ?? "—"} échec(s) / ${documents ?? "—"} document(s) · ${formatPercent(rate, 1)} · seuil ≤ ${formatPercent(maximum, 1)}`;
    }
  }

  const measuredEntries = Object.entries(measured);
  const thresholdEntries = Object.entries(threshold);
  if (!measuredEntries.length && !thresholdEntries.length) return null;

  const compact = (entries: [string, unknown][]) => entries
    .filter(([, value]) => typeof value === "number" || typeof value === "string" || typeof value === "boolean")
    .slice(0, 3)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(" · ");

  const measuredText = compact(measuredEntries);
  const thresholdText = compact(thresholdEntries);
  if (!measuredText && !thresholdText) return null;
  return [measuredText && `mesure ${measuredText}`, thresholdText && `seuil ${thresholdText}`].filter(Boolean).join(" · ");
}

const businessStatusLabels: Record<string, string> = {
  not_assessed: "Non évalué",
  low: "Faible",
  moderate: "Modéré",
  high: "Élevé",
  very_high: "Très élevé",
};

export default function ProjectQualityPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [data, setData] = useState<QualityPageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [findingStatus, setFindingStatus] = useState<DataQualityFindingStatus | "">("");
  const [severity, setSeverity] = useState<DataQualitySeverity | "">("");
  const [dimension, setDimension] = useState<DataQualityDimension | "">("");
  const [findingsLoading, setFindingsLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const projectResponse = await getProject(projectId);
      const dashboardResponse = await getLatestQualityDashboard(projectId).catch((qualityError: unknown) => {
        if (qualityError instanceof ApiError && qualityError.status === 404) return null;
        throw qualityError;
      });
      const runsResponse = await listQualityRuns(projectId, 1, 20);
      const alertsResponse = await listAlerts(projectId, { pageSize: 100 }).catch(() => null);
      setData({
        project: projectResponse.data,
        dashboard: dashboardResponse?.data ?? null,
        runs: runsResponse.data,
        findings: [],
        alerts: alertsResponse?.data ?? [],
      });
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger la qualité du projet.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const activeRunId = data?.dashboard?.latest_run.id ?? data?.runs[0]?.id ?? null;

  const loadFindings = useCallback(async () => {
    if (!activeRunId) return;
    setFindingsLoading(true);
    try {
      const response = await listFindings(projectId, activeRunId, {
        pageSize: 100,
        status: findingStatus,
        severity,
        dimension,
      });
      setData((current) => current ? { ...current, findings: response.data } : current);
    } catch (unknownError) {
      showToast({ title: "Filtrage impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setFindingsLoading(false);
    }
  }, [activeRunId, dimension, findingStatus, projectId, severity, showToast]);

  useEffect(() => {
    if (activeRunId) void loadFindings();
  }, [activeRunId, loadFindings]);

  async function runAssessment() {
    setRunning(true);
    try {
      const response = await createQualityRun(projectId);
      showToast({
        title: "Évaluation terminée",
        description: `Score technique : ${response.data.technical_score ?? "indisponible"}/100.`,
        variant: "success",
      });
      await load();
    } catch (unknownError) {
      showToast({ title: "Évaluation impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setRunning(false);
    }
  }

  async function downloadReport() {
    const run = data?.dashboard?.latest_run ?? data?.runs[0];
    if (!run) return;
    setDownloading(true);
    try {
      const result = await downloadQualityReport(projectId, run.id);
      triggerBrowserDownload(result.blob, result.filename);
      showToast({ title: "Rapport JSON téléchargé", variant: "success" });
    } catch (unknownError) {
      showToast({ title: "Téléchargement impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setDownloading(false);
    }
  }

  async function handleAcknowledge(alertId: string) {
    setAcknowledging(alertId);
    try {
      const response = await acknowledgeAlert(projectId, alertId);
      setData((current) => current ? {
        ...current,
        alerts: current.alerts.map((alert) => alert.id === alertId ? response.data : alert),
        dashboard: current.dashboard ? {
          ...current.dashboard,
          open_alerts_count: Math.max(0, current.dashboard.open_alerts_count - 1),
        } : null,
      } : current);
      showToast({ title: "Alerte acquittée", variant: "success" });
    } catch (unknownError) {
      showToast({ title: "Action impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setAcknowledging(null);
    }
  }

  if (loading) return <PageSkeleton />;
  if (error || !data) {
    return <ErrorState title="Tableau qualité inaccessible" description={error ?? "Une erreur inattendue s’est produite."} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />;
  }

  const dashboard = data.dashboard;
  const run = dashboard?.latest_run ?? data.runs[0] ?? null;
  const metrics = dashboard?.metrics ?? run?.metrics ?? {};
  const score = run?.technical_score ?? null;
  const processingCounts = readMetricRecord(metrics, "processing_status_counts");
  const documentTypes = readMetricRecord(metrics, "document_type_counts");
  const statusDistribution: ChartDatum[] = run ? [
    { label: "Réussis", value: run.passed_checks, tone: "success" },
    { label: "Avertissements", value: run.warning_checks, tone: "warning" },
    { label: "Échecs", value: run.failed_checks, tone: "danger" },
  ] : [];
  const documentTypeChart: ChartDatum[] = Object.entries(documentTypes).map(([key, value], index) => ({
    label: documentTypeLabels[key as keyof typeof documentTypeLabels] ?? key,
    value,
    tone: (["primary", "success", "warning", "purple", "danger", "neutral"] as const)[index % 6],
  }));
  const openAlerts = data.alerts.filter((alert) => alert.status === "open");
  const activeDocuments = readMetricNumber(metrics, "active_documents");
  const processedRatio = readMetricNumber(metrics, "processed_ratio_pct");
  const staleDocuments = readMetricNumber(metrics, "stale_documents");
  const ingestionEvents = readMetricRecord(metrics, "ingestion_events");
  const processingFailureRate = activeDocuments === null
    ? null
    : activeDocuments > 0
      ? ((processingCounts.failed ?? 0) / activeDocuments) * 100
      : 0;
  const ingestionTotal = Object.values(ingestionEvents).reduce((sum, value) => sum + value, 0);
  const ingestionFailures = (ingestionEvents.failed ?? 0) + (ingestionEvents.rejected ?? 0);
  const ingestionFailureRate = Object.keys(ingestionEvents).length === 0
    ? null
    : ingestionTotal > 0
      ? (ingestionFailures / ingestionTotal) * 100
      : 0;
  const businessSignal = readMetricObject(metrics, "business_attention_signal");
  const businessCategories = readMetricRecord(businessSignal, "category_counts");
  const businessAttention = readObjectNumber(businessSignal, "attention_index");
  const businessCoverage = readObjectNumber(businessSignal, "document_coverage_pct");
  const businessStatus = typeof businessSignal.status === "string"
    ? businessSignal.status
    : "not_assessed";

  return (
    <div className="space-y-6">
      <ProjectHeader
        project={data.project}
        actions={
          <>
            {run ? <Button variant="secondary" onClick={() => void downloadReport()} loading={downloading}><Icon name="download" size={16} />Rapport JSON</Button> : null}
            <Button onClick={() => void runAssessment()} loading={running} disabled={data.project.status === "archived"}><Icon name="play" size={15} />{run ? "Relancer l’évaluation" : "Lancer l’évaluation"}</Button>
          </>
        }
      />

      <div className="flex gap-3 rounded-xl border border-primary/[0.15] bg-primary-subtle px-4 py-3 text-xs leading-5 text-primary">
        <Icon name="info" size={17} className="mt-0.5 shrink-0" />
        <p><strong>Deux lectures séparées.</strong> Le score technique mesure le fonctionnement du pipeline. L’indice d’attention métier repère uniquement des signaux documentaires à revoir ; il ne constitue ni une décision de conformité ni une note de réussite du projet.</p>
      </div>

      {run ? (
        <Card className="overflow-hidden">
          <CardHeader
            title="Signal métier documentaire"
            description="Indicateur heuristique distinct du score technique : une valeur élevée signifie que davantage de preuves de risques, retards, gouvernance ou restructuration doivent être revues."
            action={<span className="rounded-full border border-warning/20 bg-warning-subtle px-2.5 py-1 text-[10px] font-semibold text-warning-strong">{businessStatusLabels[businessStatus] ?? businessStatus}</span>}
          />
          <div className="grid gap-4 p-5 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Indice d’attention" value={businessAttention === null ? "—" : `${Math.round(businessAttention)}/100`} icon="alert" tone={businessAttention !== null && businessAttention >= 50 ? "red" : "amber"} description="Plus haut = revue métier accrue" />
            <MetricCard label="Couverture des signaux" value={formatPercent(businessCoverage)} icon="file" tone="blue" description={`${formatNumber(readObjectNumber(businessSignal, "documents_with_signals"))} document(s)`} />
            <MetricCard label="Risques" value={formatNumber(businessCategories.risk)} icon="quality" tone="amber" description="Mentions documentaires" />
            <MetricCard label="Retards" value={formatNumber(businessCategories.delay)} icon="clock" tone="amber" description="Mentions documentaires" />
            <MetricCard label="Gouvernance" value={formatNumber(businessCategories.governance)} icon="user" tone="blue" description="Rôles et responsabilités" />
            <MetricCard label="Restructurations" value={formatNumber(businessCategories.restructuring)} icon="refresh" tone="neutral" description="Modifications et réallocations" />
            <MetricCard label="Cibles et résultats" value={formatNumber(businessCategories.target_result)} icon="trend" tone="green" description="Atteinte, écart ou résultat partiel" />
          </div>
          <p className="border-t border-border px-5 py-3 text-[11px] leading-5 text-muted-foreground">Cet indice est transparent et déterministe. Il indique où concentrer la revue humaine, mais ne conclut pas qu’un projet est conforme, réussi ou en échec.</p>
        </Card>
      ) : null}

      {!run ? (
        <Card>
          <EmptyState
            icon="quality"
            title="Aucune évaluation technique"
            description="Lancez les contrôles déterministes pour mesurer la complétude, l’unicité, la fraîcheur, la validité et la fiabilité du pipeline."
            action={<Button onClick={() => void runAssessment()} loading={running} disabled={data.project.status === "archived"}><Icon name="play" size={15} />Lancer la première évaluation</Button>}
          />
        </Card>
      ) : (
        <>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <MetricCard label="Documents actifs" value={formatNumber(activeDocuments)} icon="file" description={`${formatNumber(readMetricNumber(metrics, "processed_documents"))} traité(s)`} />
            <MetricCard label="Taux de traitement" value={formatPercent(processedRatio)} icon="activity" tone="green" description={`${formatNumber(readMetricNumber(metrics, "total_chunks"))} chunks`} />
            <MetricCard label="Documents obsolètes" value={formatNumber(staleDocuments)} icon="clock" tone={staleDocuments && staleDocuments > 0 ? "amber" : "green"} description={`Seuil : ${formatNumber(Number(run.thresholds.freshness_days ?? 0))} jours`} />
            <MetricCard label="Échecs de traitement" value={formatPercent(processingFailureRate, 1)} icon="x-circle" tone={processingFailureRate !== null && processingFailureRate > 0 ? "red" : "green"} description={`${processingCounts.failed ?? 0} version(s) en échec`} />
            <MetricCard label="Alertes ouvertes" value={formatNumber(dashboard?.open_alerts_count ?? openAlerts.length)} icon="alert" tone={openAlerts.length > 0 ? "red" : "green"} description="Findings élevés ou critiques" />
          </section>

          <div className="grid gap-5 xl:grid-cols-[0.8fr_1.2fr]">
            <Card>
              <CardHeader title="Score technique" description={`Dernière exécution : ${formatDate(run.completed_at ?? run.created_at, true)}`} action={<QualityRunStatusBadge status={run.status} />} />
              <div className="flex flex-col items-center p-6">
                <ScoreRing score={score} label="Score technique du pipeline" />
                <p className="mt-3 max-w-xs text-center text-xs leading-5 text-muted-foreground">{score !== null && score >= 85 ? "Pipeline sain. Maintenez la fraîcheur et surveillez les alertes." : score !== null && score >= 65 ? "Qualité intermédiaire. Traitez les avertissements avant les prochaines analyses." : "Des contrôles importants nécessitent une action prioritaire."}</p>
                <div className="mt-5 w-full border-t border-border pt-5"><DonutChart data={statusDistribution} center={<div><p className="text-xl font-semibold">{run.total_checks}</p><p className="text-[10px] text-muted-foreground">contrôles</p></div>} /></div>
              </div>
            </Card>

            <Card>
              <CardHeader title="Indicateurs de fiabilité" description="Mesures issues du snapshot déterministe de la dernière exécution." />
              <div className="grid gap-4 p-5 sm:grid-cols-2">
                {[
                  ["Volume brut", formatBytes(readMetricNumber(metrics, "total_raw_bytes") ?? 0), "database"],
                  ["Taille moyenne", formatBytes(readMetricNumber(metrics, "average_raw_file_size_bytes") ?? 0), "file"],
                  ["Chunks extraits", formatNumber(readMetricNumber(metrics, "total_chunks")), "layers"],
                  ["Caractères extraits", formatNumber(readMetricNumber(metrics, "total_chunk_characters")), "activity"],
                  ["Doublons binaires", formatNumber(readMetricNumber(metrics, "duplicate_checksum_groups")), "copy"],
                  ["Doublons de contenu", formatNumber(readMetricNumber(metrics, "duplicate_content_groups")), "copy"],
                  ["Erreur d’ingestion", formatPercent(ingestionFailureRate, 1), "alert"],
                  ["Fenêtre d’événements", `${formatNumber(readObjectNumber(run?.thresholds ?? {}, "event_window_days") ?? readMetricNumber(metrics, "event_window_days"))} jours`, "clock"],
                ].map(([label, value, icon]) => (
                  <div key={String(label)} className="flex items-center gap-3 rounded-xl border border-border bg-muted/30 p-3.5">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-surface text-primary shadow-sm"><Icon name={icon as "database" | "file" | "layers" | "activity" | "copy" | "alert" | "clock"} size={16} /></span>
                    <div className="min-w-0"><p className="truncate text-[10px] font-medium uppercase tracking-wide text-muted-foreground">{label}</p><p className="mt-1 truncate text-sm font-semibold tabular-nums text-foreground">{value}</p></div>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader title="Documents par classification" description="Répartition des documents actifs évalués." />
              <div className="p-5">{documentTypeChart.length ? <HorizontalBars data={documentTypeChart} /> : <EmptyState compact icon="file" title="Aucune distribution" description="Aucune donnée de type documentaire dans le dernier snapshot." />}</div>
            </Card>
            <Card>
              <CardHeader title="Historique des évaluations" description="Snapshots techniques immuables du projet." />
              <div className="divide-y divide-border">
                {data.runs.slice(0, 6).map((item) => (
                  <div key={item.id} className="flex items-center gap-3 px-5 py-3.5">
                    <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg ${item.status === "completed" ? "bg-success-subtle text-success-strong" : item.status === "failed" ? "bg-danger-subtle text-danger" : "bg-primary-subtle text-primary"}`}><Icon name={item.status === "completed" ? "check-circle" : item.status === "failed" ? "alert" : "activity"} size={16} /></span>
                    <div className="min-w-0 flex-1"><p className="text-xs font-semibold text-foreground">Score {item.technical_score === null ? "indisponible" : `${Math.round(item.technical_score)}/100`}</p><p className="mt-0.5 text-[10px] text-muted-foreground">{formatDate(item.created_at, true)} · {item.total_checks} contrôle(s)</p></div>
                    <QualityRunStatusBadge status={item.status} />
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <Card className="overflow-hidden">
            <CardHeader
              title="Résultats des contrôles"
              description={`${data.findings.length} finding(s) affiché(s) pour la dernière exécution.`}
              action={findingsLoading ? <span className="h-4 w-4 animate-spin rounded-full border-2 border-primary/20 border-r-primary" /> : undefined}
            />
            <div className="flex flex-col gap-2 border-b border-border bg-muted/[0.35] p-4 sm:flex-row sm:px-5">
              <Select value={findingStatus} onChange={(event) => setFindingStatus(event.target.value as DataQualityFindingStatus | "")} className="sm:w-44" aria-label="Filtrer les résultats par statut"><option value="">Tous les statuts</option><option value="passed">Réussis</option><option value="warning">Avertissements</option><option value="failed">Échecs</option></Select>
              <Select value={severity} onChange={(event) => setSeverity(event.target.value as DataQualitySeverity | "")} className="sm:w-44" aria-label="Filtrer par sévérité"><option value="">Toutes les sévérités</option><option value="info">Information</option><option value="low">Faible</option><option value="medium">Moyenne</option><option value="high">Élevée</option><option value="critical">Critique</option></Select>
              <Select value={dimension} onChange={(event) => setDimension(event.target.value as DataQualityDimension | "")} className="sm:w-44" aria-label="Filtrer par dimension"><option value="">Toutes les dimensions</option>{Object.entries(dimensionLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</Select>
            </div>
            {findingsLoading ? (
              <div className="space-y-2 p-5">{Array.from({ length: 5 }, (_, index) => <Skeleton key={index} className="h-16" />)}</div>
            ) : data.findings.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[980px] border-collapse">
                  <caption className="sr-only">Findings de qualité technique</caption>
                  <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground"><tr><th className="px-5 py-3">Règle</th><th className="px-4 py-3">Dimension</th><th className="px-4 py-3">Statut</th><th className="px-4 py-3">Sévérité</th><th className="px-4 py-3">Message</th><th className="px-4 py-3">Mesure / seuil</th><th className="px-4 py-3">Détecté</th></tr></thead>
                  <tbody className="divide-y divide-border">
                    {data.findings.map((finding) => (
                      <tr key={finding.id} className="align-top hover:bg-muted/[0.35]"><td className="px-5 py-4 font-mono text-[10px] font-semibold text-foreground">{finding.rule_code}</td><td className="px-4 py-4 text-xs text-muted-foreground">{dimensionLabels[finding.dimension]}</td><td className="px-4 py-4"><FindingStatusBadge status={finding.status} /></td><td className="px-4 py-4"><SeverityBadge severity={finding.severity} /></td><td className="max-w-lg px-4 py-4 text-xs leading-5 text-muted-foreground">{finding.message}</td><td className="max-w-sm px-4 py-4 text-[10px] leading-5 text-muted-foreground">{qualityMeasurementLabel(finding) ?? "—"}</td><td className="px-4 py-4 text-[10px] text-muted-foreground">{formatDate(finding.created_at, true)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState compact icon="quality" title="Aucun finding correspondant" description="Modifiez les filtres ou relancez une évaluation." />
            )}
          </Card>

          <Card className="overflow-hidden">
            <CardHeader title="Alertes qualité" description="Alertes internes issues des findings élevés ou critiques." action={<span className="rounded-full border border-danger/[0.15] bg-danger-subtle px-2.5 py-1 text-[10px] font-semibold text-danger-strong">{openAlerts.length} ouverte(s)</span>} />
            {data.alerts.length ? (
              <div className="divide-y divide-border">
                {data.alerts.map((alert) => (
                  <div key={alert.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                    <div className="flex min-w-0 gap-3">
                      <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg ${alert.status === "open" ? "bg-danger-subtle text-danger" : "bg-muted text-muted-foreground"}`}><Icon name={alert.status === "open" ? "alert" : "check-circle"} size={16} /></span>
                      <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><p className="text-sm font-semibold text-foreground">{alert.title}</p><SeverityBadge severity={alert.severity} /></div><p className="mt-1 text-xs leading-5 text-muted-foreground">{alert.message}</p>{(() => { const linkedFinding = data.findings.find((finding) => finding.id === alert.finding_id); const detail = linkedFinding ? qualityMeasurementLabel(linkedFinding) : null; return detail ? <p className="mt-1.5 rounded-lg bg-muted px-2.5 py-2 font-mono text-[10px] leading-5 text-foreground">{detail}</p> : null; })()}<p className="mt-1.5 text-[10px] text-muted-foreground">{formatDate(alert.created_at, true)} · Statut : {alert.status}</p></div>
                    </div>
                    {alert.status === "open" ? <Button variant="secondary" size="sm" onClick={() => void handleAcknowledge(alert.id)} loading={acknowledging === alert.id}><Icon name="check" size={14} />Acquitter</Button> : null}
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState compact icon="check-circle" title="Aucune alerte" description="Aucune anomalie élevée ou critique n’est actuellement ouverte." />
            )}
          </Card>
        </>
      )}
    </div>
  );
}
