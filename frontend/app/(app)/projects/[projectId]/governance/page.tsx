"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { getGovernancePosture, listSecurityAuditEvents } from "@/lib/api/governance";
import { getProject } from "@/lib/api/projects";
import { formatDate } from "@/lib/formatters";
import type { Project } from "@/types/domain";
import type { GovernancePosture, SecurityAuditEvent } from "@/types/governance";

interface PageData {
  project: Project;
  posture: GovernancePosture;
  audit: SecurityAuditEvent[];
}

function controlTone(status: "active" | "warning" | "disabled"): "green" | "amber" | "red" {
  if (status === "active") return "green";
  if (status === "warning") return "amber";
  return "red";
}

function controlLabel(status: "active" | "warning" | "disabled"): string {
  if (status === "active") return "Actif";
  if (status === "warning") return "À vérifier";
  return "Désactivé";
}

function outcomeTone(outcome: string): "green" | "amber" | "red" | "neutral" {
  if (outcome === "success") return "green";
  if (outcome === "denied") return "amber";
  if (outcome === "failed") return "red";
  return "neutral";
}

function Capability({ value }: { value: boolean }) {
  return value ? (
    <span className="inline-flex items-center gap-1 text-success"><Icon name="check-circle" size={14} /> Oui</span>
  ) : (
    <span className="inline-flex items-center gap-1 text-muted-foreground"><Icon name="close" size={14} /> Non</span>
  );
}

