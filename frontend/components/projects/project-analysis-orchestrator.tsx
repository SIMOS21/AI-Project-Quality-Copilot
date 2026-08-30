"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Icon, type IconName } from "@/components/ui/icon";
import { useToast } from "@/components/ui/toast";
import { getAcceptanceReadiness } from "@/lib/api/acceptance";
import { getAgentRun, listAgentRuns, runQualityAgent } from "@/lib/api/agents";
import { ApiError } from "@/lib/api/client";
import { listDocuments, processDocumentVersion } from "@/lib/api/documents";
import { createEmbeddingRun, getEmbeddingStatus } from "@/lib/api/embeddings";
import { createEvaluationRun, getLatestEvaluationRun } from "@/lib/api/evaluation";
import { createQualityRun, getLatestQualityDashboard } from "@/lib/api/quality";
import { getProfessionalReportPreview } from "@/lib/api/reporting";
import type { AgentRun, AgentRunDetail, EvaluationRun, ProjectDocument } from "@/types/domain";
import type { AcceptanceReadiness } from "@/types/acceptance";
import type { ProfessionalReportPreview } from "@/types/reporting";

const sleep = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

type AnalysisMode = "quick" | "full";
type StepStatus = "idle" | "running" | "done" | "skipped" | "error";
type StepKey = "documents" | "embeddings" | "quality" | "agent" | "evaluation" | "report" | "validation";

interface StepState {
  status: StepStatus;
  detail: string;
}

interface Snapshot {
  documentsTotal: number;
  documentsProcessed: number;
  embeddingCoverage: number | null;
  qualityScore: number | null;
  agentStatus: AgentRun["status"] | null;
  agentFindings: number | null;
  evaluation: EvaluationRun | null;
  report: ProfessionalReportPreview | null;
  readiness: AcceptanceReadiness | null;
}

const STEP_META: Array<{ key: StepKey; label: string; icon: IconName; href: (projectId: string) => string }> = [
  { key: "documents", label: "Documents", icon: "file", href: (id) => `/projects/${id}/documents` },
  { key: "embeddings", label: "Base de connaissances", icon: "layers", href: (id) => `/projects/${id}/processing` },
  { key: "quality", label: "Qualité", icon: "quality", href: (id) => `/projects/${id}/quality` },
  { key: "agent", label: "Analyse IA", icon: "sparkles", href: (id) => `/projects/${id}/agents` },
  { key: "evaluation", label: "Évaluation RAG", icon: "trend", href: (id) => `/projects/${id}/evaluation` },
  { key: "report", label: "Rapport", icon: "file", href: (id) => `/projects/${id}/reports` },
  { key: "validation", label: "Validation", icon: "check-circle", href: (id) => `/projects/${id}/acceptance` },
];

const EMPTY_STEPS: Record<StepKey, StepState> = {
  documents: { status: "idle", detail: "À vérifier" },
  embeddings: { status: "idle", detail: "À vérifier" },
  quality: { status: "idle", detail: "À vérifier" },
  agent: { status: "idle", detail: "À vérifier" },
  evaluation: { status: "idle", detail: "À vérifier" },
  report: { status: "idle", detail: "À vérifier" },
  validation: { status: "idle", detail: "À vérifier" },
};

function statusTone(status: StepStatus): BadgeTone {
  if (status === "done") return "green";
  if (status === "running") return "blue";
  if (status === "error") return "red";
  if (status === "skipped") return "amber";
  return "neutral";
}

function statusLabel(status: StepStatus): string {
  if (status === "done") return "À jour";
  if (status === "running") return "En cours";
  if (status === "error") return "À vérifier";
  if (status === "skipped") return "Non requis";
  return "En attente";
}

function recommendedStrategy(run: EvaluationRun | null): string | null {
  if (!run) return null;
  return run.retrieval_metrics.find((item) => item.recommended)?.label ?? null;
}

async function waitForDocuments(projectId: string): Promise<ProjectDocument[]> {
  for (let attempt = 0; attempt < 90; attempt += 1) {
    const response = await listDocuments(projectId, { page: 1, pageSize: 100 });
    const active = response.data.filter((item) => item.is_active);
    if (!active.some((item) => item.version.processing_status === "processing")) return active;
    await sleep(2000);
  }
  throw new Error("Le traitement documentaire n’a pas terminé dans le délai prévu.");
}

