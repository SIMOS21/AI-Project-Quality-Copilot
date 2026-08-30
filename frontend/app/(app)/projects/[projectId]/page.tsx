"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { ProjectFormModal } from "@/components/projects/project-form-modal";
import { ProjectAnalysisOrchestrator } from "@/components/projects/project-analysis-orchestrator";
import { ProjectHeader } from "@/components/projects/project-header";
import { buttonClassName, Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DonutChart } from "@/components/ui/charts";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ProcessingStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { listDocuments } from "@/lib/api/documents";
import { archiveProject, getProject, updateProject } from "@/lib/api/projects";
import { getLatestQualityDashboard } from "@/lib/api/quality";
import {
  formatBytes,
  formatDate,
  formatNumber,
  formatPercent,
  readMetricNumber,
} from "@/lib/formatters";
import type {
  DataQualityDashboard,
  Project,
  ProjectDocument,
  ProjectCreateInput,
  ProjectUpdateInput,
} from "@/types/domain";

function readBusinessAttention(metrics: Record<string, unknown> | null | undefined): number | null {
  const signal = metrics?.business_attention_signal;
  if (!signal || typeof signal !== "object" || Array.isArray(signal)) return null;
  const value = (signal as Record<string, unknown>).attention_index;
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export default function ProjectOverviewPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { user } = useAuth();
  const { showToast } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [documentTotal, setDocumentTotal] = useState(0);
  const [quality, setQuality] = useState<DataQualityDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [archiving, setArchiving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, documentResponse, qualityResponse] = await Promise.all([
        getProject(projectId),
        listDocuments(projectId, { page: 1, pageSize: 6 }),
        getLatestQualityDashboard(projectId).catch((qualityError: unknown) => {
          if (qualityError instanceof ApiError && qualityError.status === 404) return null;
          throw qualityError;
        }),
      ]);
      setProject(projectResponse.data);
      setDocuments(documentResponse.data);
      setDocumentTotal(Number(documentResponse.meta.total ?? documentResponse.data.length));
      setQuality(qualityResponse?.data ?? null);
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger le projet.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const stats = useMemo(() => {
    const metrics = quality?.metrics;
    const processed = readMetricNumber(metrics, "processed_documents") ?? documents.filter((item) => item.version.processing_status === "processed").length;
    const total = readMetricNumber(metrics, "active_documents") ?? documentTotal;
    return {
      processed,
      total,
      processedRate: total > 0 ? (processed / total) * 100 : null,
      chunks: readMetricNumber(metrics, "total_chunks"),
      bytes: readMetricNumber(metrics, "total_raw_bytes"),
      alerts: quality?.open_alerts_count ?? 0,
      businessAttention: readBusinessAttention(metrics),
    };
  }, [documentTotal, documents, quality]);

  async function handleUpdate(input: ProjectCreateInput | ProjectUpdateInput) {
    if (!project) return;
    setSaving(true);
    try {
      const response = await updateProject(project.id, input as ProjectUpdateInput);
      setProject(response.data);
      setEditOpen(false);
      showToast({ title: "Projet mis à jour", description: "Les informations ont été enregistrées.", variant: "success" });
    } catch (unknownError) {
      throw unknownError instanceof Error ? unknownError : new Error("Impossible de modifier le projet.");
    } finally {
      setSaving(false);
    }
  }

  async function handleArchive() {
    if (!project) return;
    setArchiving(true);
    try {
      await archiveProject(project.id);
      setArchiveOpen(false);
      showToast({ title: "Projet archivé", description: "Le projet reste conservé et traçable.", variant: "success" });
      await load();
    } catch (unknownError) {
      showToast({ title: "Suppression impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setArchiving(false);
    }
  }

  if (loading) return <PageSkeleton />;
  if (error || !project) {
    return <ErrorState title="Projet inaccessible" description={error ?? "Le projet demandé est introuvable ou n’est pas accessible à votre compte."} action={<div className="flex gap-2"><Link href="/projects" className={buttonClassName("secondary")}><Icon name="chevron-left" size={16} />Retour aux projets</Link><Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button></div>} />;
  }

  const canEdit = project.status !== "archived" && (user?.role === "administrator" || user?.id === project.owner_id);
  const canAutomate = project.status !== "archived" && ["administrator", "project_manager"].includes(user?.role ?? "");
  const score = quality?.latest_run.technical_score ?? null;
  const distribution = quality ? [
    { label: "Réussis", value: quality.latest_run.passed_checks, tone: "success" as const },
    { label: "Avertissements", value: quality.latest_run.warning_checks, tone: "warning" as const },
    { label: "Échecs", value: quality.latest_run.failed_checks, tone: "danger" as const },
  ] : [];

  return (
    <div className="space-y-6">
      <ProjectHeader
        project={project}
        actions={
          canEdit ? (
            <>
              <Button variant="secondary" onClick={() => setEditOpen(true)}><Icon name="edit" size={16} />Modifier</Button>
              <Button variant="outline" className="text-danger-strong hover:border-danger/25 hover:bg-danger-subtle hover:text-danger-strong" onClick={() => setArchiveOpen(true)}><Icon name="trash" size={16} />Supprimer</Button>
            </>
          ) : undefined
        }
      />

      <ProjectAnalysisOrchestrator
        projectId={project.id}
        projectName={project.name}
        disabled={!canAutomate}
        onCompleted={load}
      />

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5" aria-label="Indicateurs du projet">
        <MetricCard label="Documents actifs" value={formatNumber(stats.total)} icon="file" description={`${formatNumber(stats.processed)} version(s) traitée(s)`} />
        <MetricCard label="Taux de traitement" value={formatPercent(stats.processedRate)} icon="activity" tone="green" description="Versions courantes traitées" />
        <MetricCard label="Score technique" value={score === null ? "—" : Math.round(score)} icon="quality" tone={score !== null && score < 65 ? "red" : score !== null && score < 85 ? "amber" : "green"} description="Santé du pipeline, sur 100" />
        <MetricCard label="Attention métier" value={stats.businessAttention === null ? "—" : `${Math.round(stats.businessAttention)}/100`} icon="alert" tone={stats.businessAttention === null ? "neutral" : stats.businessAttention >= 50 ? "red" : "amber"} description="Signal documentaire, pas une note qualité" />
        <MetricCard label="Alertes ouvertes" value={formatNumber(stats.alerts)} icon="alert" tone={stats.alerts ? "red" : "green"} description="Anomalies techniques élevées" />
      </section>

      <div className="grid gap-5 xl:grid-cols-[1.25fr_0.75fr]">
        <Card>
          <CardHeader title="Documents récents" description="Versions courantes importées dans ce projet." action={<Link href={`/projects/${project.id}/documents`} className="text-xs font-semibold text-primary hover:underline">Gérer les documents</Link>} />
          {documents.length ? (
            <div className="divide-y divide-border">
              {documents.map((document) => (
                <Link key={document.id} href={`/projects/${project.id}/documents`} className="flex items-center gap-3 px-5 py-4 transition hover:bg-muted/[0.55]">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-border bg-muted text-muted-foreground"><Icon name="file" size={17} /></span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold text-foreground">{document.original_filename}</p>
                    <p className="mt-1 text-[11px] text-muted-foreground">Version {document.current_version} · {formatBytes(document.version.file_size_bytes)} · {formatDate(document.updated_at, true)}</p>
                  </div>
                  <ProcessingStatusBadge status={document.version.processing_status} />
                </Link>
              ))}
            </div>
          ) : (
            <EmptyState compact icon="upload" title="Aucun document" description="Importez les premiers fichiers pour alimenter le pipeline qualité." action={project.status !== "archived" ? <Link href={`/projects/${project.id}/documents`} className={buttonClassName("primary", "sm")}><Icon name="upload" size={15} />Importer</Link> : undefined} />
          )}
        </Card>

        <Card>
          <CardHeader title="Dernier contrôle qualité" description={quality ? `Exécuté le ${formatDate(quality.latest_run.completed_at ?? quality.latest_run.created_at, true)}` : "Aucune exécution disponible"} action={<Link href={`/projects/${project.id}/quality`} className="text-xs font-semibold text-primary hover:underline">Ouvrir</Link>} />
          {quality ? (
            <div className="p-5">
              <DonutChart data={distribution} center={<div><p className="text-2xl font-semibold tabular-nums">{score === null ? "—" : Math.round(score)}</p><p className="text-[10px] text-muted-foreground">score / 100</p></div>} />
              <div className="mt-5 grid grid-cols-2 gap-3 border-t border-border pt-4">
                <div><p className="text-[10px] uppercase tracking-wide text-muted-foreground">Chunks</p><p className="mt-1 text-sm font-semibold tabular-nums">{formatNumber(stats.chunks)}</p></div>
                <div><p className="text-[10px] uppercase tracking-wide text-muted-foreground">Volume brut</p><p className="mt-1 text-sm font-semibold tabular-nums">{stats.bytes === null ? "—" : formatBytes(stats.bytes)}</p></div>
              </div>
            </div>
          ) : (
            <EmptyState compact icon="quality" title="Pas encore contrôlé" description="Lancez le premier contrôle déterministe pour obtenir un score et des constats." action={<Link href={`/projects/${project.id}/quality`} className={buttonClassName("primary", "sm")}><Icon name="play" size={14} />Lancer le contrôle</Link>} />
          )}
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="flex items-start gap-4">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-primary-subtle text-primary"><Icon name="database" size={18} /></span>
            <div>
              <h2 className="text-sm font-semibold text-foreground">Base de connaissances versionnée</h2>
              <p className="mt-1 text-sm leading-6 text-muted-foreground">La version <strong className="text-foreground">KB v{project.knowledge_base_version}</strong> évolue avec les imports et les transformations. Elle garantit la cohérence des index, des embeddings et des caches RAG lorsque les sources changent.</p>
            </div>
          </div>
        </Card>
        <Card className="p-5">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">Actions rapides</p>
          <div className="mt-3 space-y-2">
            <Link href={`/projects/${project.id}/documents`} className={buttonClassName("secondary", "md", "w-full justify-start")}><Icon name="upload" size={16} />Importer un document</Link>
            <Link href={`/projects/${project.id}/quality`} className={buttonClassName("secondary", "md", "w-full justify-start")}><Icon name="quality" size={16} />Analyser la qualité</Link>
          </div>
        </Card>
      </div>

      <ProjectFormModal open={editOpen} onClose={() => setEditOpen(false)} project={project} onSubmit={handleUpdate} loading={saving} />
      <ConfirmDialog open={archiveOpen} onClose={() => setArchiveOpen(false)} onConfirm={handleArchive} title="Supprimer ce projet ?" description="Le projet restera conservé mais ne pourra plus être modifié." confirmLabel="Supprimer le projet" loading={archiving} details={<p>Les documents, versions et rapports restent traçables. L’archivage est une suppression logique et idempotente.</p>} />
    </div>
  );
}
