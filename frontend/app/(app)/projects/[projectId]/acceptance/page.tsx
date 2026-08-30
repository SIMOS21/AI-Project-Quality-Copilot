"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/empty-state";
import { Icon, type IconName } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { getAcceptanceReadiness } from "@/lib/api/acceptance";
import { getProject } from "@/lib/api/projects";
import { formatDate } from "@/lib/formatters";
import { releaseMatches } from "@/lib/release";
import type {
  AcceptanceCategory,
  AcceptanceCheck,
  AcceptanceCheckStatus,
  AcceptanceReadiness,
} from "@/types/acceptance";
import type { Project } from "@/types/domain";

interface PageData {
  project: Project;
  readiness: AcceptanceReadiness;
}

const CATEGORY_META: Record<AcceptanceCategory, { label: string; icon: IconName; description: string }> = {
  platform: {
    label: "Plateforme",
    icon: "server",
    description: "PostgreSQL, Redis, pgvector et dépendances d’exécution.",
  },
  data: {
    label: "Données",
    icon: "database",
    description: "Corpus actif, processing et base de connaissances.",
  },
  ai: {
    label: "IA & RAG",
    icon: "sparkles",
    description: "Embeddings, qualité, benchmark et missions Agent.",
  },
  governance: {
    label: "Gouvernance",
    icon: "shield",
    description: "Configuration sécurité et garde-fous de déploiement.",
  },
  operations: {
    label: "Opérations",
    icon: "activity",
    description: "Worker, missions bloquées et pilotage des actions.",
  },
};

function statusTone(status: AcceptanceCheckStatus): BadgeTone {
  if (status === "passed") return "green";
  if (status === "warning") return "amber";
  if (status === "failed") return "red";
  return "neutral";
}

function statusLabel(status: AcceptanceCheckStatus): string {
  if (status === "passed") return "Validé";
  if (status === "warning") return "À surveiller";
  if (status === "failed") return "Bloquant";
  return "Non applicable";
}

function readinessLabel(status: AcceptanceReadiness["status"]): string {
  if (status === "ready") return "Prêt techniquement";
  if (status === "ready_with_warnings") return "Prêt techniquement avec réserves";
  return "Bloqué";
}

function readinessTone(status: AcceptanceReadiness["status"]): BadgeTone {
  if (status === "ready") return "green";
  if (status === "ready_with_warnings") return "amber";
  return "red";
}

function CheckRow({ check }: { check: AcceptanceCheck }) {
  return (
    <div className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-semibold text-foreground">{check.label}</p>
          {check.blocking ? <Badge tone={check.status === "failed" ? "red" : "neutral"}>{check.status === "failed" ? "Bloquant" : "Bloquant si échec"}</Badge> : null}
        </div>
        <p className="mt-1 text-xs leading-5 text-muted-foreground">{check.detail}</p>
        {check.observed || check.expected ? (
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-muted-foreground">
            {check.observed ? <span>observé: {check.observed}</span> : null}
            {check.expected ? <span>attendu: {check.expected}</span> : null}
          </div>
        ) : null}
      </div>
      <Badge tone={statusTone(check.status)} dot>{statusLabel(check.status)}</Badge>
    </div>
  );
}