export default function GovernancePage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const [data, setData] = useState<PageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, postureResponse, auditResponse] = await Promise.all([
        getProject(projectId),
        getGovernancePosture(projectId),
        listSecurityAuditEvents(projectId),
      ]);
      setData({
        project: projectResponse.data,
        posture: postureResponse.data,
        audit: auditResponse.data,
      });
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible de charger la gouvernance.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { void load(); }, [load]);

  const mutationCount = useMemo(() => data?.audit.filter((item) => item.method !== "GET").length ?? 0, [data]);

  if (loading) return <PageSkeleton />;
  if (!data) return <ErrorState title="Gouvernance inaccessible" description={error ?? "Une erreur inattendue s'est produite."} />;

  const { project, posture, audit } = data;

  return (
    <div className="space-y-4">
      <ProjectHeader project={project} />

      <div className="rounded-2xl border border-primary/15 bg-primary-subtle/30 px-5 py-4 shadow-card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-primary">
              <Icon name="shield" size={15} /> Sécurité & gouvernance
            </div>
            <h2 className="mt-2 text-lg font-semibold text-foreground">Posture de sécurité et gouvernance</h2>
            <p className="mt-1 max-w-3xl text-xs leading-5 text-muted-foreground">
              Contrôles actifs, exposition des providers IA, matrice RBAC et audit trail des mutations API sans stockage des secrets ni du contenu des requêtes.
            </p>
          </div>
          <Badge tone={posture.warning_controls > 0 ? "amber" : "green"}>{posture.warning_controls > 0 ? `${posture.warning_controls} contrôle(s) à vérifier` : "Contrôles maîtrisés"}</Badge>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Score sécurité" value={posture.security_score} icon="shield" tone={posture.security_score >= 85 ? "green" : "amber"} description="Contrôles configurés" />
        <MetricCard label="Contrôles actifs" value={posture.active_controls} icon="check-circle" tone="green" description="Mesures appliquées" />
        <MetricCard label="Événements 24 h" value={posture.audit_events_24h} icon="activity" description={`${mutationCount} mutation(s) chargée(s)`} />
        <MetricCard label="Requêtes refusées" value={posture.failed_requests_24h} icon="lock" tone={posture.failed_requests_24h > 0 ? "amber" : "green"} description="HTTP 4xx/5xx audités" />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader title="Contrôles de sécurité" description="État des protections effectivement configurées et contrôlées par la plateforme." />
          <div className="divide-y divide-border">
            {posture.controls.map((control) => (
              <div key={control.key} className="flex items-start justify-between gap-4 px-5 py-4">
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-foreground">{control.label}</p>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">{control.detail}</p>
                </div>
                <Badge tone={controlTone(control.status)}>{controlLabel(control.status)}</Badge>
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Exposition IA" description="Signal de gouvernance pour les données envoyées hors de la plateforme." />
            <div className="space-y-3 px-5 pb-5">
              <div className="flex items-center justify-between rounded-xl border border-border p-3">
                <div><p className="text-xs font-semibold">LLM externe</p><p className="mt-1 text-[11px] text-muted-foreground">Provider configuré</p></div>
                <Badge tone={posture.external_llm_enabled ? "amber" : "green"}>{posture.external_llm_enabled ? "Externe" : "Local"}</Badge>
              </div>
              <div className="flex items-center justify-between rounded-xl border border-border p-3">
                <div><p className="text-xs font-semibold">Embeddings externes</p><p className="mt-1 text-[11px] text-muted-foreground">Provider configuré</p></div>
                <Badge tone={posture.external_embedding_enabled ? "amber" : "green"}>{posture.external_embedding_enabled ? "Externe" : "Local"}</Badge>
              </div>
              <div className="rounded-xl border border-border bg-muted/30 p-3 text-xs leading-5 text-muted-foreground">
                Rôle courant : <span className="font-semibold text-foreground">{posture.actor_role}</span> · Portée : <span className="font-semibold text-foreground">{posture.access_scope}</span>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader title="Principes de gouvernance" description="Règles appliquées à la plateforme." />
            <div className="space-y-2 px-5 pb-5 text-xs leading-5 text-muted-foreground">
              <p>• Les sorties IA restent rattachées à des preuves et à une validation humaine.</p>
              <p>• Les tokens, mots de passe et corps de requête ne sont jamais écrits dans l’audit de sécurité.</p>
              <p>• Les ressources projet non autorisées sont masquées par une réponse 404.</p>
              <p>• Les actions correctives nécessitent preuve de clôture puis vérification humaine.</p>
            </div>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader title="Matrice RBAC" description="Capacités serveur par rôle dans le modèle d’accès actuel." />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] border-collapse text-xs">
            <thead className="bg-muted/50 text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
              <tr><th className="px-5 py-3">Rôle</th><th className="px-4 py-3">Lire projet</th><th className="px-4 py-3">Modifier</th><th className="px-4 py-3">IA / Agents</th><th className="px-4 py-3">Actions</th><th className="px-4 py-3">Utilisateurs</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {posture.role_matrix.map((row) => (
                <tr key={row.role}>
                  <td className="px-5 py-4"><p className="font-semibold text-foreground">{row.label}</p><p className="mt-1 text-[10px] text-muted-foreground">{row.role}</p></td>
                  <td className="px-4 py-4"><Capability value={row.read_project} /></td>
                  <td className="px-4 py-4"><Capability value={row.modify_project} /></td>
                  <td className="px-4 py-4"><Capability value={row.run_ai} /></td>
                  <td className="px-4 py-4"><Capability value={row.manage_actions} /></td>
                  <td className="px-4 py-4"><Capability value={row.administer_users} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader title="Audit trail sécurité" description="Dernières mutations du projet. Aucun payload, secret ou contenu documentaire n’est conservé ici." />
        {audit.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-muted-foreground">Aucun événement de mutation n’a encore été enregistré pour ce projet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse text-xs">
              <thead className="bg-muted/50 text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                <tr><th className="px-5 py-3">Événement</th><th className="px-4 py-3">Méthode</th><th className="px-4 py-3">Route</th><th className="px-4 py-3">Résultat</th><th className="px-4 py-3">Requête</th><th className="px-4 py-3">Date</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {audit.map((item) => (
                  <tr key={item.id}>
                    <td className="px-5 py-4 font-semibold text-foreground">{item.event_type}</td>
                    <td className="px-4 py-4 font-mono text-[11px]">{item.method}</td>
                    <td className="max-w-md truncate px-4 py-4 font-mono text-[10px] text-muted-foreground" title={item.path}>{item.path}</td>
                    <td className="px-4 py-4"><Badge tone={outcomeTone(item.outcome)}>{item.status_code} · {item.outcome}</Badge></td>
                    <td className="px-4 py-4 font-mono text-[10px] text-muted-foreground">{item.request_id.slice(0, 8)}…</td>
                    <td className="px-4 py-4 text-muted-foreground">{formatDate(item.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
