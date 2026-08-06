"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useMemo, useState, type MouseEvent, type ReactNode } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Icon, LogoMark, type IconName } from "@/components/ui/icon";
import { getHealth } from "@/lib/api/health";
import { initials, roleLabels } from "@/lib/formatters";
import { APP_RELEASE, releaseMatches } from "@/lib/release";

const navItems: Array<{ href: string; label: string; icon: IconName; exact?: boolean }> = [
  { href: "/dashboard", label: "Tableau de bord", icon: "dashboard" },
  { href: "/projects", label: "Projets", icon: "projects", exact: true },
  { href: "/quality", label: "Vue qualité", icon: "quality" },
  { href: "/settings", label: "Paramètres", icon: "settings" },
];

function isActive(pathname: string, item: (typeof navItems)[number]): boolean {
  if (item.exact) return pathname === item.href || pathname.startsWith(`${item.href}/`);
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function Breadcrumbs({ pathname }: { pathname: string }) {
  const segments = pathname.split("/").filter(Boolean);
  const labels: Record<string, string> = {
    dashboard: "Tableau de bord",
    projects: "Projets",
    documents: "Documents",
    quality: "Qualité",
    chat: "Chat IA",
    agents: "Agents",
    runs: "Exécutions",
    processing: "Traitements",
    search: "Recherche",
    settings: "Paramètres",
  };
  if (segments.length === 0) return null;
  return (
    <nav aria-label="Fil d’Ariane" className="hidden min-w-0 items-center gap-1.5 text-xs text-muted-foreground sm:flex">
      <Link href="/dashboard" className="transition hover:text-foreground">Accueil</Link>
      {segments.map((segment, index) => {
        const href = `/${segments.slice(0, index + 1).join("/")}`;
        const isLast = index === segments.length - 1;
        const label = labels[segment] ?? (segment.length > 16 ? "Projet" : segment);
        return (
          <span key={href} className="flex min-w-0 items-center gap-1.5">
            <Icon name="chevron-right" size={13} />
            {isLast ? (
              <span className="max-w-44 truncate font-medium text-foreground">{label}</span>
            ) : (
              <Link href={href} className="max-w-32 truncate transition hover:text-foreground">{label}</Link>
            )}
          </span>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);
  const [apiRelease, setApiRelease] = useState<string | null>(null);

  useEffect(() => {
    const saved = window.localStorage.getItem("aqc_sidebar_collapsed");
    setCollapsed(saved === "true");
  }, []);

  useEffect(() => setMobileOpen(false), [pathname]);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const response = await getHealth();
        if (!cancelled) {
          setApiHealthy(true);
          setApiRelease(response.data.release);
        }
      } catch {
        if (!cancelled) {
          setApiHealthy(false);
          setApiRelease(null);
        }
      }
    };
    void check();
    const interval = window.setInterval(check, 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  const releaseAligned = releaseMatches(apiRelease);

  const currentSection = useMemo(
    () => navItems.find((item) => isActive(pathname, item))?.label ?? "Workspace",
    [pathname],
  );

  const toggleCollapsed = () => {
    setCollapsed((value) => {
      window.localStorage.setItem("aqc_sidebar_collapsed", String(!value));
      return !value;
    });
  };

  const SidebarContent = ({ mobile = false }: { mobile?: boolean }) => (
    <>
      <div className={`flex h-16 items-center border-b border-sidebar-border px-4 ${collapsed && !mobile ? "justify-center" : "gap-3"}`}>
        <LogoMark className="h-8 w-8 rounded-lg" />
        {collapsed && !mobile ? null : (
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold tracking-tight text-white">Quality Copilot</p>
            <p className="truncate text-[10px] uppercase tracking-[0.14em] text-slate-500">AI Project Workspace</p>
          </div>
        )}
        {mobile ? (
          <Button variant="ghost" size="icon" className="ml-auto text-slate-300 hover:bg-white/10 hover:text-white" onClick={() => setMobileOpen(false)} aria-label="Fermer la navigation">
            <Icon name="close" size={18} />
          </Button>
        ) : null}
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-5">
        {collapsed && !mobile ? null : <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-600">Navigation</p>}
        <nav className="space-y-1" aria-label="Navigation principale">
          {navItems.map((item) => {
            const active = isActive(pathname, item);
            return (
              <Link
                key={item.href}
                href={item.href}
                title={collapsed && !mobile ? item.label : undefined}
                className={`group flex h-10 items-center rounded-xl text-sm font-medium transition ${collapsed && !mobile ? "justify-center px-0" : "gap-3 px-3"} ${
                  active
                    ? "bg-white text-slate-950 shadow-sm"
                    : "text-slate-400 hover:bg-white/[0.06] hover:text-white"
                }`}
              >
                <Icon name={item.icon} size={18} className={active ? "text-primary" : "text-slate-500 group-hover:text-slate-300"} />
                {collapsed && !mobile ? null : <span>{item.label}</span>}
              </Link>
            );
          })}
        </nav>

        <div className="mt-auto pt-6">
          {collapsed && !mobile ? (
            <div className={`mx-auto h-2 w-2 rounded-full ${apiHealthy === true ? "bg-success" : apiHealthy === false ? "bg-danger" : "bg-slate-600"}`} title={apiHealthy === true ? "API connectée" : apiHealthy === false ? "API indisponible" : "Vérification API"} />
          ) : (
            <div className="rounded-xl border border-white/[0.07] bg-white/[0.035] p-3">
              <div className="flex items-center gap-2.5">
                <span className={`h-2 w-2 rounded-full ${apiHealthy === true ? "bg-success" : apiHealthy === false ? "bg-danger" : "animate-pulse bg-slate-500"}`} aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-300">API FastAPI</p>
                  <p className="text-[10px] text-slate-500">{apiHealthy === true ? "Services opérationnels" : apiHealthy === false ? "Connexion indisponible" : "Vérification…"}</p>
                  <p className={`mt-1 text-[9px] font-semibold ${releaseAligned ? "text-slate-600" : "text-amber-400"}`}>
                    Interface {APP_RELEASE}{apiRelease ? ` · API ${apiRelease}` : ""}
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {!mobile ? (
        <button
          type="button"
          onClick={toggleCollapsed}
          className="flex h-11 items-center justify-center border-t border-sidebar-border text-slate-500 transition hover:bg-white/[0.04] hover:text-slate-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-400"
          aria-label={collapsed ? "Déployer la barre latérale" : "Réduire la barre latérale"}
        >
          <Icon name={collapsed ? "chevron-right" : "chevron-left"} size={17} />
        </button>
      ) : null}
    </>
  );

  return (
    <div className="min-h-screen bg-background">
      <aside className={`fixed inset-y-0 left-0 z-40 hidden flex-col border-r border-sidebar-border bg-sidebar transition-[width] duration-200 lg:flex ${collapsed ? "w-[72px]" : "w-64"}`}>
        <SidebarContent />
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-sm lg:hidden" onMouseDown={(event: MouseEvent<HTMLDivElement>) => {
          if (event.target === event.currentTarget) setMobileOpen(false);
        }}>
          <aside className="flex h-full w-[min(86vw,300px)] flex-col bg-sidebar shadow-modal">
            <SidebarContent mobile />
          </aside>
        </div>
      ) : null}

      <div className={`min-h-screen transition-[padding] duration-200 ${collapsed ? "lg:pl-[72px]" : "lg:pl-64"}`}>
        <header className="sticky top-0 z-30 flex h-16 items-center border-b border-border bg-surface/90 px-4 backdrop-blur-xl sm:px-6 lg:static lg:px-8">
          <Button variant="ghost" size="icon" className="mr-2 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Ouvrir la navigation">
            <Icon name="menu" size={19} />
          </Button>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold text-foreground sm:hidden">{currentSection}</p>
            <Breadcrumbs pathname={pathname} />
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2">
            <div className="hidden items-center gap-2 rounded-lg border border-border bg-muted/50 px-2.5 py-1.5 text-[11px] text-muted-foreground md:flex">
              <span className={`h-1.5 w-1.5 rounded-full ${apiHealthy === true ? "bg-success" : apiHealthy === false ? "bg-danger" : "bg-slate-400"}`} />
              {apiHealthy === true
                ? releaseAligned
                  ? `API connectée · ${APP_RELEASE}`
                  : `Versions différentes : UI ${APP_RELEASE} / API ${apiRelease}`
                : apiHealthy === false
                  ? "API hors ligne"
                  : "Connexion…"}
            </div>
            <Button variant="ghost" size="icon" aria-label="Notifications centralisées à venir" title="Notifications centralisées à venir" disabled>
              <Icon name="bell" size={18} />
            </Button>
            <div className="relative">
              <button
                type="button"
                onClick={() => setProfileOpen((value) => !value)}
                className="flex h-10 items-center gap-2 rounded-xl border border-transparent px-1.5 transition hover:border-border hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30 sm:pr-2.5"
                aria-expanded={profileOpen}
                aria-haspopup="menu"
              >
                <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary-subtle text-xs font-semibold text-primary">{initials(user?.full_name ?? "Utilisateur")}</span>
                <span className="hidden max-w-36 text-left sm:block">
                  <span className="block truncate text-xs font-semibold text-foreground">{user?.full_name}</span>
                  <span className="block truncate text-[10px] text-muted-foreground">{user ? roleLabels[user.role] : ""}</span>
                </span>
                <Icon name="chevron-down" size={14} className="hidden text-muted-foreground sm:block" />
              </button>
              {profileOpen ? (
                <div className="absolute right-0 mt-2 w-64 overflow-hidden rounded-xl border border-border bg-surface p-2 shadow-modal" role="menu">
                  <div className="border-b border-border px-3 py-3">
                    <p className="truncate text-sm font-semibold text-foreground">{user?.full_name}</p>
                    <p className="mt-0.5 truncate text-xs text-muted-foreground">{user?.email}</p>
                    {user ? <Badge tone="blue" className="mt-2">{roleLabels[user.role]}</Badge> : null}
                  </div>
                  <Link href="/settings" className="mt-1 flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-muted-foreground transition hover:bg-muted hover:text-foreground" role="menuitem" onClick={() => setProfileOpen(false)}>
                    <Icon name="settings" size={16} /> Paramètres
                  </Link>
                  <button type="button" onClick={logout} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium text-danger-strong transition hover:bg-danger-subtle" role="menuitem">
                    <Icon name="logout" size={16} /> Se déconnecter
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1600px] px-4 pb-16 pt-6 sm:px-6 lg:px-8 lg:pb-20 lg:pt-8">{children}</main>
      </div>
    </div>
  );
}
