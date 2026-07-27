"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth/auth-provider";
import { LogoMark } from "@/components/ui/icon";

export function ProtectedGate({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [loading, pathname, router, user]);

  if (loading || !user) {
    return (
      <div className="grid min-h-screen place-items-center bg-background px-6">
        <div className="flex flex-col items-center gap-4 text-center">
          <LogoMark />
          <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary/25 border-r-primary" aria-label="Vérification de la session" />
          <p className="text-sm text-muted-foreground">Vérification de votre espace sécurisé…</p>
        </div>
      </div>
    );
  }

  return children;
}

export function PublicOnlyGate({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) router.replace("/dashboard");
  }, [loading, router, user]);

  if (loading || user) {
    return (
      <div className="grid min-h-screen place-items-center bg-background">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary/25 border-r-primary" aria-label="Chargement" />
      </div>
    );
  }
  return children;
}