export default function AcceptancePage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const [data, setData] = useState<PageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const [projectResponse, readinessResponse] = await Promise.all([
        getProject(projectId),
        getAcceptanceReadiness(projectId),
      ]);
      setData({ project: projectResponse.data, readiness: readinessResponse.data });
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible de charger la validation.");
    } finally {
      if (isRefresh) setRefreshing(false);
      else setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load]);

  const grouped = useMemo(() => {
    const base: Record<AcceptanceCategory, AcceptanceCheck[]> = {
      data: [],
      governance: [],
      platform: [],
      ai: [],
      operations: [],
    };
    for (const check of data?.readiness.checks ?? []) base[check.category].push(check);
    return base;
  }, [data]);

  if (loading) return <PageSkeleton />;
  if (!data) {
    return (
      <ErrorState
        title="Validation inaccessible"
        description={error ?? "Une erreur inattendue s’est produite."}
        action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>}
      />
    );
  }

  const { project, readiness } = data;
  const evidence = readiness.evidence;
  const releaseAligned = releaseMatches(readiness.release);

  return (
    <div className="space-y-4">
      <ProjectHeader project={project} />

      <div className="rounded-2xl border border-primary/15 bg-primary-subtle/30 px-5 py-4 shadow-card">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-primary">
              <Icon name="check-circle" size={15} /> Validation technique & opérationnelle
            </div>
            <h2 className="mt-2 text-lg font-semibold text-foreground">Préparation à la validation finale</h2>
            <p className="mt-1 max-w-3xl text-xs leading-5 text-muted-foreground">
              État de préparation technique et opérationnelle : disponibilité des services, couverture des données, pipeline IA, orchestration et configuration. Ce score complète, sans remplacer, la préparation métier à la décision.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Badge tone={readinessTone(readiness.status)} dot>{readinessLabel(readiness.status)}</Badge>
            <Button variant="secondary" size="sm" loading={refreshing} onClick={() => void load(true)}>
              <Icon name="refresh" size={15} />Actualiser
            </Button>
          </div>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Préparation technique"
          value={readiness.readiness_score}
          icon="check-circle"
          tone={readiness.blocking_failures > 0 ? "red" : readiness.warnings > 0 ? "amber" : "green"}
          description="Plateforme & services /100"
        />
        <MetricCard label="Blocages" value={readiness.blocking_failures} icon="x-circle" tone={readiness.blocking_failures ? "red" : "green"} description="Critères obligatoires" />
        <MetricCard label="Réserves" value={readiness.warnings} icon="alert" tone={readiness.warnings ? "amber" : "green"} description="À corriger avant déploiement" />
        <MetricCard label="Documents" value={`${evidence.processed_documents}/${evidence.active_documents}`} icon="file" tone={evidence.active_documents > 0 && evidence.processed_documents === evidence.active_documents ? "green" : "amber"} description="Actifs et traités" />
        <MetricCard label="Embeddings" value={`${evidence.embedding_coverage_pct.toFixed(1)}%`} icon="layers" tone={evidence.embedding_coverage_pct >= 95 ? "green" : "amber"} description={`${evidence.embeddings}/${evidence.chunks} chunks`} />
      </div>

      {!releaseAligned ? (
        <div className="rounded-xl border border-danger/20 bg-danger-subtle px-4 py-3 text-xs text-danger-strong">
          Versions applicatives non alignées. Redéployez l’application avant la validation finale.
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader title="Couverture fonctionnelle du projet" description="Signaux persistés utilisés pour préparer les tests finaux." />
          <div className="grid gap-3 p-5 sm:grid-cols-2">
            {[
              ["Qualité", evidence.completed_quality_runs, "quality" as IconName],
              ["Benchmarks", evidence.completed_evaluation_runs, "trend" as IconName],
              ["Missions Agent", evidence.completed_agent_runs, "sparkles" as IconName],
              ["Actions correctives", evidence.corrective_actions, "check-circle" as IconName],
            ].map(([label, value, icon]) => (
              <div key={String(label)} className="rounded-xl border border-border bg-muted/20 p-4">
                <div className="flex items-center gap-2 text-muted-foreground"><Icon name={icon as IconName} size={15} /><span className="text-[10px] font-semibold uppercase tracking-[0.12em]">{String(label)}</span></div>
                <p className="mt-2 text-xl font-semibold text-foreground">{Number(value)}</p>
              </div>
            ))}
          </div>
          <div className="border-t border-border px-5 py-4 text-xs leading-5 text-muted-foreground">
            Actions vérifiées : <span className="font-semibold text-foreground">{evidence.verified_actions}</span> · Propositions Agent en attente : <span className="font-semibold text-foreground">{evidence.pending_agent_action_proposals}</span> · Chunks indexés : <span className="font-semibold text-foreground">{evidence.chunks}</span>
          </div>
        </Card>

        <Card>
          <CardHeader title="Scénario de validation" description="Parcours de recette utilisé pour confirmer les fonctions critiques sans lancer de test destructif depuis cette page." />
          <div className="space-y-3 p-5 text-xs leading-5 text-muted-foreground">
            {[
              "Démarrage de l’application frontend et backend",
              "Tests unitaires, API et PostgreSQL",
              "Import, traitement, indexation et recherche RAG",
              "Chat RAG, citations, cache et fallback",
              "Agents : queue, cancel, retry et recovery",
              "Benchmark RAG reproductible",
              "Actions correctives et preuve de clôture",
              "Sécurité, RBAC, audit et fichiers refusés",
              "Exports PDF / DOCX / JSON",
              "Scénario de démonstration complet sur le projet",
            ].map((item) => (
              <div key={item} className="flex items-start gap-2">
                <Icon name="check" size={14} className="mt-0.5 shrink-0 text-primary" />
                <span>{item}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {(Object.keys(CATEGORY_META) as AcceptanceCategory[]).map((category) => {
        const meta = CATEGORY_META[category];
        const checks = grouped[category];
        return (
          <Card key={category}>
            <CardHeader
              title={<span className="inline-flex items-center gap-2"><Icon name={meta.icon} size={16} />{meta.label}</span>}
              description={meta.description}
              action={<Badge tone={checks.some((item) => item.status === "failed") ? "red" : checks.some((item) => item.status === "warning") ? "amber" : "green"}>{checks.length} contrôle(s)</Badge>}
            />
            <div className="divide-y divide-border">
              {checks.map((check) => <CheckRow key={check.key} check={check} />)}
            </div>
          </Card>
        );
      })}

      <p className="pb-2 text-center text-[10px] text-muted-foreground">
        Snapshot généré le {formatDate(readiness.generated_at, true)} · environnement {readiness.environment} · aucun test destructif exécuté depuis cette page.
      </p>
    </div>
  );
}

