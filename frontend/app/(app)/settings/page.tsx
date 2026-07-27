"use client";

import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Icon } from "@/components/ui/icon";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, API_BASE_URL } from "@/lib/api/client";
import { getHealth } from "@/lib/api/health";
import { getTokenExpiry } from "@/lib/auth/token-storage";
import { formatDate, initials, roleLabels, shortId } from "@/lib/formatters";
import type { HealthData } from "@/types/domain";

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const [health, setHealth] = useState<HealthData | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [expiry, setExpiry] = useState<number | null>(null);

  const checkHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const response = await getHealth();
      setHealth(response.data);
    } catch (unknownError) {
      setHealth(null);
      setHealthError(unknownError instanceof ApiError ? unknownError.message : "Connexion impossible.");
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    setExpiry(getTokenExpiry());
    void checkHealth();
  }, [checkHealth]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Compte et environnement"
        title="Paramètres"
        description="Consultez votre identité, votre rôle et l’état de la connexion au backend."
      />

      <div className="grid gap-5 xl:grid-cols-[0.9fr_1.1fr]">
        <Card>
          <CardHeader title="Profil actuel" description="Informations renvoyées par l’endpoint sécurisé /auth/me." />
          <div className="p-5 sm:p-6">
            <div className="flex items-center gap-4">
              <span className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-primary-subtle text-lg font-semibold text-primary">{initials(user?.full_name ?? "Utilisateur")}</span>
              <div className="min-w-0">
                <p className="truncate text-base font-semibold text-foreground">{user?.full_name}</p>
                <p className="mt-1 truncate text-sm text-muted-foreground">{user?.email}</p>
                {user ? <Badge tone="blue" className="mt-2">{roleLabels[user.role]}</Badge> : null}
              </div>
            </div>
            <dl className="mt-6 grid gap-4 border-t border-border pt-5 sm:grid-cols-2">
              <div><dt className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Identifiant</dt><dd className="mt-1 font-mono text-xs text-foreground" title={user?.id}>{user ? shortId(user.id, 16) : "—"}</dd></div>
              <div><dt className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Statut</dt><dd className="mt-1 text-xs font-semibold text-success-strong">{user?.is_active ? "Compte actif" : "Compte désactivé"}</dd></div>
              <div><dt className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Rôle</dt><dd className="mt-1 text-xs font-semibold text-foreground">{user ? roleLabels[user.role] : "—"}</dd></div>
              <div><dt className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Expiration locale du token</dt><dd className="mt-1 text-xs font-semibold text-foreground">{expiry ? formatDate(new Date(expiry).toISOString(), true) : "—"}</dd></div>
            </dl>
            <div className="mt-6 rounded-xl border border-warning/20 bg-warning-subtle p-4 text-xs leading-5 text-warning-strong">
              <div className="flex gap-2"><Icon name="shield" size={17} className="mt-0.5 shrink-0" /><p><strong>Limitation connue :</strong> le backend actuel fournit un bearer token au client. Son stockage est isolé dans un module local. Une future évolution pourra utiliser des cookies HttpOnly et un mécanisme de renouvellement côté serveur.</p></div>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="Connectivité de la plateforme" description="État réel de FastAPI, PostgreSQL et Redis." action={<Button variant="secondary" size="sm" onClick={() => void checkHealth()} loading={healthLoading}><Icon name="refresh" size={14} />Tester</Button>} />
          <div className="p-5 sm:p-6">
            {healthLoading ? (
              <div className="space-y-3"><Skeleton className="h-16" /><Skeleton className="h-16" /><Skeleton className="h-16" /></div>
            ) : health ? (
              <div className="space-y-3">
                {[
                  ["API FastAPI", health.status === "ok", health.service, "server"],
                  ["PostgreSQL + pgvector", health.database === "ok", health.database, "database"],
                  ["Redis", health.redis === "ok", health.redis, "activity"],
                ].map(([label, ok, detail, icon]) => (
                  <div key={String(label)} className="flex items-center gap-3 rounded-xl border border-border bg-muted/30 p-4">
                    <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${ok ? "bg-success-subtle text-success-strong" : "bg-danger-subtle text-danger"}`}><Icon name={icon as "server" | "database" | "activity"} size={18} /></span>
                    <div className="min-w-0 flex-1"><p className="text-sm font-semibold text-foreground">{label}</p><p className="mt-0.5 text-xs text-muted-foreground">Statut retourné : {String(detail)}</p></div>
                    <Badge tone={ok ? "green" : "red"} dot>{ok ? "Opérationnel" : "Indisponible"}</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-xl border border-danger/20 bg-danger-subtle p-4 text-sm text-danger-strong" role="alert">
                <div className="flex gap-3"><Icon name="alert" size={18} className="mt-0.5 shrink-0" /><div><p className="font-semibold">Backend inaccessible</p><p className="mt-1 text-xs leading-5">{healthError}</p></div></div>
              </div>
            )}
            <div className="mt-5 border-t border-border pt-5">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">URL API configurée</p>
              <code className="mt-2 block overflow-x-auto rounded-xl border border-border bg-slate-950 px-3.5 py-3 text-[11px] text-slate-300">{API_BASE_URL}</code>
            </div>
          </div>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <CardHeader title="Session sécurisée" description="La déconnexion efface le jeton local et ferme l’accès aux routes protégées." />
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-muted text-muted-foreground"><Icon name="lock" size={18} /></span>
            <div><p className="text-sm font-semibold text-foreground">Terminer la session actuelle</p><p className="mt-1 text-xs leading-5 text-muted-foreground">Les données du serveur ne sont pas supprimées. Vous serez redirigé vers la page de connexion.</p></div>
          </div>
          <Button variant="danger" onClick={logout}><Icon name="logout" size={16} />Se déconnecter</Button>
        </div>
      </Card>
    </div>
  );
}
