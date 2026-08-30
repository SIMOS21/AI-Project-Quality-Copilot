"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { PageHeader } from "@/components/layout/page-header";
import { ProjectFormModal } from "@/components/projects/project-form-modal";
import { Button, buttonClassName } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { Skeleton } from "@/components/ui/skeleton";
import { ProjectStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { createProject, listProjects } from "@/lib/api/projects";
import { formatDate, formatRelativeDate, shortId } from "@/lib/formatters";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import type { Project, ProjectCreateInput, ProjectStatus, ProjectUpdateInput } from "@/types/domain";

function ProjectsContent() {
  const { canCreateProject, user } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { showToast } = useToast();
  const [projects, setProjects] = useState<Project[]>([]);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search);
  const [status, setStatus] = useState<ProjectStatus | "">("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (searchParams.get("create") === "1" && canCreateProject) setCreateOpen(true);
  }, [canCreateProject, searchParams]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await listProjects({ page, pageSize: 20, status, search: debouncedSearch });
      setProjects(response.data);
      setTotal(Number(response.meta.total ?? response.data.length));
      setPages(Number(response.meta.pages ?? 0));
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger les projets.");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, page, status]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => setPage(1), [debouncedSearch, status]);

  async function handleCreate(input: ProjectCreateInput | ProjectUpdateInput) {
    setCreating(true);
    try {
      const response = await createProject(input as ProjectCreateInput);
      showToast({ title: "Projet créé", description: `${response.data.name} est prêt à recevoir ses documents.`, variant: "success" });
      setCreateOpen(false);
      router.push(`/projects/${response.data.id}`);
    } catch (unknownError) {
      throw unknownError instanceof Error ? unknownError : new Error("Impossible de créer le projet.");
    } finally {
      setCreating(false);
    }
  }

  // Les projets archivés représentent une suppression logique.
  // Ils restent conservés côté serveur pour l'audit mais ne sont
  // plus affichés dans l'espace opérationnel.
  const visibleProjects = projects.filter(
    (project) => project.status !== "archived",
  );


  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Portefeuille projet"
        title="Projets"
        description="Gérez les espaces documentaires accessibles, leur statut et leur version de base de connaissances."
        actions={canCreateProject ? <Button onClick={() => setCreateOpen(true)}><Icon name="plus" size={17} />Nouveau projet</Button> : undefined}
      />

      {!canCreateProject && user ? (
        <div className="flex gap-3 rounded-xl border border-primary/[0.15] bg-primary-subtle px-4 py-3 text-sm text-primary" role="note">
          <Icon name="info" size={18} className="mt-0.5 shrink-0" />
          <p className="leading-5">Votre rôle <strong>{user.role}</strong> permet de consulter les projets accessibles, mais pas d’en créer. L’API applique cette règle côté serveur.</p>
        </div>
      ) : null}

      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="relative w-full sm:max-w-sm">
            <Icon name="search" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Rechercher un projet…" className="pl-10" aria-label="Rechercher un projet" />
          </div>
          <div className="flex items-center gap-2">
            <div className="relative min-w-44 flex-1 sm:flex-none">
              <Icon name="filter" size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Select value={status} onChange={(event) => setStatus(event.target.value as ProjectStatus | "")} className="pl-9" aria-label="Filtrer par statut">
                <option value="">Tous les statuts</option>
                <option value="draft">Brouillon</option>
                <option value="active">Actif</option>
                
              </Select>
            </div>
            <Button variant="secondary" size="icon" onClick={() => void load()} aria-label="Actualiser"><Icon name="refresh" size={16} /></Button>
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-4 sm:p-5" aria-busy="true">
            {Array.from({ length: 6 }, (_, index) => <Skeleton key={index} className="h-16 rounded-xl" />)}
          </div>
        ) : error ? (
          <ErrorState compact description={error} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />
        ) : visibleProjects.length === 0 ? (
          <EmptyState
            icon="folder"
            title={search || status ? "Aucun résultat" : "Aucun projet accessible"}
            description={search || status ? "Modifiez les filtres pour élargir la recherche." : canCreateProject ? "Créez le premier espace projet et commencez à centraliser les documents." : "Aucun projet n’est actuellement visible pour votre compte."}
            action={canCreateProject && !search && !status ? <Button onClick={() => setCreateOpen(true)}><Icon name="plus" size={16} />Créer un projet</Button> : undefined}
          />
        ) : (
          <>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[850px] border-collapse">
                <caption className="sr-only">Liste des projets accessibles</caption>
                <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  <tr>
                    <th className="px-5 py-3">Projet</th>
                    <th className="px-4 py-3">Statut</th>
                    <th className="px-4 py-3">Base de connaissances</th>
                    <th className="px-4 py-3">Propriétaire</th>
                    <th className="px-4 py-3">Dernière mise à jour</th>
                    <th className="w-14 px-4 py-3"><span className="sr-only">Ouvrir</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {visibleProjects.map((project) => (
                    <tr key={project.id} className="group transition hover:bg-muted/[0.45]">
                      <td className="px-5 py-4">
                        <Link href={`/projects/${project.id}`} className="block max-w-md">
                          <p className="truncate text-sm font-semibold text-foreground group-hover:text-primary">{project.name}</p>
                          <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">{project.description || "Aucune description"}</p>
                        </Link>
                      </td>
                      <td className="px-4 py-4"><ProjectStatusBadge status={project.status} /></td>
                      <td className="px-4 py-4"><span className="rounded-lg border border-border bg-muted px-2 py-1 font-mono text-[11px] text-muted-foreground">KB v{project.knowledge_base_version}</span></td>
                      <td className="px-4 py-4 text-xs text-muted-foreground" title={project.owner_id}>{user?.id === project.owner_id ? "Vous" : shortId(project.owner_id)}</td>
                      <td className="px-4 py-4">
                        <p className="text-xs font-medium text-foreground">{formatDate(project.updated_at)}</p>
                        <p className="mt-0.5 text-[10px] text-muted-foreground">{formatRelativeDate(project.updated_at)}</p>
                      </td>
                      <td className="px-4 py-4"><Link href={`/projects/${project.id}`} className={buttonClassName("ghost", "icon")} aria-label={`Ouvrir ${project.name}`}><Icon name="chevron-right" size={16} /></Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="divide-y divide-border md:hidden">
              {visibleProjects.map((project) => (
                <Link key={project.id} href={`/projects/${project.id}`} className="block p-4 transition hover:bg-muted/[0.45]">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-foreground">{project.name}</p>
                      <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{project.description || "Aucune description"}</p>
                    </div>
                    <Icon name="chevron-right" size={16} className="mt-1 shrink-0 text-muted-foreground" />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <ProjectStatusBadge status={project.status} />
                    <span className="text-[10px] text-muted-foreground">KB v{project.knowledge_base_version}</span>
                    <span className="text-[10px] text-muted-foreground">· {formatRelativeDate(project.updated_at)}</span>
                  </div>
                </Link>
              ))}
            </div>

            <div className="flex flex-col gap-3 border-t border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <p className="text-xs text-muted-foreground">{total} projet(s) · Page {page} sur {Math.max(1, pages)}</p>
              <div className="flex gap-2">
                <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}><Icon name="chevron-left" size={14} />Précédent</Button>
                <Button variant="secondary" size="sm" disabled={pages === 0 || page >= pages} onClick={() => setPage((value) => value + 1)}>Suivant<Icon name="chevron-right" size={14} /></Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <ProjectFormModal open={createOpen} onClose={() => {
        setCreateOpen(false);
        if (searchParams.get("create") === "1") router.replace("/projects");
      }} onSubmit={handleCreate} loading={creating} />
    </div>
  );
}

export default function ProjectsPage() {
  return (
    <Suspense fallback={<div className="space-y-4"><Skeleton className="h-20 rounded-2xl" /><Skeleton className="h-96 rounded-2xl" /></div>}>
      <ProjectsContent />
    </Suspense>
  );
}
