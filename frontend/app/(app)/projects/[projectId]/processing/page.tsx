"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { ProcessingStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { aiProviderErrorMessage } from "@/lib/ai-provider-errors";
import {
  createEmbeddingRun,
  getEmbeddingStatus,
  listEmbeddingRuns,
} from "@/lib/api/embeddings";
import {
  listDocuments,
  processDocumentVersion,
  reprocessDocument,
} from "@/lib/api/documents";
import { getProject } from "@/lib/api/projects";
import { formatDate, formatRelativeDate } from "@/lib/formatters";
import type {
  EmbeddingIndexStatus,
  EmbeddingRun,
  Project,
  ProjectDocument,
} from "@/types/domain";

function embeddingRunLabel(status: EmbeddingRun["status"]): string {
  return { running: "En cours", completed: "Terminée", failed: "Échec" }[status];
}

function embeddingRunTone(
  status: EmbeddingRun["status"],
): "blue" | "green" | "red" {
  const tones = {
    running: "blue",
    completed: "green",
    failed: "red",
  } as const;
  return tones[status];
}

export default function ProjectProcessingPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [embeddingStatus, setEmbeddingStatus] = useState<EmbeddingIndexStatus | null>(null);
  const [runs, setRuns] = useState<EmbeddingRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [indexing, setIndexing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, documentsResponse, statusResponse, runsResponse] =
        await Promise.all([
          getProject(projectId),
          listDocuments(projectId, { page: 1, pageSize: 100, isActive: true }),
          getEmbeddingStatus(projectId),
          listEmbeddingRuns(projectId, { page: 1, pageSize: 20 }),
        ]);
      setProject(projectResponse.data);
      setDocuments(documentsResponse.data);
      setEmbeddingStatus(statusResponse.data);
      setRuns(runsResponse.data);
    } catch (unknownError) {
      setError(
        unknownError instanceof ApiError
          ? unknownError.message
          : "Impossible de charger le pilotage des traitements.",
      );
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const processedCount = useMemo(
    () => documents.filter((document) => document.version.processing_status === "processed").length,
    [documents],
  );
  const failedCount = useMemo(
    () => documents.filter((document) => document.version.processing_status === "failed").length,
    [documents],
  );
  const pendingCount = Math.max(0, documents.length - processedCount - failedCount);
  const processedRate = documents.length
    ? Math.round((processedCount / documents.length) * 100)
    : 0;

  async function runDocumentProcessing(document: ProjectDocument) {
    setProcessingId(document.id);
    try {
      if (document.version.processing_status === "failed") {
        await reprocessDocument(projectId, document.id);
      } else {
        await processDocumentVersion(
          projectId,
          document.id,
          document.version.version_number,
        );
      }
      showToast({
        title: "Traitement terminé",
        description: `${document.original_filename} a été traité avec succès.`,
        variant: "success",
      });
      await load();
    } catch (unknownError) {
      showToast({
        title: "Traitement impossible",
        description:
          unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
        variant: "error",
      });
    } finally {
      setProcessingId(null);
    }
  }

  async function indexChunks(force = false) {
    setIndexing(true);
    try {
      const response = await createEmbeddingRun(projectId, { force });
      showToast({
        title: force ? "Réindexation terminée" : "Indexation terminée",
        description: `${response.data.embedded_chunks} chunk(s) indexé(s), ${response.data.skipped_chunks} ignoré(s).`,
        variant: "success",
      });
      await load();
    } catch (unknownError) {
      showToast({
        title: "Indexation impossible",
        description: aiProviderErrorMessage(
          unknownError,
          "L’indexation n’a pas pu être exécutée.",
        ),
        variant: "error",
      });
    } finally {
      setIndexing(false);
    }
  }

  if (loading && !project) return <PageSkeleton />;
  if (error || !project) {
    return (
      <ErrorState
        title="Pilotage des traitements inaccessible"
        description={error ?? "Une erreur inattendue s’est produite."}
        action={
          <Button onClick={() => void load()}>
            <Icon name="refresh" size={16} /> Réessayer
          </Button>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <ProjectHeader
        project={project}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() => void indexChunks(true)}
              loading={indexing}
              disabled={project.status === "archived" || embeddingStatus?.eligible_chunks === 0}
            >
              <Icon name="refresh" size={16} /> Réindexer
            </Button>
            <Button
              onClick={() => void indexChunks(false)}
              loading={indexing}
              disabled={project.status === "archived" || embeddingStatus?.pending_chunks === 0}
            >
              <Icon name="layers" size={16} /> Indexer les chunks
            </Button>
          </div>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Documents actifs"
          value={documents.length}
          icon="file"
          description={`${pendingCount} à traiter`}
        />
        <MetricCard
          label="Documents traités"
          value={processedCount}
          icon="check-circle"
          tone="green"
          description={`${processedRate}% de la bibliothèque`}
        />
        <MetricCard
          label="Échecs de traitement"
          value={failedCount}
          icon="alert"
          tone={failedCount ? "red" : "neutral"}
          description="Relance disponible document par document"
        />
        <MetricCard
          label="Couverture embeddings"
          value={`${Math.round(embeddingStatus?.coverage_pct ?? 0)}%`}
          icon="database"
          tone={(embeddingStatus?.coverage_pct ?? 0) >= 100 ? "green" : "blue"}
          description={`${embeddingStatus?.indexed_chunks ?? 0}/${embeddingStatus?.eligible_chunks ?? 0} chunks`}
        />
        <MetricCard
          label="Chunks en attente"
          value={embeddingStatus?.pending_chunks ?? 0}
          icon="clock"
          tone={(embeddingStatus?.pending_chunks ?? 0) > 0 ? "amber" : "neutral"}
          description={`${embeddingStatus?.provider ?? "—"} · ${embeddingStatus?.model ?? "—"}`}
        />
      </div>

      <Card className="overflow-hidden">
        <CardHeader
          title="Pipeline documentaire"
          description="Suivez l’extraction, la création des chunks et relancez les versions en échec."
          action={
            <Button variant="secondary" size="sm" onClick={() => void load()} disabled={loading}>
              <Icon name="refresh" size={15} /> Actualiser
            </Button>
          }
        />
        {loading ? (
          <div className="space-y-2 p-5">
            {Array.from({ length: 5 }, (_, index) => (
              <Skeleton key={index} className="h-16 rounded-xl" />
            ))}
          </div>
        ) : documents.length === 0 ? (
          <EmptyState
            icon="file"
            title="Aucun document à traiter"
            description="Importez un document depuis l’onglet Documents pour alimenter le pipeline."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse">
              <caption className="sr-only">État des traitements documentaires</caption>
              <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                <tr>
                  <th className="px-5 py-3">Document</th>
                  <th className="px-4 py-3">Version</th>
                  <th className="px-4 py-3">État</th>
                  <th className="px-4 py-3">Chunks</th>
                  <th className="px-4 py-3">Dernière extraction</th>
                  <th className="px-5 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {documents.map((document) => (
                  <tr key={document.id} className="hover:bg-muted/[0.35]">
                    <td className="px-5 py-4">
                      <p className="max-w-sm truncate text-sm font-semibold text-foreground" title={document.original_filename}>
                        {document.original_filename}
                      </p>
                      <p className="mt-1 text-[10px] text-muted-foreground">
                        {document.version.extractor_version ?? "Extracteur non exécuté"}
                      </p>
                    </td>
                    <td className="px-4 py-4 text-xs font-medium text-foreground">
                      v{document.version.version_number}
                    </td>
                    <td className="px-4 py-4">
                      <ProcessingStatusBadge status={document.version.processing_status} />
                    </td>
                    <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">
                      {document.version.chunk_count}
                    </td>
                    <td className="px-4 py-4">
                      <p className="text-xs text-foreground">
                        {document.version.extraction_completed_at
                          ? formatDate(document.version.extraction_completed_at)
                          : "—"}
                      </p>
                      {document.version.extraction_completed_at ? (
                        <p className="mt-0.5 text-[10px] text-muted-foreground">
                          {formatRelativeDate(document.version.extraction_completed_at)}
                        </p>
                      ) : null}
                    </td>
                    <td className="px-5 py-4 text-right">
                      <Button
                        size="sm"
                        variant={document.version.processing_status === "failed" ? "secondary" : "ghost"}
                        loading={processingId === document.id}
                        disabled={
                          project.status === "archived" ||
                          document.version.processing_status === "processing" ||
                          processingId !== null
                        }
                        onClick={() => void runDocumentProcessing(document)}
                      >
                        <Icon
                          name={document.version.processing_status === "failed" ? "refresh" : "play"}
                          size={14}
                        />
                        {document.version.processing_status === "failed"
                          ? "Relancer"
                          : document.version.processing_status === "processed"
                            ? "Retraiter"
                            : "Traiter"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card className="overflow-hidden">
        <CardHeader
          title="Historique d’indexation"
          description="Exécutions pgvector, couverture et éventuelles erreurs sécurisées."
        />
        {runs.length === 0 ? (
          <EmptyState
            compact
            icon="database"
            title="Aucune indexation enregistrée"
            description="Lancez l’indexation lorsque les documents disposent de chunks traités."
          />
        ) : (
          <div className="divide-y divide-border">
            {runs.map((run) => (
              <div key={run.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={embeddingRunTone(run.status)} dot>
                      {embeddingRunLabel(run.status)}
                    </Badge>
                    {run.force_reindex ? <Badge tone="amber">Réindexation forcée</Badge> : null}
                    <span className="font-mono text-[10px] text-muted-foreground">
                      {run.provider} · {run.model}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-muted-foreground">
                    {run.embedded_chunks} indexé(s) · {run.skipped_chunks} ignoré(s) · {run.failed_chunks} échec(s)
                  </p>
                  {run.safe_error_message ? (
                    <p className="mt-1 text-xs text-danger-strong">{run.safe_error_message}</p>
                  ) : null}
                </div>
                <div className="shrink-0 text-left sm:text-right">
                  <p className="text-xs font-medium text-foreground">{formatDate(run.started_at)}</p>
                  <p className="mt-0.5 text-[10px] text-muted-foreground">{formatRelativeDate(run.started_at)}</p>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
