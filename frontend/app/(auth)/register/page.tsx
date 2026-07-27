"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useMemo, useState } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { AuthShell } from "@/components/auth/auth-shell";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { ApiError } from "@/lib/api/client";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const requirements = useMemo(
    () => [
      { label: "12 caractères minimum", valid: password.length >= 12 },
      { label: "Une lettre majuscule", valid: /[A-Z]/.test(password) },
      { label: "Une lettre minuscule", valid: /[a-z]/.test(password) },
      { label: "Un chiffre", valid: /\d/.test(password) },
    ],
    [password],
  );

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (fullName.trim().length < 2) {
      setError("Le nom complet doit contenir au moins deux caractères.");
      return;
    }
    if (!email.trim()) {
      setError("Renseignez une adresse e-mail valide.");
      return;
    }
    if (!requirements.every((item) => item.valid)) {
      setError("Le mot de passe ne respecte pas toutes les exigences de sécurité.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }

    setLoading(true);
    try {
      await register({ fullName: fullName.trim(), email: email.trim(), password });
      router.replace("/login?registered=1");
    } catch (unknownError) {
      setError(
        unknownError instanceof ApiError
          ? unknownError.code === "EMAIL_ALREADY_EXISTS"
            ? "Un compte existe déjà avec cette adresse e-mail."
            : unknownError.message
          : "La création du compte n’a pas pu être finalisée.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      eyebrow="Créer votre espace"
      title="Rejoignez Quality Copilot"
      description="Votre compte public est créé avec le rôle membre projet. Les rôles privilégiés sont gérés par un administrateur."
    >
      {error ? (
        <div className="mb-5 flex gap-3 rounded-xl border border-danger/20 bg-danger-subtle p-3.5 text-sm text-danger-strong" role="alert">
          <Icon name="alert" size={18} className="mt-0.5 shrink-0" />
          <p className="leading-5">{error}</p>
        </div>
      ) : null}

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <Field label="Nom complet" htmlFor="fullName" required>
          <div className="relative">
            <Icon name="user" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input id="fullName" autoComplete="name" placeholder="Prénom Nom" value={fullName} onChange={(event) => setFullName(event.target.value)} className="pl-10" required />
          </div>
        </Field>
        <Field label="Adresse e-mail" htmlFor="email" required>
          <div className="relative">
            <Icon name="mail" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input id="email" type="email" autoComplete="email" placeholder="prenom.nom@entreprise.com" value={email} onChange={(event) => setEmail(event.target.value)} className="pl-10" required />
          </div>
        </Field>
        <Field label="Mot de passe" htmlFor="password" required>
          <div className="relative">
            <Icon name="lock" size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <Input id="password" type={showPassword ? "text" : "password"} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} className="px-10" required />
            <button type="button" onClick={() => setShowPassword((value) => !value)} className="absolute right-2 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}>
              <Icon name="eye" size={17} />
            </button>
          </div>
        </Field>

        <div className="grid grid-cols-2 gap-x-3 gap-y-2 rounded-xl border border-border bg-muted/60 p-3">
          {requirements.map((item) => (
            <div key={item.label} className={`flex items-center gap-1.5 text-[11px] ${item.valid ? "text-success-strong" : "text-muted-foreground"}`}>
              <Icon name={item.valid ? "check-circle" : "clock"} size={13} /> {item.label}
            </div>
          ))}
        </div>

        <Field label="Confirmer le mot de passe" htmlFor="confirmPassword" required>
          <Input id="confirmPassword" type={showPassword ? "text" : "password"} autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required />
        </Field>

        <Button type="submit" className="mt-2 w-full" size="lg" loading={loading}>
          {loading ? "Création…" : "Créer mon compte"}
          {!loading ? <Icon name="arrow-up-right" size={17} /> : null}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-muted-foreground">
        Déjà inscrit ?{" "}
        <Link href="/login" className="font-semibold text-primary hover:underline">Se connecter</Link>
      </p>
    </AuthShell>
  );
}
