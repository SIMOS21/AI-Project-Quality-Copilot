"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { AuthShell } from "@/components/auth/auth-shell";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { ApiError } from "@/lib/api/client";

function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const registered = searchParams.get("registered") === "1";

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Renseignez votre adresse e-mail et votre mot de passe.");
      return;
    }
    setLoading(true);
    try {
      await login(email.trim(), password);
      const next = searchParams.get("next");
      router.replace(next?.startsWith("/") ? next : "/dashboard");
    } catch (unknownError) {
      setError(
        unknownError instanceof ApiError
          ? unknownError.status === 401
            ? "Adresse e-mail ou mot de passe incorrect."
            : unknownError.message
          : "La connexion n’a pas pu être finalisée.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      eyebrow="Espace sécurisé"
      title="Ravi de vous revoir"
      description="Connectez-vous pour piloter vos projets, documents et indicateurs de qualité technique."
    >
      {registered ? (
        <div className="mb-5 flex gap-3 rounded-xl border border-success/20 bg-success-subtle p-3.5 text-sm text-success-strong" role="status">
          <Icon name="check-circle" size={18} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold">Compte créé avec succès</p>
            <p className="mt-0.5 text-xs leading-5">Vous pouvez maintenant vous connecter avec vos identifiants.</p>
          </div>
        </div>
      ) : null}

      {error ? (
        <div className="mb-5 flex gap-3 rounded-xl border border-danger/20 bg-danger-subtle p-3.5 text-sm text-danger-strong" role="alert">
          <Icon name="alert" size={18} className="mt-0.5 shrink-0" />
          <p className="leading-5">{error}</p>
        </div>
      ) : null}

      <form className="space-y-5" onSubmit={onSubmit} noValidate>
        <Field label="Adresse e-mail" htmlFor="email" required>
          <div className="relative">
            <Icon name="mail" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              placeholder="prenom.nom@entreprise.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="pl-10"
              required
            />
          </div>
        </Field>

        <Field label="Mot de passe" htmlFor="password" required>
          <div className="relative">
            <Icon name="lock" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              placeholder="Votre mot de passe"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="px-10"
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((value) => !value)}
              className="absolute right-2 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
              aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
            >
              <Icon name="eye" size={17} />
            </button>
          </div>
        </Field>

        <Button type="submit" className="w-full" size="lg" loading={loading}>
          {loading ? "Connexion…" : "Se connecter"}
          {!loading ? <Icon name="arrow-up-right" size={17} /> : null}
        </Button>
      </form>

      <div className="mt-6 flex items-center gap-3 text-xs text-muted-foreground">
        <span className="h-px flex-1 bg-border" />
        Nouveau sur la plateforme ?
        <span className="h-px flex-1 bg-border" />
      </div>
      <Link href="/register" className="mt-4 flex h-10 w-full items-center justify-center rounded-xl border border-border bg-surface text-sm font-medium text-foreground transition hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30">
        Créer un compte
      </Link>
    </AuthShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="grid min-h-screen place-items-center bg-background"><div className="h-5 w-5 animate-spin rounded-full border-2 border-primary/20 border-r-primary" /></div>}>
      <LoginForm />
    </Suspense>
  );
}
