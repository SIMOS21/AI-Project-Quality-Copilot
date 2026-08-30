"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { ActionLifecycle } from "@/components/agents/action-lifecycle";
import { AgentMissionComposer } from "@/components/agents/agent-mission-composer";
import { EvidenceSource, FindingCard } from "@/components/agents/finding-card";
import {
  actionStatusLabels,
  analysisDepthLabels,
  auditEventLabels,
  executionStatusLabels,
  missionTypeLabels,
  followUpStatusLabels,
  runStatusLabels,
  severityLabels,
  toolLabels,
  toolStatusLabels,
} from "@/components/agents/agent-labels";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button, buttonClassName } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Modal } from "@/components/ui/modal";
import { Card } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { PageSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { cancelAgentRun, confirmAgentActionExecution, decideAgentAction, getAgentRun, prepareAgentActionExecution, retryAgentRun, rollbackAgentActionExecution, deleteAgentRun } from "@/lib/api/agents";
import { ApiError } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import { formatDateTime } from "@/lib/formatters";
import type { AgentActionProposal, AgentExecutionPreparation, AgentRunDetail, AgentSeverity, Project } from "@/types/domain";

function severityTone(severity: AgentSeverity): BadgeTone {
  if (severity === "critical" || severity === "high") return "red";
  if (severity === "medium") return "amber";
  if (severity === "low") return "blue";
  return "neutral";
}

function actionTone(status: AgentActionProposal["status"]): BadgeTone {
  if (status === "approved") return "green";
  if (status === "rejected") return "red";
  return "amber";
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

type AgentWorkspaceTab = "overview" | "findings" | "actions" | "evidence" | "audit";
type SeverityFilter = "all" | AgentSeverity;

const workspaceTabs: Array<{ id: AgentWorkspaceTab; label: string; icon: "dashboard" | "alert" | "check-circle" | "file" | "activity" }> = [
  { id: "overview", label: "Vue exécutive", icon: "dashboard" },
  { id: "findings", label: "Constats", icon: "alert" },
  { id: "actions", label: "Plan d’actions", icon: "check-circle" },
  { id: "evidence", label: "Preuves", icon: "file" },
  { id: "audit", label: "Audit", icon: "activity" },
];

const severityOrder: Record<AgentSeverity, number> = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  info: 1,
};

function normalizedConfidence(value: number): number {
  return value >= 0 && value <= 1 ? value * 100 : value;
}

function missionDuration(startedAt: string | null, completedAt: string | null): string {
  if (!startedAt) return "—";
  const start = new Date(startedAt).getTime();
  const end = completedAt ? new Date(completedAt).getTime() : Date.now();
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes < 60) return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return `${hours} h ${remainingMinutes} min`;
}

function evidenceSourceKey(evidence: Record<string, unknown>): string {
  const filename = typeof evidence.filename === "string" ? evidence.filename : "";
  const ruleCode = typeof evidence.rule_code === "string" ? evidence.rule_code : "";
  return filename || ruleCode || "source";
}

