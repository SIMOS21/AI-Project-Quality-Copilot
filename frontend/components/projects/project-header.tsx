"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Icon } from "@/components/ui/icon";
import { ProjectStatusBadge } from "@/components/ui/status-badge";
import { formatDate, shortId } from "@/lib/formatters";
import type { Project } from "@/types/domain";

export function ProjectHeader({ project, actions }: { project: Project; actions?: ReactNode }) {
  const pathname = usePathname();
  const tabs = [
    { href: `/projects/${project.id}`, label: "Vue d’ensemble", icon: "dashboard" as const, exact: true },
    { href: `/projects/${project.id}/documents`, label: "Documents", icon: "file" as const },
    { href: `/projects/${project.id}/processing`, label: "Traitements", icon: "activity" as const },
    { href: `/projects/${project.id}/quality`, label: "Qualité", icon: "quality" as const },
    { href: `/projects/${project.id}/evaluation`, label: "Évaluation", icon: "trend" as const },
    { href: `/projects/${project.id}/search`, label: "Recherche", icon: "search" as const },
    { href: `/projects/${project.id}/chat`, label: "Chat IA", icon: "chat" as const },
    { href: `/projects/${project.id}/agents`, label: "Agents", icon: "sparkles" as const },
    { href: `/projects/${project.id}/actions`, label: "Actions", icon: "check-circle" as const },
    { href: `/projects/${project.id}/governance`, label: "Gouvernance", icon: "shield" as const },
    { href: `/projects/${project.id}/reports`, label: "Rapports", icon: "download" as const },
    { href: `/projects/${project.id}/acceptance`, label: "Validation", icon: "check-circle" as const },
  ];

  return (
    <div className="overflow-hidden rounded-2xl border border-border bg-surface shadow-card">
      {project.status === "archived" ? (
        <div className="flex items-center gap-2 border-b border-warning/20 bg-warning-subtle px-5 py-2.5 text-xs font-medium text-warning-strong sm:px-6">
          <Icon name="archive" size={15} /> Ce projet est archivé. Les modifications sont désactivées côté API.
        </div>
      ) : null}
      <div className="flex flex-col gap-5 px-5 py-5 sm:px-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <ProjectStatusBadge status={project.status} />
            <span className="rounded-full border border-border bg-muted px-2.5 py-0.5 font-mono text-[10px] text-muted-foreground">KB v{project.knowledge_base_version}</span>
          </div>
          <h1 className="mt-3 truncate text-2xl font-semibold tracking-tight text-foreground">{project.name}</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-muted-foreground">
            {project.description || "Aucune description n’a encore été ajoutée à ce projet."}
          </p>
          <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-muted-foreground">
            <span>Créé le {formatDate(project.created_at)}</span>
            <span>Mis à jour le {formatDate(project.updated_at)}</span>
            <span title={project.owner_id}>Propriétaire {shortId(project.owner_id)}</span>
          </div>
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap gap-2">{actions}</div> : null}
      </div>
      <nav className="flex gap-1 overflow-x-auto border-t border-border px-3 sm:px-5" aria-label="Navigation du projet">
        {tabs.map((tab) => {
          const active = tab.exact ? pathname === tab.href : pathname.startsWith(tab.href);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              className={`relative flex h-12 shrink-0 items-center gap-2 px-3 text-xs font-semibold transition ${active ? "text-primary" : "text-muted-foreground hover:text-foreground"}`}
            >
              <Icon name={tab.icon} size={16} />
              {tab.label}
              {active ? <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-primary" /> : null}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
