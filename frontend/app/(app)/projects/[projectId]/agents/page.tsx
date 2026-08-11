"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AgentMissionComposer } from "@/components/agents/agent-mission-composer";
import { analysisDepthLabels, missionTypeLabels, runStatusLabels } from "@/components/agents/agent-labels";
import { useAuth } from "@/components/auth/auth-provider";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClassName } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { PageSkeleton } from "@/components/ui/skeleton";
import { listAgentRuns } from "@/lib/api/agents";
import { ApiError } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import { formatDateTime, formatRelativeDate } from "@/lib/formatters";
import type { AgentRun, Project } from "@/types/domain";

function runTone(status: AgentRun["status"]): "green" | "amber" | "red" | "neutral" {
  if (status === "completed") return "green";
  if (status === "failed") return "red";
  if (status === "cancelled") return "neutral";
  return "amber";
}

export default function AgentsPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { user } = useAuth();
  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const canRun = useMemo(
    () => ["administrator", "project_manager", "quality_manager"].includes(user?.role ?? ""),
    [user?.role],
  );

  const load = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError("");
    }
    try {
      const [projectResponse, runsResponse] = await Promise.all([
        getProject(projectId),
        listAgentRuns(projectId),
      ]);
      setProject(projectResponse.data);
      setRuns(runsResponse.data);
    } catch (value) {
      if (!silent) setError(value instanceof ApiError ? value.message : "Impossible de charger les analyses agentiques.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const activeRun = runs.find((run) => ["queued", "running", "cancelling"].includes(run.status));
  const shouldPollActiveRun = Boolean(activeRun);

  useEffect(() => {
    if (!shouldPollActiveRun) return;
    const timer = window.setInterval(() => void load(true), 4000);
    return () => window.clearInterval(timer);
  }, [load, shouldPollActiveRun]);

  if (loading) return <PageSkeleton />;
  if (error || !project) {
    return <ErrorState description={error || "Projet introuvable."} action={<Button onClick={() => void load()}>Réessayer</Button>} />;
  }

  return (
    <div className="space-y-5">
      <ProjectHeader
        project={project}
        actions={canRun ? (
          <a className={buttonClassName("primary", "md")} href="#agent-mission">
            <Icon name="sparkles" size={16} /> Nouvelle mission
          </a>
        ) : undefined}
      />

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="p-4"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Missions</p><p className="mt-1 text-2xl font-semibold text-foreground">{runs.length}</p><p className="mt-1 text-xs text-muted-foreground">Historique auditable</p></Card>
        <Card className="p-4"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Active</p><p className="mt-1 text-2xl font-semibold text-foreground">{activeRun ? 1 : 0}</p><p className="mt-1 text-xs text-muted-foreground">Une mission simultanée par projet</p></Card>
        <Card className="p-4"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Terminées</p><p className="mt-1 text-2xl font-semibold text-foreground">{runs.filter((run) => run.status === "completed").length}</p><p className="mt-1 text-xs text-muted-foreground">Dossiers de décision disponibles</p></Card>
        <Card className="p-4"><p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">À revoir</p><p className="mt-1 text-2xl font-semibold text-foreground">{runs.filter((run) => ["failed", "cancelled"].includes(run.status)).length}</p><p className="mt-1 text-xs text-muted-foreground">Échec ou annulation</p></Card>
      </div>

      {activeRun ? (
        <Card className="border-primary/20 bg-primary-subtle/30 p-5">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2"><Badge tone="amber" dot>{runStatusLabels[activeRun.status]}</Badge><Badge>{missionTypeLabels[activeRun.mission_type]}</Badge><span className="text-xs text-muted-foreground">{activeRun.progress_pct}%</span></div>
              <p className="mt-2 truncate text-sm font-semibold text-foreground">{activeRun.progress_message || activeRun.objective}</p>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface"><div className="h-full rounded-full bg-primary transition-all" style={{ width: `${activeRun.progress_pct}%` }} /></div>
            </div>
            <Link className={buttonClassName("secondary", "sm")} href={`/projects/${projectId}/agents/runs/${activeRun.id}`}><Icon name="eye" size={14} /> Suivre la mission</Link>
          </div>
        </Card>
      ) : null}

      {canRun ? (
        <AgentMissionComposer
          projectId={projectId}
          disabled={project.status === "archived" || Boolean(activeRun)}
        />
      ) : (
        <Card className="p-5 text-sm text-muted-foreground">
          Votre rôle permet de consulter les analyses, mais pas de lancer une nouvelle mission.
        </Card>
      )}

      <Card className="overflow-hidden">
        <div className="border-b border-border px-5 py-4 sm:px-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-foreground">Historique des missions</h2>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                Chaque mission conserve son objectif, ses preuves, ses constats, les décisions humaines et les effets réversibles.
              </p>
            </div>
            <Badge tone="blue" dot>Audit complet</Badge>
          </div>
        </div>

        {runs.length === 0 ? (
          <EmptyState
            icon="sparkles"
            title="Aucune mission agentique"
            description="Configurez une première mission ci-dessus pour obtenir un dossier de décision sourcé."
          />
        ) : (
          <div className="divide-y divide-border">
            {runs.map((run) => (
              <div key={run.id} className="flex flex-col gap-4 px-5 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={runTone(run.status)} dot>{runStatusLabels[run.status]}</Badge>
                    <span className="text-[11px] text-muted-foreground">{formatRelativeDate(run.created_at)}</span>
                  </div>
                  <p className="mt-2 line-clamp-3 text-sm font-medium leading-6 text-foreground">{run.objective}</p>
                  <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    <span>{missionTypeLabels[run.mission_type]} · {analysisDepthLabels[run.analysis_depth]}</span>
                    <span>{run.provider && run.model ? `${run.provider} · ${run.model}` : run.progress_message || "Analyse en préparation"}</span>
                    <span>{run.started_at ? formatDateTime(run.started_at) : `En file depuis ${formatDateTime(run.queued_at)}`}</span>
                  </div>
                </div>
                <Link className={buttonClassName("secondary", "sm")} href={`/projects/${projectId}/agents/runs/${run.id}`}>
                  <Icon name="eye" size={14} /> Ouvrir le dossier
                </Link>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
