"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { ActionLifecycle } from "@/components/agents/action-lifecycle";
import { AgentMissionComposer } from "@/components/agents/agent-mission-composer";
import { FindingCard } from "@/components/agents/finding-card";
import {
  actionStatusLabels,
  auditEventLabels,
  executionStatusLabels,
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
import { confirmAgentActionExecution, decideAgentAction, getAgentRun, prepareAgentActionExecution, rollbackAgentActionExecution } from "@/lib/api/agents";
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

export default function AgentRunPage() {
  const params = useParams<{ projectId: string; runId: string }>();
  const { projectId, runId } = params;
  const { user } = useAuth();
  const { showToast } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [detail, setDetail] = useState<AgentRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [deciding, setDeciding] = useState<string | null>(null);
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
  const [error, setError] = useState("");
  const canExecute = useMemo(
    () => ["administrator", "project_manager"].includes(user?.role ?? ""),
    [user?.role],
  );
  const canDecide = useMemo(
    () => ["administrator", "project_manager", "quality_manager"].includes(user?.role ?? ""),
    [user?.role],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [projectResponse, runResponse] = await Promise.all([
        getProject(projectId),
        getAgentRun(projectId, runId),
      ]);
      setProject(projectResponse.data);
      setDetail(runResponse.data);
    } catch (value) {
      setError(value instanceof ApiError ? value.message : "Impossible de charger cette analyse.");
    } finally {
      setLoading(false);
    }
  }, [projectId, runId]);

  useEffect(() => {
    void load();
  }, [load]);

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
      <ProjectHeader project={project} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link className={buttonClassName("ghost", "sm")} href={`/projects/${projectId}/agents`}>
          <Icon name="chevron-left" size={14} /> Toutes les analyses
        </Link>
        <div className="flex flex-wrap gap-2">
          <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : "amber"} dot>{runStatusLabels[run.status]}</Badge>
          <Badge tone="blue">Analyse en lecture seule</Badge>
        </div>
      </div>

      {canDecide ? (
        <AgentMissionComposer
          projectId={projectId}
          initialObjective={run.objective}
          disabled={project.status === "archived"}
          compact
        />
      ) : null}

      <Card className="p-5 sm:p-6">
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Synthèse exécutive</p>
        <h2 className="mt-2 text-lg font-semibold text-foreground">{run.objective}</h2>
        <MarkdownContent content={run.summary || run.safe_error_message || "Analyse en cours."} className="mt-4 text-foreground" />
        <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-muted-foreground">
          <span>Démarrée le {formatDateTime(run.started_at)}</span>
          {run.completed_at ? <span>Terminée le {formatDateTime(run.completed_at)}</span> : null}
          {run.provider ? <span>{run.provider} · {run.model}</span> : null}
        </div>
        {evidenceTool ? (
          <div className="mt-4 rounded-xl border border-primary/10 bg-primary-subtle/35 p-3">
            <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground">
              <span className="font-semibold text-foreground">Couverture de la mission</span>
              <span>{documentNames.length || Number(evidenceMetadata.documents_covered ?? 0)} document(s)</span>
              {yearsCovered.length > 0 ? <span>Périodes : {yearsCovered.join(" · ")}</span> : null}
            </div>
            {coverageGaps.length > 0 ? (
              <p className="mt-2 text-[11px] leading-5 text-warning-strong">
                Axes sans preuve suffisante : {coverageGaps.join(" · ")}
              </p>
            ) : null}
          </div>
        ) : null}
      </Card>

      <div className="grid gap-5 xl:grid-cols-[0.9fr_1.1fr]">
        <Card className="overflow-hidden">
          <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-foreground">Plan et outils contrôlés</h3></div>
          <div className="space-y-4 p-5">
            {run.plan.map((step, index) => (
              <div key={`${step.tool ?? "step"}-${index}`} className="flex gap-3">
                <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-primary-subtle text-xs font-bold text-primary">{step.step ?? index + 1}</span>
                <div><p className="text-sm font-medium text-foreground">{step.tool ? (toolLabels[step.tool] ?? step.tool) : "Étape"}</p><p className="mt-1 text-xs leading-5 text-muted-foreground">{step.purpose ?? ""}</p></div>
              </div>
            ))}
            <div className="border-t border-border pt-4">
              {detail.tool_calls.map((tool) => (
                <div key={tool.id} className="mb-2 flex items-center justify-between gap-3 text-xs">
                  <span className="font-medium text-foreground">{toolLabels[tool.tool_name] ?? tool.tool_name}</span>
                  <span className="flex items-center gap-2 text-muted-foreground"><Badge tone={tool.status === "succeeded" ? "green" : "red"}>{toolStatusLabels[tool.status]}</Badge>{tool.duration_ms} ms</span>
                </div>
              ))}
            </div>
          </div>
        </Card>

        <Card className="overflow-hidden">
          <div className="border-b border-border px-5 py-4 sm:px-6">
            <h3 className="text-sm font-semibold text-foreground">Constats sourcés</h3>
            <p className="mt-1 text-xs text-muted-foreground">
              {examinedEvidenceCount} élément{examinedEvidenceCount > 1 ? "s" : ""} de preuve examiné{examinedEvidenceCount > 1 ? "s" : ""} · {detail.findings.length} constat{detail.findings.length > 1 ? "s" : ""} produit{detail.findings.length > 1 ? "s" : ""}
            </p>
          </div>
          <div className="divide-y divide-border">
            {detail.findings.map((finding) => (
              <FindingCard
                key={finding.id}
                finding={finding}
                expanded={expandedFindings.has(finding.id)}
                onToggle={() => toggleFinding(finding.id)}
              />
            ))}
            {detail.findings.length === 0 ? <p className="px-5 py-8 text-center text-sm text-muted-foreground">Aucun constat.</p> : null}
          </div>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="border-b border-border px-5 py-4 sm:px-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><h3 className="text-sm font-semibold text-foreground">Actions proposées</h3><p className="mt-1 text-xs text-muted-foreground">L’approbation autorise une exécution contrôlée séparée. Une seconde confirmation est obligatoire et chaque effet est réversible.</p></div>
            <Badge tone="purple">Validation humaine</Badge>
          </div>
        </div>
        <div className="divide-y divide-border">
          {detail.actions.map((action) => (
            <article key={action.id} className="px-5 py-5 sm:px-6">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2"><Badge tone={severityTone(action.priority)} dot>{severityLabels[action.priority]}</Badge><Badge tone={actionTone(action.status)}>{actionStatusLabels[action.status]}</Badge></div>
                  <h4 className="mt-2 text-sm font-semibold text-foreground">{action.title}</h4>
                  <p className="mt-1 text-sm leading-6 text-muted-foreground">{action.description}</p>
                  <p className="mt-2 text-xs leading-5 text-muted-foreground"><strong className="text-foreground">Justification :</strong> {action.rationale}</p>
                  {(() => {
                    const execution = detail.executions.find((item) => item.action_id === action.id);
                    const task = detail.follow_up_tasks.find((item) => item.action_id === action.id);
                    if (!execution) return <ActionLifecycle action={action} />;
                    return (
                      <>
                        <ActionLifecycle action={action} execution={execution} />
                        <div className="mt-3 rounded-xl border border-border bg-muted/40 p-3 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone={execution.status === "succeeded" ? "green" : execution.status === "rolled_back" ? "neutral" : execution.status === "failed" ? "red" : "amber"}>{executionStatusLabels[execution.status]}</Badge>
                            <span className="font-medium text-foreground">Exécution contrôlée</span>
                          </div>
                          {task ? (
                            <p className="mt-2 text-muted-foreground">
                              Tâche de suivi : <strong className="text-foreground">{task.title}</strong> · {execution.status === "rolled_back" ? "Annulée par retour arrière" : followUpStatusLabels[task.status]}
                            </p>
                          ) : null}
                          {execution.status === "rolled_back" ? <p className="mt-2 text-muted-foreground">L’effet a été restauré ; l’historique d’audit reste intact.</p> : null}
                        </div>
                      </>
                    );
                  })()}
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  {canDecide && action.status === "pending" ? (
                    <>
                      <Button size="sm" variant="outline" loading={deciding === action.id} onClick={() => void decide(action, "rejected")}><Icon name="close" size={14} /> Rejeter</Button>
                      <Button size="sm" loading={deciding === action.id} onClick={() => void decide(action, "approved")}><Icon name="check" size={14} /> Approuver</Button>
                    </>
                  ) : null}
                  {canExecute && action.status === "approved" && !detail.executions.some((item) => item.action_id === action.id && ["succeeded", "rolled_back"].includes(item.status)) ? (
                    <Button size="sm" loading={preparing === action.id} onClick={() => void prepareExecution(action)}>
                      <Icon name="play" size={14} />
                      {detail.executions.some((item) => item.action_id === action.id && item.status === "prepared")
                        ? "Renouveler la confirmation"
                        : detail.executions.some((item) => item.action_id === action.id && item.status === "failed")
                          ? "Réessayer l’exécution"
                          : "Préparer l’exécution"}
                    </Button>
                  ) : null}
                  {canExecute && detail.executions.some((item) => item.action_id === action.id && item.status === "succeeded") ? (
                    <Button size="sm" variant="outline" loading={rollingBack === action.id} onClick={() => { setRollbackAction(action); setRollbackComment(""); }}><Icon name="refresh" size={14} /> Annuler l’effet</Button>
                  ) : null}
                </div>
              </div>
            </article>
          ))}
          {detail.actions.length === 0 ? <p className="px-5 py-8 text-center text-sm text-muted-foreground">Aucune action proposée.</p> : null}
        </div>
      </Card>

      <Card className="overflow-hidden">
        <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-foreground">Journal d’audit</h3></div>
        <div className="divide-y divide-border">
          {detail.audit_events.map((event) => (
            <div key={event.id} className="flex flex-col gap-1 px-5 py-3 text-xs sm:flex-row sm:items-center sm:justify-between">
              <span className="font-medium text-foreground">{auditEventLabels[event.event_type] ?? event.event_type}</span>
              <span className="text-muted-foreground">{formatDateTime(event.created_at)}</span>
            </div>
          ))}
        </div>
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
