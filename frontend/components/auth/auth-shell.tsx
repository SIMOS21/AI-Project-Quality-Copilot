import type { ReactNode } from "react";
import { Icon, LogoMark } from "@/components/ui/icon";

export function AuthShell({
  eyebrow,
  title,
  description,
  children,
}: {
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <main className="min-h-screen bg-background lg:grid lg:grid-cols-[minmax(380px,0.9fr)_minmax(560px,1.1fr)]">
      <section className="relative hidden min-h-screen overflow-hidden border-r border-slate-800 bg-slate-950 p-10 text-white lg:flex lg:flex-col lg:justify-between xl:p-14">
        <div className="absolute -right-32 -top-32 h-96 w-96 rounded-full bg-blue-600/[0.15] blur-3xl" aria-hidden="true" />
        <div className="absolute -bottom-24 -left-24 h-80 w-80 rounded-full bg-emerald-500/10 blur-3xl" aria-hidden="true" />
        <div className="relative">
          <div className="flex items-center gap-3">
            <LogoMark />
            <div>
              <p className="text-sm font-semibold tracking-tight">AI Project Quality Copilot</p>
              <p className="text-xs text-slate-400">Quality intelligence workspace</p>
            </div>
          </div>
          <div className="mt-24 max-w-lg">
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-blue-300">Pilotage qualité augmenté</p>
            <h2 className="mt-5 text-4xl font-semibold leading-tight tracking-tight xl:text-5xl">
              Transformez vos documents projet en décisions fiables.
            </h2>
            <p className="mt-5 max-w-md text-base leading-7 text-slate-300">
              Centralisez les preuves, surveillez l’ingestion et mesurez la qualité technique dans un espace sécurisé et traçable.
            </p>
          </div>
        </div>
        <div className="relative grid gap-3 text-sm text-slate-300 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
          {[
            ["shield", "Accès sécurisé", "JWT et rôles métier"],
            ["layers", "Documents versionnés", "PDF, DOCX, XLSX, TXT"],
            ["trend", "Qualité mesurable", "Contrôles déterministes"],
          ].map(([icon, label, copy]) => (
            <div key={label} className="rounded-2xl border border-white/10 bg-white/[0.04] p-4 backdrop-blur-sm">
              <Icon name={icon as "shield" | "layers" | "trend"} size={18} className="text-blue-300" />
              <p className="mt-3 font-medium text-white">{label}</p>
              <p className="mt-1 text-xs text-slate-400">{copy}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="flex min-h-screen items-center justify-center px-5 py-10 sm:px-8 lg:px-12">
        <div className="w-full max-w-md">
          <div className="mb-9 flex items-center gap-3 lg:hidden">
            <LogoMark />
            <div>
              <p className="text-sm font-semibold text-foreground">AI Project Quality Copilot</p>
              <p className="text-xs text-muted-foreground">Quality intelligence workspace</p>
            </div>
          </div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-primary">{eyebrow}</p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-foreground">{title}</h1>
          <p className="mt-3 text-sm leading-6 text-muted-foreground">{description}</p>
          <div className="mt-8">{children}</div>
          <p className="mt-8 text-center text-[11px] leading-5 text-muted-foreground">
            Vos droits sont contrôlés côté API. Ne partagez jamais votre session ou votre mot de passe.
          </p>
        </div>
      </section>
    </main>
  );
}