async function waitForEmbeddingCoverage(projectId: string): Promise<number> {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const response = await getEmbeddingStatus(projectId);
    const status = response.data;
    if (status.eligible_chunks === 0 || (status.pending_chunks === 0 && status.coverage_pct >= 95)) {
      return status.coverage_pct;
    }
    await sleep(5000);
  }
  throw new Error("L’indexation de la base de connaissances n’a pas terminé dans le délai prévu.");
}

async function waitForAgent(projectId: string, runId: string): Promise<AgentRunDetail> {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const response = await getAgentRun(projectId, runId);
    if (response.data.run.status === "completed") return response.data;
    if (["failed", "cancelled"].includes(response.data.run.status)) {
      throw new Error(response.data.run.safe_error_message || "La mission d’analyse n’a pas abouti.");
    }
    await sleep(3000);
  }
  throw new Error("La mission d’analyse n’a pas terminé dans le délai prévu.");
}

interface ProjectAnalysisOrchestratorProps {
  projectId: string;
  projectName: string;
  disabled?: boolean;
  onCompleted?: () => void | Promise<void>;
}

export function ProjectAnalysisOrchestrator({
  projectId,
  projectName,
  disabled = false,
  onCompleted,
}: ProjectAnalysisOrchestratorProps) {
  const { showToast } = useToast();
  const [steps, setSteps] = useState<Record<StepKey, StepState>>(EMPTY_STEPS);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [runningMode, setRunningMode] = useState<AnalysisMode | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [lastError, setLastError] = useState<string | null>(null);

  const updateStep = useCallback((key: StepKey, status: StepStatus, detail: string) => {
    setSteps((current) => ({ ...current, [key]: { status, detail } }));
  }, []);

  const refreshSnapshot = useCallback(async (silent = false) => {
    if (!silent) setRefreshing(true);
    try {
      const documentsResponse = await listDocuments(projectId, { page: 1, pageSize: 100 });
      const activeDocuments = documentsResponse.data.filter((item) => item.is_active);
      const processed = activeDocuments.filter((item) => item.version.processing_status === "processed").length;

      const [embeddingResponse, qualityResponse, runsResponse, evaluationResponse, reportResponse, readinessResponse] = await Promise.all([
        getEmbeddingStatus(projectId).catch(() => null),
        getLatestQualityDashboard(projectId).catch(() => null),
        listAgentRuns(projectId, 1, 20).catch(() => null),
        getLatestEvaluationRun(projectId).catch(() => null),
        getProfessionalReportPreview(projectId).catch(() => null),
        getAcceptanceReadiness(projectId).catch(() => null),
      ]);

      const latestAgent = runsResponse?.data.find((run) => run.status === "completed") ?? runsResponse?.data[0] ?? null;
      const agentDetail = latestAgent?.status === "completed"
        ? await getAgentRun(projectId, latestAgent.id).catch(() => null)
        : null;

      const nextSnapshot: Snapshot = {
        documentsTotal: activeDocuments.length,
        documentsProcessed: processed,
        embeddingCoverage: embeddingResponse?.data.coverage_pct ?? null,
        qualityScore: qualityResponse?.data.latest_run.technical_score ?? null,
        agentStatus: latestAgent?.status ?? null,
        agentFindings: agentDetail?.data.findings.length ?? null,
        evaluation: evaluationResponse?.data ?? null,
        report: reportResponse?.data ?? null,
        readiness: readinessResponse?.data ?? null,
      };
      setSnapshot(nextSnapshot);

      setSteps({
        documents: {
          status: activeDocuments.length > 0 && processed === activeDocuments.length ? "done" : "idle",
          detail: `${processed}/${activeDocuments.length} document(s) traité(s)`,
        },
        embeddings: {
          status: nextSnapshot.embeddingCoverage !== null && nextSnapshot.embeddingCoverage >= 95 ? "done" : "idle",
          detail: nextSnapshot.embeddingCoverage === null ? "Indexation non mesurée" : `${nextSnapshot.embeddingCoverage.toFixed(1)}% indexé`,
        },
        quality: {
          status: nextSnapshot.qualityScore !== null ? "done" : "idle",
          detail: nextSnapshot.qualityScore === null ? "Aucun contrôle récent" : `Score ${Math.round(nextSnapshot.qualityScore)}/100`,
        },
        agent: {
          status: latestAgent?.status === "completed" ? "done" : latestAgent && ["queued", "running", "cancelling"].includes(latestAgent.status) ? "running" : "idle",
          detail: latestAgent?.status === "completed"
            ? `${nextSnapshot.agentFindings ?? 0} constat(s) sourcé(s)`
            : latestAgent ? "Mission en cours" : "Aucune mission récente",
        },
        evaluation: {
          status: nextSnapshot.evaluation?.status === "completed" ? "done" : "idle",
          detail: nextSnapshot.evaluation
            ? `${nextSnapshot.evaluation.case_count} cas · ${recommendedStrategy(nextSnapshot.evaluation) ?? "benchmark terminé"}`
            : "Aucun benchmark récent",
        },
        report: {
          status: nextSnapshot.report ? "done" : "idle",
          detail: nextSnapshot.report?.decision_readiness_score === null || nextSnapshot.report?.decision_readiness_score === undefined
            ? "Snapshot non disponible"
            : `Préparation ${Math.round(nextSnapshot.report.decision_readiness_score)}/100`,
        },
        validation: {
          status: nextSnapshot.readiness ? (nextSnapshot.readiness.blocking_failures > 0 ? "error" : "done") : "idle",
          detail: nextSnapshot.readiness
            ? `${Math.round(nextSnapshot.readiness.readiness_score)}/100 · ${nextSnapshot.readiness.blocking_failures} blocage(s)`
            : "Validation non mesurée",
        },
      });
    } finally {
      if (!silent) setRefreshing(false);
    }
  }, [projectId]);

  useEffect(() => {
    void refreshSnapshot();
  }, [refreshSnapshot]);

  const completedSteps = useMemo(
    () => Object.values(steps).filter((step) => step.status === "done").length,
    [steps],
  );

  async function runCycle(mode: AnalysisMode) {
    if (disabled || runningMode) return;
    setRunningMode(mode);
    setLastError(null);

    try {
      updateStep("documents", "running", "Vérification et traitement des versions courantes…");
      const documentsResponse = await listDocuments(projectId, { page: 1, pageSize: 100 });
      let activeDocuments = documentsResponse.data.filter((item) => item.is_active);
      if (activeDocuments.length === 0) throw new Error("Importez au moins un document avant de lancer l’analyse.");

      for (const document of activeDocuments) {
        if (["uploaded", "failed"].includes(document.version.processing_status)) {
          await processDocumentVersion(projectId, document.id, document.current_version);
        }
      }
      activeDocuments = await waitForDocuments(projectId);
      const failed = activeDocuments.filter((item) => item.version.processing_status !== "processed");
      if (failed.length > 0) throw new Error(`${failed.length} document(s) ne sont pas prêts pour l’analyse.`);
      updateStep("documents", "done", `${activeDocuments.length}/${activeDocuments.length} document(s) traité(s)`);

      updateStep("embeddings", "running", "Synchronisation de la base de connaissances…");
      const embeddingBefore = await getEmbeddingStatus(projectId);
      if (embeddingBefore.data.eligible_chunks > 0 && embeddingBefore.data.coverage_pct < 95) {
        const embeddingRun = await createEmbeddingRun(projectId, { force: false });
        if (embeddingRun.data.status === "failed") {
          throw new Error(embeddingRun.data.safe_error_message || "L’indexation de la base de connaissances a échoué.");
        }
      }
      const coverage = await waitForEmbeddingCoverage(projectId);
      updateStep("embeddings", "done", `${coverage.toFixed(1)}% indexé`);

      updateStep("quality", "running", "Calcul des contrôles déterministes…");
      const qualityRun = await createQualityRun(projectId, {});
      if (qualityRun.data.status === "failed") {
        throw new Error(qualityRun.data.safe_error_message || "Le contrôle qualité a échoué.");
      }
      let qualityScore = qualityRun.data.technical_score;
      let qualityCompleted = qualityRun.data.status === "completed";
      if (qualityRun.data.status === "running") {
        for (let attempt = 0; attempt < 60; attempt += 1) {
          const dashboard = await getLatestQualityDashboard(projectId);
          if (dashboard.data.latest_run.id === qualityRun.data.id && dashboard.data.latest_run.status === "completed") {
            qualityScore = dashboard.data.latest_run.technical_score;
            qualityCompleted = true;
            break;
          }
          if (dashboard.data.latest_run.id === qualityRun.data.id && dashboard.data.latest_run.status === "failed") {
            throw new Error(dashboard.data.latest_run.safe_error_message || "Le contrôle qualité a échoué.");
          }
          await sleep(2000);
        }
      }
      if (!qualityCompleted) throw new Error("Le contrôle qualité n’a pas terminé dans le délai prévu.");
      updateStep("quality", "done", qualityScore === null ? "Contrôles terminés" : `Score ${Math.round(qualityScore)}/100`);

      if (mode === "quick") {
        updateStep("agent", "skipped", "Réservé à l’analyse complète");
        updateStep("evaluation", "skipped", "Réservé à l’analyse complète");
        updateStep("report", "skipped", "Le rapport existant reste disponible");
      } else {
        updateStep("agent", "running", "Analyse multi-sources et constats sourcés…");
        const runs = await listAgentRuns(projectId, 1, 20);
        const activeRun = runs.data.find((run) => ["queued", "running", "cancelling"].includes(run.status));
        let runId = activeRun?.id ?? null;

        if (!runId) {
          const mission = await runQualityAgent(projectId, {
            mission_type: "custom",
            analysis_depth: "deep",
            objective: [
              `Réalise une analyse complète et sourcée du projet ${projectName}.`,
              "Croise les documents actifs pour évaluer la gouvernance, le planning, les risques, le budget et les finances, le périmètre, les résultats et la qualité documentaire.",
              "Identifie uniquement les écarts directement soutenus par des preuves, distingue les informations manquantes des anomalies, et propose des actions correctives sous validation humaine sans exécution automatique.",
            ].join(" "),
            document_ids: [],
          });
          runId = mission.data.run.id;
          if (mission.data.run.status === "completed") {
            updateStep("agent", "done", `${mission.data.findings.length} constat(s) sourcé(s)`);
          }
        }

        if (!runId) throw new Error("La mission d’analyse n’a pas pu être initialisée.");
        const agentDetail = await waitForAgent(projectId, runId);
        updateStep("agent", "done", `${agentDetail.findings.length} constat(s) sourcé(s)`);

        if (agentDetail.findings.length === 0) {
          updateStep("evaluation", "skipped", "Aucun constat sourcé pour créer un cas de régression");
        } else {
          updateStep("evaluation", "running", "Comparaison Lexical, Vector, Hybrid et reranking…");
          const evaluation = await createEvaluationRun(projectId, {
            bootstrap_from_latest_agent: true,
            suite_kind: "regression",
            top_k: 10,
            candidate_k: 50,
            include_rerank: true,
            llm_window_days: 30,
          });
          if (evaluation.data.status === "failed") {
            throw new Error(evaluation.data.safe_error_message || "Le benchmark RAG a échoué.");
          }
          updateStep(
            "evaluation",
            "done",
            `${evaluation.data.case_count} cas · ${recommendedStrategy(evaluation.data) ?? "benchmark terminé"}`,
          );
        }

        updateStep("report", "running", "Consolidation du dossier de décision…");
        const report = await getProfessionalReportPreview(projectId);
        updateStep(
          "report",
          "done",
          report.data.decision_readiness_score === null ? "Rapport actualisé" : `Préparation ${Math.round(report.data.decision_readiness_score)}/100`,
        );
      }

      updateStep("validation", "running", "Vérification non destructive de la plateforme…");
      const readiness = await getAcceptanceReadiness(projectId);
      const hasBlockingFailures = readiness.data.blocking_failures > 0;
      updateStep(
        "validation",
        hasBlockingFailures ? "error" : "done",
        `${Math.round(readiness.data.readiness_score)}/100 · ${readiness.data.blocking_failures} blocage(s)`,
      );

      await refreshSnapshot(true);
      await onCompleted?.();
      showToast({
        title: hasBlockingFailures
          ? "Analyse terminée avec réserves"
          : mode === "quick" ? "Analyse rapide terminée" : "Analyse complète terminée",
        description: hasBlockingFailures
          ? `La validation finale signale ${readiness.data.blocking_failures} blocage(s) à traiter.`
          : mode === "quick"
            ? "Documents, indexation, qualité et validation ont été actualisés."
            : "Le cycle a actualisé la qualité, l’analyse IA, le benchmark, le rapport et la validation.",
        variant: hasBlockingFailures ? "info" : "success",
      });
    } catch (error) {
      const message = error instanceof ApiError ? error.message : error instanceof Error ? error.message : "Le cycle d’analyse a été interrompu.";
      setLastError(message);
      setSteps((current) => Object.fromEntries(
        Object.entries(current).map(([key, step]) => [
          key,
          step.status === "running" ? { status: "error" as const, detail: message } : step,
        ]),
      ) as Record<StepKey, StepState>);
      showToast({ title: "Analyse interrompue", description: message, variant: "error" });
    } finally {
      setRunningMode(null);
    }
  }

  return (
    <Card className="overflow-hidden border-primary/15 bg-gradient-to-br from-primary-subtle/45 via-surface to-surface">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary text-primary-foreground"><Icon name="sparkles" size={16} /></span>
            Cycle d’analyse du projet
          </span>
        }
        description="Orchestrez les modules dans le bon ordre tout en conservant chaque page comme vue détaillée et auditable. Les actions proposées par l’IA restent toujours soumises à validation humaine."
        action={
          <Button variant="ghost" size="sm" loading={refreshing} disabled={Boolean(runningMode)} onClick={() => void refreshSnapshot()}>
            <Icon name="refresh" size={14} />Actualiser l’état
          </Button>
        }
      />

      <div className="p-5">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={lastError ? "red" : completedSteps >= 5 ? "green" : "blue"} dot>
                {lastError ? "Attention requise" : `${completedSteps}/7 étapes à jour`}
              </Badge>
              {snapshot?.readiness ? <span className="text-xs text-muted-foreground">Préparation technique {Math.round(snapshot.readiness.readiness_score)}/100</span> : null}
            </div>
            <p className="mt-2 max-w-3xl text-xs leading-5 text-muted-foreground">
              <strong className="text-foreground">Analyse rapide</strong> : documents, indexation, qualité et validation. <strong className="text-foreground">Analyse complète</strong> : ajoute la mission IA, le benchmark RAG et la consolidation du rapport.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" disabled={disabled || Boolean(runningMode)} loading={runningMode === "quick"} onClick={() => void runCycle("quick")}>
              <Icon name="activity" size={16} />Analyse rapide
            </Button>
            <Button disabled={disabled || Boolean(runningMode)} loading={runningMode === "full"} onClick={() => void runCycle("full")}>
              <Icon name="sparkles" size={16} />Lancer l’analyse complète
            </Button>
          </div>
        </div>

        {lastError ? (
          <div className="mt-4 rounded-xl border border-danger/15 bg-danger-subtle px-4 py-3 text-xs text-danger-strong">
            {lastError}
          </div>
        ) : null}

        <div className="mt-5 grid gap-2 sm:grid-cols-2 xl:grid-cols-7">
          {STEP_META.map((item, index) => {
            const state = steps[item.key];
            return (
              <Link
                key={item.key}
                href={item.href(projectId)}
                className={`group relative rounded-xl border p-3 transition hover:border-primary/30 hover:bg-surface ${state.status === "running" ? "border-primary/30 bg-primary-subtle/35" : "border-border bg-surface/70"}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="grid h-7 w-7 place-items-center rounded-lg bg-muted text-muted-foreground group-hover:text-primary"><Icon name={item.icon} size={14} /></span>
                  <Badge tone={statusTone(state.status)}>{statusLabel(state.status)}</Badge>
                </div>
                <p className="mt-3 text-xs font-semibold text-foreground">{index + 1}. {item.label}</p>
                <p className="mt-1 line-clamp-2 min-h-8 text-[10px] leading-4 text-muted-foreground">{state.detail}</p>
                {state.status === "running" ? <div className="mt-2 h-1 overflow-hidden rounded-full bg-muted"><div className="h-full w-2/3 animate-pulse rounded-full bg-primary" /></div> : null}
              </Link>
            );
          })}
        </div>

        <div className="mt-4 flex flex-col gap-2 border-t border-border pt-4 text-[11px] leading-5 text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <span>Les traitements déjà lancés continuent côté serveur. Pour suivre une étape en détail, ouvrez sa carte.</span>
          <span className="inline-flex items-center gap-1.5 font-medium text-foreground"><Icon name="shield" size={13} />Aucune action métier n’est exécutée automatiquement.</span>
        </div>
      </div>
    </Card>
  );
}