export default function AgentRunPage() {
  const params = useParams<{ projectId: string; runId: string }>();
  const { projectId, runId } = params;
  const router = useRouter();
  const { user } = useAuth();
  const { showToast } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [detail, setDetail] = useState<AgentRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [deciding, setDeciding] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [preparing, setPreparing] = useState<string | null>(null);
  const [executing, setExecuting] = useState<string | null>(null);
  const [rollingBack, setRollingBack] = useState<string | null>(null);
  const [executionAction, setExecutionAction] = useState<AgentActionProposal | null>(null);
  const [challenge, setChallenge] = useState<AgentExecutionPreparation | null>(null);
  const [confirmationPhrase, setConfirmationPhrase] = useState("");
  const [executionComment, setExecutionComment] = useState("");
  const [rollbackAction, setRollbackAction] = useState<AgentActionProposal | null>(null);
  const [rollbackComment, setRollbackComment] = useState("");
  const [expandedFindings, setExpandedFindings] = useState<Set<string>>(new Set());
  const [activeTab, setActiveTab] = useState<AgentWorkspaceTab>("overview");
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>("all");
  const [showMissionComposer, setShowMissionComposer] = useState(false);
  const [summaryExpanded, setSummaryExpanded] = useState(false);
  const [error, setError] = useState("");
  const canExecute = useMemo(
    () => ["administrator", "project_manager"].includes(user?.role ?? ""),
    [user?.role],
  );
  const canDecide = useMemo(
    () => ["administrator", "project_manager"].includes(user?.role ?? ""),
    [user?.role],
  );

  const load = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError("");
    }
    try {
      const [projectResponse, runResponse] = await Promise.all([
        getProject(projectId),
        getAgentRun(projectId, runId),
      ]);
      setProject(projectResponse.data);
      setDetail(runResponse.data);
    } catch (value) {
      if (!silent) setError(value instanceof ApiError ? value.message : "Impossible de charger cette analyse.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [projectId, runId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const status = detail?.run.status;
    if (!status || !["queued", "running", "cancelling"].includes(status)) return;
    const timer = window.setInterval(() => void load(true), 3000);
    return () => window.clearInterval(timer);
  }, [detail?.run.status, load]);


  async function deleteMission() {
    const confirmed = window.confirm(
      "Supprimer cette mission ?\n\n" +
      "Elle sera retir?e des vues op?rationnelles. " +
      "Son historique d?audit restera conserv?."
    );

    if (!confirmed) return;

    try {
      await deleteAgentRun(projectId, runId);

      window.location.href = `/projects/${projectId}/agents`;
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "La mission ne peut pas ?tre supprim?e.";

      window.alert(message);
    }
  }

  async function cancelMission() {
    if (!detail || cancelling) return;
    setCancelling(true);
    try {
      const response = await cancelAgentRun(projectId, runId, "Annulation demandée depuis l’espace Agent.");
      setDetail((current) => current ? { ...current, run: response.data } : current);
      showToast({
        title: response.data.status === "cancelled" ? "Mission annulée" : "Annulation demandée",
        description: response.data.status === "cancelled"
          ? "La mission a été arrêtée avant démarrage."
          : "Le worker s’arrêtera au prochain point sûr et conservera les résultats déjà collectés.",
        variant: "success",
      });
    } catch (value) {
      showToast({ title: "Annulation impossible", description: value instanceof ApiError ? value.message : "La mission n’a pas pu être annulée.", variant: "error" });
    } finally {
      setCancelling(false);
    }
  }

  async function retryMission() {
    if (retrying) return;
    setRetrying(true);
    try {
      const response = await retryAgentRun(projectId, runId);
      showToast({ title: "Mission relancée", description: "Une nouvelle exécution a été créée avec le même périmètre et le même objectif.", variant: "success" });
      router.push(`/projects/${projectId}/agents/runs/${response.data.run.id}`);
    } catch (value) {
      showToast({ title: "Relance impossible", description: value instanceof ApiError ? value.message : "La mission n’a pas pu être relancée.", variant: "error" });
    } finally {
      setRetrying(false);
    }
  }

  async function decide(action: AgentActionProposal, decision: "approved" | "rejected") {
    setDeciding(action.id);
    try {
      const response = await decideAgentAction(projectId, runId, action.id, decision);
      setDetail((current) => current ? {
        ...current,
        actions: current.actions.map((item) => item.id === action.id ? response.data : item),
      } : current);
      showToast({ title: decision === "approved" ? "Action approuvée" : "Action rejetée", description: "La décision est auditée. Aucune action n’a été exécutée automatiquement.", variant: "success" });
    } catch (value) {
      showToast({ title: "Décision impossible", description: value instanceof ApiError ? value.message : "La décision n’a pas pu être enregistrée.", variant: "error" });
    } finally {
      setDeciding(null);
    }
  }


  async function prepareExecution(action: AgentActionProposal) {
    setPreparing(action.id);
    try {
      const response = await prepareAgentActionExecution(projectId, runId, action.id);
      setExecutionAction(action);
      setChallenge(response.data);
      setConfirmationPhrase("");
      setExecutionComment("");
    } catch (value) {
      showToast({ title: "Préparation impossible", description: value instanceof ApiError ? value.message : "L’exécution n’a pas pu être préparée.", variant: "error" });
    } finally {
      setPreparing(null);
    }
  }

  async function confirmExecution() {
    if (!executionAction || !challenge) return;
    setExecuting(executionAction.id);
    try {
      await confirmAgentActionExecution(projectId, runId, executionAction.id, {
        confirmation_token: challenge.confirmation_token,
        confirmation_phrase: confirmationPhrase,
        comment: executionComment || undefined,
      });
      showToast({ title: "Action exécutée", description: "Une tâche de suivi interne a été créée et l’opération a été auditée.", variant: "success" });
      setExecutionAction(null);
      setChallenge(null);
      await load();
    } catch (value) {
      showToast({ title: "Exécution impossible", description: value instanceof ApiError ? value.message : "La confirmation a échoué.", variant: "error" });
    } finally {
      setExecuting(null);
    }
  }

  async function confirmRollback() {
    if (!rollbackAction || rollbackComment.trim().length < 5) return;
    setRollingBack(rollbackAction.id);
    try {
      await rollbackAgentActionExecution(
        projectId,
        runId,
        rollbackAction.id,
        rollbackComment.trim(),
      );
      showToast({
        title: "Retour arrière effectué",
        description: "La tâche de suivi a été annulée et la décision a été auditée.",
        variant: "success",
      });
      setRollbackAction(null);
      setRollbackComment("");
      await load();
    } catch (value) {
      showToast({
        title: "Retour arrière impossible",
        description: value instanceof ApiError
          ? value.message
          : "L’opération n’a pas pu être annulée.",
        variant: "error",
      });
    } finally {
      setRollingBack(null);
    }
  }

  if (loading) return <PageSkeleton />;
  if (error || !project || !detail) {
    return <ErrorState description={error || "Analyse introuvable."} action={<Button onClick={() => void load()}>Réessayer</Button>} />;
  }

  const { run } = detail;
  const isActive = ["queued", "running", "cancelling"].includes(run.status);
  const canRetry = ["failed", "cancelled"].includes(run.status);
  const evidenceTool = detail.tool_calls.find(
    (tool) => tool.tool_name === "document_evidence_search",
  );
  const evidenceMetadata = evidenceTool?.output_summary ?? {};
  const documentNames = stringList(evidenceMetadata.document_names);
  const yearsCovered = stringList(evidenceMetadata.years_covered);
  const coverageGaps = stringList(evidenceMetadata.coverage_gaps);
  const citedEvidenceCount = detail.findings.reduce(
    (total, finding) => total + finding.evidence.length,
    0,
  );
  const summaryEvidenceMatch = run.summary?.match(/(\d+)\s+élément(?:\(s\)|s)? de preuve/i);
  const examinedEvidenceCount = summaryEvidenceMatch ? Number(summaryEvidenceMatch[1] ?? citedEvidenceCount) : citedEvidenceCount;
  const criticalFindingCount = detail.findings.filter((finding) => finding.severity === "critical").length;
  const highFindingCount = detail.findings.filter((finding) => finding.severity === "high").length;
  const pendingActionCount = detail.actions.filter((action) => action.status === "pending").length;
  const evidenceRows = detail.findings.flatMap((finding) =>
    finding.evidence.map((evidence, index) => ({ finding, evidence, index })),
  );
  const uniqueSourceCount = new Set(evidenceRows.map(({ evidence }) => evidenceSourceKey(evidence))).size;
  const confidenceValues = detail.findings
    .map((finding) => finding.analysis?.confidence)
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value))
    .map(normalizedConfidence);
  const averageConfidence = confidenceValues.length
    ? Math.round(confidenceValues.reduce((total, value) => total + value, 0) / confidenceValues.length)
    : null;
  const durationLabel = missionDuration(run.started_at, run.completed_at);
  const topFindings = [...detail.findings]
    .sort((left, right) => severityOrder[right.severity] - severityOrder[left.severity])
    .slice(0, 3);
  const topActions = [...detail.actions]
    .sort((left, right) => severityOrder[right.priority] - severityOrder[left.priority])
    .slice(0, 3);
  const filteredFindings = severityFilter === "all"
    ? detail.findings
    : detail.findings.filter((finding) => finding.severity === severityFilter);
  const severityFilters: Array<{ id: SeverityFilter; label: string; count: number }> = [
    { id: "all", label: "Tous", count: detail.findings.length },
    { id: "critical", label: "Critiques", count: criticalFindingCount },
    { id: "high", label: "Élevés", count: highFindingCount },
    { id: "medium", label: "Moyens", count: detail.findings.filter((finding) => finding.severity === "medium").length },
    { id: "low", label: "Faibles", count: detail.findings.filter((finding) => finding.severity === "low").length },
  ];

  function toggleFinding(findingId: string) {
    setExpandedFindings((current) => {
      const next = new Set(current);
      if (next.has(findingId)) next.delete(findingId);
      else next.add(findingId);
      return next;
    });
  }

  return (
    <div className="space-y-5">
      <ProjectHeader
        project={project}
        actions={
          run.status === "completed" ? (
            <Link className={buttonClassName("secondary", "sm")} href={`/projects/${projectId}/actions`}>
              <Icon name="check-circle" size={14} /> Piloter les actions
            </Link>
          ) : undefined
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link className={buttonClassName("ghost", "sm")} href={`/projects/${projectId}/agents`}>
          <Icon name="chevron-left" size={14} /> Toutes les analyses
        </Link>
        <div className="flex flex-wrap gap-2">
          <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : run.status === "cancelled" ? "neutral" : "amber"} dot>{runStatusLabels[run.status]}</Badge>
          <Badge tone="blue">{missionTypeLabels[run.mission_type]}</Badge>
          <Badge>{analysisDepthLabels[run.analysis_depth]}</Badge>
          <Badge tone="purple">Lecture seule</Badge>
        </div>
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 px-5 py-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : run.status === "cancelled" ? "neutral" : "amber"} dot>{runStatusLabels[run.status]}</Badge>
              <p className="text-sm font-semibold text-foreground">{run.progress_message || runStatusLabels[run.status]}</p>
              <span className="text-xs font-semibold text-primary">{Math.max(0, Math.min(100, run.progress_pct))}%</span>
            </div>
            {isActive ? (
              <>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-primary transition-all duration-500" style={{ width: `${Math.max(0, Math.min(100, run.progress_pct))}%` }} />
                </div>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
                  <span>Étape : {run.progress_stage || "préparation"}</span>
                  <span>Tentative : {run.attempt_count || 0}</span>
                  {run.heartbeat_at ? <span>Worker actif : {formatDateTime(run.heartbeat_at)}</span> : null}
                </div>
              </>
            ) : (
              <p className="mt-1 text-xs text-muted-foreground">Mission clôturée · durée {durationLabel}{run.completed_at ? ` · ${formatDateTime(run.completed_at)}` : ""}</p>
            )}
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            {canDecide && isActive && run.status !== "cancelling" ? (
              <Button variant="outline" size="sm" loading={cancelling} onClick={() => void cancelMission()}><Icon name="close" size={14} /> Annuler la mission</Button>
            ) : null}
            {canDecide && canRetry ? (
              <Button size="sm" loading={retrying} onClick={() => void retryMission()}><Icon name="refresh" size={14} /> Relancer</Button>
            ) : null}
          </div>
        </div>
        {run.status === "cancelled" ? <div className="border-t border-border bg-muted/35 px-5 py-3 text-xs text-muted-foreground">Résultats partiels conservés. {run.cancel_reason ? `Motif : ${run.cancel_reason}` : "Aucune action n’est exécutable depuis une mission annulée."}</div> : null}
        {run.status === "failed" && run.safe_error_message ? <div className="border-t border-border bg-danger-subtle px-5 py-3 text-xs text-danger-strong">{run.safe_error_message}</div> : null}
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Constats</p>
              <p className="mt-1 text-2xl font-semibold text-foreground">{detail.findings.length}</p>
            </div>
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-primary-subtle text-primary"><Icon name="alert" size={18} /></span>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">{criticalFindingCount + highFindingCount} à priorité forte</p>
        </Card>
        <Card className="p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Critiques</p>
              <p className="mt-1 text-2xl font-semibold text-foreground">{criticalFindingCount}</p>
            </div>
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-danger-subtle text-danger-strong"><Icon name="alert" size={18} /></span>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">À traiter en premier</p>
        </Card>
        <Card className="p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Actions</p>
              <p className="mt-1 text-2xl font-semibold text-foreground">{detail.actions.length}</p>
            </div>
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-success-subtle text-success-strong"><Icon name="check-circle" size={18} /></span>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">{pendingActionCount} en attente de décision</p>
        </Card>
        <Card className="p-4 sm:p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Sources</p>
              <p className="mt-1 text-2xl font-semibold text-foreground">{documentNames.length || uniqueSourceCount}</p>
            </div>
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-muted text-muted-foreground"><Icon name="file" size={18} /></span>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">{examinedEvidenceCount} preuves examinées</p>
        </Card>
      </div>

      {canDecide && !isActive ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-3 shadow-sm sm:px-5">
          <div>
            <p className="text-sm font-semibold text-foreground">Poursuivre l’analyse</p>
            <p className="mt-0.5 text-xs text-muted-foreground">Créez une nouvelle mission à partir de cet objectif sans alourdir le dossier actuel.</p>
          </div>
          <Button variant={showMissionComposer ? "secondary" : "outline"} size="sm" onClick={() => setShowMissionComposer((value) => !value)}>
            <Icon name={showMissionComposer ? "close" : "plus"} size={14} />
            {showMissionComposer ? "Fermer" : "Nouvelle mission similaire"}
          </Button>

              <Button
                variant="outline"
                size="sm"
                className="text-danger-strong hover:border-danger/30 hover:bg-danger-subtle"
                onClick={deleteMission}
              >
                <Icon name="trash" size={14} />
                Supprimer la mission
              </Button>
        </div>
      ) : null}

      {canDecide && !isActive && showMissionComposer ? (
        <AgentMissionComposer
          projectId={projectId}
          initialObjective={run.objective}
          disabled={project.status === "archived"}
          compact
        />
      ) : null}

      <Card className="overflow-hidden">
        <div className="flex gap-1 overflow-x-auto border-b border-border bg-muted/20 p-2" role="tablist" aria-label="Dossier de décision">
          {workspaceTabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex min-w-max items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${activeTab === tab.id ? "bg-surface text-primary shadow-sm ring-1 ring-border" : "text-muted-foreground hover:bg-surface/70 hover:text-foreground"}`}
            >
              <Icon name={tab.icon} size={14} />
              {tab.label}
              {tab.id === "findings" ? <span className="rounded-full bg-muted px-1.5 py-0.5 text-[10px]">{detail.findings.length}</span> : null}
              {tab.id === "actions" ? <span className="rounded-full bg-muted px-1.5 py-0.5 text-[10px]">{detail.actions.length}</span> : null}
            </button>
          ))}
        </div>

        {activeTab === "overview" ? (
          <div className="space-y-5 p-5 sm:p-6">
            <div className="grid gap-5 xl:grid-cols-[1.35fr_0.65fr]">
      <section className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : run.status === "cancelled" ? "neutral" : "amber"} dot>{runStatusLabels[run.status]}</Badge>
                  {averageConfidence !== null ? <Badge tone="blue">Confiance moyenne {averageConfidence}%</Badge> : null}
                </div>
                <details className="mt-4 rounded-xl border border-border bg-surface px-3.5 py-3">
                  <summary className="cursor-pointer list-none text-xs font-semibold text-foreground">Objectif de mission <span className="ml-1 font-normal text-muted-foreground">· afficher</span></summary>
                  <p className="mt-2 text-sm leading-6 text-muted-foreground">{run.objective}</p>
                </details>
                <div className="relative mt-4 rounded-2xl border border-border bg-muted/20 p-4 sm:p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Synthèse exécutive</p>
                      <p className="mt-1 text-xs text-muted-foreground">Conclusion décisionnelle de la mission</p>
                    </div>
                    <Button variant="ghost" size="sm" onClick={() => setSummaryExpanded((value) => !value)}>{summaryExpanded ? "Réduire" : "Lire en entier"}</Button>
                  </div>
                  <div className={`relative mt-3 ${summaryExpanded ? "" : "max-h-52 overflow-hidden"}`}>
                    <MarkdownContent content={run.summary || run.safe_error_message || "Analyse en cours."} className="text-foreground" />
                    {!summaryExpanded ? <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-muted/90 to-transparent" /> : null}
                  </div>
                </div>
              </section>

              <aside className="space-y-3">
                <div className="rounded-2xl border border-border bg-muted/20 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Indicateurs de mission</p>
                  <dl className="mt-3 grid grid-cols-2 gap-3 text-xs">
                    <div><dt className="text-muted-foreground">Durée</dt><dd className="mt-1 font-semibold text-foreground">{durationLabel}</dd></div>
                    <div><dt className="text-muted-foreground">Confiance</dt><dd className="mt-1 font-semibold text-foreground">{averageConfidence !== null ? `${averageConfidence}%` : "—"}</dd></div>
                    <div><dt className="text-muted-foreground">Documents</dt><dd className="mt-1 font-semibold text-foreground">{documentNames.length || uniqueSourceCount}</dd></div>
                    <div><dt className="text-muted-foreground">Preuves</dt><dd className="mt-1 font-semibold text-foreground">{examinedEvidenceCount}</dd></div>
                  </dl>
                </div>
                <div className="rounded-2xl border border-border bg-surface p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Périmètre</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Badge tone="blue">{missionTypeLabels[run.mission_type]}</Badge>
                    <Badge>{analysisDepthLabels[run.analysis_depth]}</Badge>
                    {yearsCovered.length ? <Badge>{yearsCovered[0]} â†’ {yearsCovered[yearsCovered.length - 1]}</Badge> : null}
                  </div>
                  {coverageGaps.length ? <p className="mt-3 text-xs leading-5 text-warning-strong">Couverture à renforcer : {coverageGaps.join(" · ")}</p> : <p className="mt-3 text-xs text-muted-foreground">Aucun manque de couverture signalé par le moteur.</p>}
                </div>
              </aside>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <section className="rounded-2xl border border-border bg-surface">
                <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
                  <div><h3 className="text-sm font-semibold text-foreground">Risques prioritaires</h3><p className="mt-0.5 text-[11px] text-muted-foreground">Les constats à traiter en premier</p></div>
                  <Button variant="ghost" size="sm" onClick={() => setActiveTab("findings")}>Voir tous</Button>
                </div>
                <div className="divide-y divide-border">
                  {topFindings.map((finding) => (
                    <button key={finding.id} type="button" className="flex w-full items-start gap-3 px-4 py-4 text-left hover:bg-muted/30" onClick={() => { setSeverityFilter("all"); setActiveTab("findings"); setExpandedFindings((current) => new Set(current).add(finding.id)); }}>
                      <Badge tone={severityTone(finding.severity)} dot>{severityLabels[finding.severity]}</Badge>
                      <div className="min-w-0 flex-1"><p className="text-sm font-semibold text-foreground">{finding.title}</p><p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{finding.analysis?.impact || finding.description}</p></div>
                      <Icon name="chevron-right" size={14} className="mt-1 text-muted-foreground" />
                    </button>
                  ))}
                  {topFindings.length === 0 ? <p className="px-4 py-8 text-center text-sm text-muted-foreground">Aucun constat prioritaire.</p> : null}
                </div>
              </section>

              <section className="rounded-2xl border border-border bg-surface">
                <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
                  <div><h3 className="text-sm font-semibold text-foreground">Actions prioritaires</h3><p className="mt-0.5 text-[11px] text-muted-foreground">Décisions recommandées par la mission</p></div>
                  <Button variant="ghost" size="sm" onClick={() => setActiveTab("actions")}>Voir toutes</Button>
                </div>
                <div className="divide-y divide-border">
                  {topActions.map((action) => {
                    const owner = typeof action.action_payload.recommended_owner === "string" ? action.action_payload.recommended_owner : null;
                    const dueDays = typeof action.action_payload.recommended_due_days === "number" ? action.action_payload.recommended_due_days : null;
                    return (
                      <button key={action.id} type="button" className="flex w-full items-start gap-3 px-4 py-4 text-left hover:bg-muted/30" onClick={() => setActiveTab("actions")}>
                        <Badge tone={severityTone(action.priority)} dot>{severityLabels[action.priority]}</Badge>
                        <div className="min-w-0 flex-1"><p className="text-sm font-semibold text-foreground">{action.title}</p><p className="mt-1 text-xs text-muted-foreground">{owner || "Responsable à confirmer"}{dueDays !== null ? ` · ${dueDays} j` : ""}</p></div>
                        <Icon name="chevron-right" size={14} className="mt-1 text-muted-foreground" />
                      </button>
                    );
                  })}
                  {topActions.length === 0 ? <p className="px-4 py-8 text-center text-sm text-muted-foreground">Aucune action proposée.</p> : null}
                </div>
              </section>
            </div>

            <div className="flex flex-wrap gap-x-5 gap-y-1 border-t border-border pt-4 text-[11px] text-muted-foreground">
              {run.started_at ? <span>Démarrée le {formatDateTime(run.started_at)}</span> : <span>Mise en file le {formatDateTime(run.queued_at)}</span>}
              {run.completed_at ? <span>Terminée le {formatDateTime(run.completed_at)}</span> : null}
              {run.provider ? <span>{run.provider} · {run.model}</span> : null}
            </div>
          </div>
        ) : null}

        {activeTab === "findings" ? (
          <div className="space-y-4 p-4 sm:p-5">
            <div className="flex flex-col gap-3 rounded-2xl border border-border bg-muted/20 p-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap gap-2">
                {severityFilters.map((filter) => (
                  <button key={filter.id} type="button" onClick={() => setSeverityFilter(filter.id)} className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition ${severityFilter === filter.id ? "border-primary/20 bg-primary-subtle text-primary" : "border-border bg-surface text-muted-foreground hover:text-foreground"}`}>
                    {filter.label} <span className="ml-1 opacity-70">{filter.count}</span>
                  </button>
                ))}
              </div>
              <div className="flex gap-2">
                <Button variant="ghost" size="sm" onClick={() => setExpandedFindings(new Set(filteredFindings.map((finding) => finding.id)))}>Tout développer</Button>
                <Button variant="ghost" size="sm" onClick={() => setExpandedFindings(new Set())}>Tout réduire</Button>
              </div>
            </div>
            <div className="space-y-3">
              {filteredFindings.map((finding) => (
                <Card key={finding.id} className="overflow-hidden">
                  <FindingCard finding={finding} expanded={expandedFindings.has(finding.id)} onToggle={() => toggleFinding(finding.id)} />
                </Card>
              ))}
              {filteredFindings.length === 0 ? <div className="rounded-2xl border border-dashed border-border px-5 py-10 text-center text-sm text-muted-foreground">Aucun constat dans ce niveau de sévérité.</div> : null}
            </div>
          </div>
        ) : null}

        {activeTab === "actions" ? (
          <div className="space-y-3 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-muted/20 px-4 py-3">
              <div><h3 className="text-sm font-semibold text-foreground">Plan d’actions pilotable</h3><p className="mt-0.5 text-xs text-muted-foreground">{detail.actions.length} action{detail.actions.length > 1 ? "s" : ""} · {pendingActionCount} en attente de validation humaine</p></div>
              <Badge tone="purple">Human-in-the-loop</Badge>
            </div>
            {detail.actions.map((action) => {
              const owner = typeof action.action_payload.recommended_owner === "string" ? action.action_payload.recommended_owner : null;
              const expected = typeof action.action_payload.expected_result === "string" ? action.action_payload.expected_result : null;
              const closure = typeof action.action_payload.closure_evidence === "string" ? action.action_payload.closure_evidence : null;
              const dueDays = typeof action.action_payload.recommended_due_days === "number" ? action.action_payload.recommended_due_days : null;
              const risk = typeof action.action_payload.risk_if_not_done === "string" ? action.action_payload.risk_if_not_done : null;
              const dependencies = stringList(action.action_payload.dependencies);
              const execution = detail.executions.find((item) => item.action_id === action.id);
              const task = detail.follow_up_tasks.find((item) => item.action_id === action.id);
              return (
                <article key={action.id} className="rounded-2xl border border-border bg-surface p-4 shadow-sm sm:p-5">
                  <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={severityTone(action.priority)} dot>{severityLabels[action.priority]}</Badge>
                        <Badge tone={actionTone(action.status)}>{actionStatusLabels[action.status]}</Badge>
                        {owner ? <Badge>{owner}</Badge> : null}
                        {dueDays !== null ? <Badge tone="blue">Échéance {dueDays} j</Badge> : null}
                      </div>
                      <h4 className="mt-3 text-base font-semibold text-foreground">{action.title}</h4>
                      <p className="mt-1 text-sm leading-6 text-muted-foreground">{action.description}</p>
                      <div className="mt-4 grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                        {expected ? <div className="rounded-xl bg-muted/40 p-3 text-xs"><span className="font-semibold text-foreground">Résultat attendu</span><p className="mt-1 leading-5 text-muted-foreground">{expected}</p></div> : null}
                        {closure ? <div className="rounded-xl bg-muted/40 p-3 text-xs"><span className="font-semibold text-foreground">Preuve de clôture</span><p className="mt-1 leading-5 text-muted-foreground">{closure}</p></div> : null}
                        {risk ? <div className="rounded-xl bg-muted/40 p-3 text-xs"><span className="font-semibold text-foreground">Risque si non traité</span><p className="mt-1 leading-5 text-muted-foreground">{risk}</p></div> : null}
                      </div>
                      <details className="mt-3 rounded-xl border border-border bg-muted/20 px-3.5 py-3 text-xs">
                        <summary className="cursor-pointer font-semibold text-foreground">Détails, justification et cycle de contrôle</summary>
                        <p className="mt-3 leading-5 text-muted-foreground"><strong className="text-foreground">Justification :</strong> {action.rationale}</p>
                        {dependencies.length ? <p className="mt-2 leading-5 text-muted-foreground"><strong className="text-foreground">Dépendances :</strong> {dependencies.join(" · ")}</p> : null}
                        <ActionLifecycle action={action} execution={execution} />
                        {execution ? (
                          <div className="mt-3 rounded-xl border border-border bg-surface p-3">
                            <div className="flex flex-wrap items-center gap-2"><Badge tone={execution.status === "succeeded" ? "green" : execution.status === "rolled_back" ? "neutral" : execution.status === "failed" ? "red" : "amber"}>{executionStatusLabels[execution.status]}</Badge><span className="font-medium text-foreground">Exécution contrôlée</span></div>
                            {task ? <p className="mt-2 text-muted-foreground">Tâche de suivi : <strong className="text-foreground">{task.title}</strong> · {execution.status === "rolled_back" ? "Annulée par retour arrière" : followUpStatusLabels[task.status]}</p> : null}
                          </div>
                        ) : null}
                      </details>
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-2">
                      {canDecide && run.status === "completed" && action.status === "pending" ? (
                        <><Button size="sm" variant="outline" loading={deciding === action.id} onClick={() => void decide(action, "rejected")}><Icon name="close" size={14} /> Rejeter</Button><Button size="sm" loading={deciding === action.id} onClick={() => void decide(action, "approved")}><Icon name="check" size={14} /> Approuver</Button></>
                      ) : null}
                      {canExecute && run.status === "completed" && action.status === "approved" && !detail.executions.some((item) => item.action_id === action.id && ["succeeded", "rolled_back"].includes(item.status)) ? (
                        <Button size="sm" loading={preparing === action.id} onClick={() => void prepareExecution(action)}><Icon name="play" size={14} />{detail.executions.some((item) => item.action_id === action.id && item.status === "prepared") ? "Renouveler la confirmation" : detail.executions.some((item) => item.action_id === action.id && item.status === "failed") ? "Réessayer l’exécution" : "Préparer l’exécution"}</Button>
                      ) : null}
                      {canExecute && run.status === "completed" && detail.executions.some((item) => item.action_id === action.id && item.status === "succeeded") ? (
                        <Button size="sm" variant="outline" loading={rollingBack === action.id} onClick={() => { setRollbackAction(action); setRollbackComment(""); }}><Icon name="refresh" size={14} /> Annuler l’effet</Button>
                      ) : null}
                    </div>
                  </div>
                </article>
              );
            })}
            {detail.actions.length === 0 ? <div className="rounded-2xl border border-dashed border-border px-5 py-10 text-center text-sm text-muted-foreground">Aucune action proposée.</div> : null}
          </div>
        ) : null}

        {activeTab === "evidence" ? (
          <div className="space-y-4 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-muted/20 px-4 py-3">
              <div><h3 className="text-sm font-semibold text-foreground">Bibliothèque de preuves</h3><p className="mt-0.5 text-xs text-muted-foreground">{citedEvidenceCount} citation{citedEvidenceCount > 1 ? "s" : ""} reliée{citedEvidenceCount > 1 ? "s" : ""} aux constats · {uniqueSourceCount} source{uniqueSourceCount > 1 ? "s" : ""} unique{uniqueSourceCount > 1 ? "s" : ""}</p></div>
              <Badge tone="blue">Traçabilité documentaire</Badge>
            </div>
            <div className="space-y-3">
              {detail.findings.filter((finding) => finding.evidence.length > 0).map((finding) => (
                <section key={`evidence-${finding.id}`} className="rounded-2xl border border-border bg-surface p-4 sm:p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0"><div className="flex flex-wrap gap-2"><Badge tone={severityTone(finding.severity)}>{severityLabels[finding.severity]}</Badge><Badge>{finding.evidence.length} preuve{finding.evidence.length > 1 ? "s" : ""}</Badge></div><h4 className="mt-2 text-sm font-semibold text-foreground">{finding.title}</h4></div>
                    <Button variant="ghost" size="sm" onClick={() => { setSeverityFilter("all"); setExpandedFindings((current) => new Set(current).add(finding.id)); setActiveTab("findings"); }}>Voir le constat</Button>
                  </div>
                  <div className="mt-3 grid gap-2 lg:grid-cols-2">
                    {finding.evidence.map((evidence, index) => <EvidenceSource key={`${finding.id}-library-${index}`} evidence={evidence} index={index} />)}
                  </div>
                </section>
              ))}
              {evidenceRows.length === 0 ? <div className="rounded-2xl border border-dashed border-border px-5 py-10 text-center text-sm text-muted-foreground">Aucune preuve documentaire associée à cette mission.</div> : null}
            </div>
          </div>
        ) : null}

        {activeTab === "audit" ? (
          <div className="grid gap-5 p-4 sm:p-5 xl:grid-cols-2">
            <section className="rounded-2xl border border-border bg-surface">
              <div className="border-b border-border px-4 py-3.5"><h3 className="text-sm font-semibold text-foreground">Plan et outils contrôlés</h3><p className="mt-0.5 text-[11px] text-muted-foreground">Traçabilité de l’exécution de la mission</p></div>
              <div className="space-y-4 p-4">
                {run.plan.map((step, index) => (
                  <div key={`${step.tool ?? "step"}-${index}`} className="flex gap-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-primary-subtle text-xs font-bold text-primary">{step.step ?? index + 1}</span><div><p className="text-sm font-medium text-foreground">{step.tool ? (toolLabels[step.tool] ?? step.tool) : "Étape"}</p><p className="mt-1 text-xs leading-5 text-muted-foreground">{step.purpose ?? ""}</p></div></div>
                ))}
                <div className="border-t border-border pt-4">
                  {detail.tool_calls.map((tool) => (
                    <details key={tool.id} className="mb-2 rounded-lg border border-border bg-muted/15 px-3 py-2 text-xs">
                      <summary className="flex cursor-pointer list-none items-center justify-between gap-3">
                        <span className="font-medium text-foreground">{toolLabels[tool.tool_name] ?? tool.tool_name}</span>
                        <span className="flex items-center gap-2 text-muted-foreground"><Badge tone={tool.status === "succeeded" ? "green" : "red"}>{toolStatusLabels[tool.status]}</Badge>{tool.duration_ms} ms</span>
                      </summary>
                      {tool.output_summary ? <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-surface p-2 font-mono text-[10px] leading-4 text-muted-foreground">{JSON.stringify(tool.output_summary, null, 2)}</pre> : null}
                    </details>
                  ))}
                </div>
              </div>
            </section>
            <section className="rounded-2xl border border-border bg-surface">
              <div className="border-b border-border px-4 py-3.5"><h3 className="text-sm font-semibold text-foreground">Journal d’audit</h3><p className="mt-0.5 text-[11px] text-muted-foreground">Décisions, événements et horodatages</p></div>
              <div className="divide-y divide-border">
                {detail.audit_events.map((event) => (
                  <details key={event.id} className="px-4 py-3 text-xs">
                    <summary className="flex cursor-pointer list-none flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
                      <span className="font-medium text-foreground">{auditEventLabels[event.event_type] ?? event.event_type}</span>
                      <span className="text-muted-foreground">{formatDateTime(event.created_at)}</span>
                    </summary>
                    {Object.keys(event.event_data ?? {}).length ? <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-muted/30 p-2 font-mono text-[10px] leading-4 text-muted-foreground">{JSON.stringify(event.event_data, null, 2)}</pre> : null}
                  </details>
                ))}
                {detail.audit_events.length === 0 ? <p className="px-4 py-8 text-center text-sm text-muted-foreground">Aucun événement d’audit.</p> : null}
              </div>
            </section>
          </div>
        ) : null}
      </Card>

      <Modal
        open={Boolean(executionAction && challenge)}
        onClose={() => { if (!executing) { setExecutionAction(null); setChallenge(null); } }}
        title="Confirmer l’exécution contrôlée"
        description="Cette étape est séparée de l’approbation. Le serveur n’exécutera que l’action autorisée affichée ci-dessous."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => { setExecutionAction(null); setChallenge(null); }} disabled={Boolean(executing)}>Annuler</Button>
            <Button onClick={() => void confirmExecution()} loading={Boolean(executing)} disabled={!challenge || confirmationPhrase !== challenge.confirmation_phrase}>Exécuter maintenant</Button>
          </>
        }
      >
        {challenge ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-primary/20 bg-primary-subtle p-4 text-sm leading-6 text-muted-foreground">
              <strong className="text-foreground">Effet autorisé :</strong> {challenge.effect_preview}
            </div>
            <Field label="Phrase de confirmation" htmlFor="execution-confirmation" hint="Expire dans 5 minutes" required>
              <Input id="execution-confirmation" value={confirmationPhrase} onChange={(event) => setConfirmationPhrase(event.target.value)} placeholder={challenge.confirmation_phrase} autoComplete="off" />
            </Field>
            <p className="rounded-lg bg-muted px-3 py-2 font-mono text-sm text-foreground">{challenge.confirmation_phrase}</p>
            <Field label="Commentaire d’exécution" htmlFor="execution-comment" hint="Optionnel">
              <Textarea id="execution-comment" value={executionComment} onChange={(event) => setExecutionComment(event.target.value)} maxLength={500} />
            </Field>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(rollbackAction)}
        onClose={() => { if (!rollingBack) setRollbackAction(null); }}
        title="Annuler l’effet exécuté"
        description="Le retour arrière annule la tâche de suivi créée, sans supprimer l’historique d’audit."
        size="sm"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => setRollbackAction(null)}
              disabled={Boolean(rollingBack)}
            >
              Conserver l’effet
            </Button>
            <Button
              variant="danger"
              onClick={() => void confirmRollback()}
              loading={Boolean(rollingBack)}
              disabled={rollbackComment.trim().length < 5}
            >
              Confirmer le retour arrière
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="rounded-xl border border-danger/20 bg-danger-subtle p-4 text-sm leading-6 text-muted-foreground">
            La tâche sera marquée comme annulée. Les preuves, décisions, auteurs et horodatages resteront consultables.
          </div>
          <Field
            label="Motif du retour arrière"
            htmlFor="rollback-comment"
            hint="Minimum 5 caractères"
            required
          >
            <Textarea
              id="rollback-comment"
              value={rollbackComment}
              onChange={(event) => setRollbackComment(event.target.value)}
              maxLength={500}
            />
          </Field>
        </div>
      </Modal>
    </div>
  );
}
