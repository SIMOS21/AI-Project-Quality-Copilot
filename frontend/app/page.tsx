"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth/auth-provider";
import { LogoMark } from "@/components/ui/icon";

export default function HomePage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading) router.replace(user ? "/dashboard" : "/login");
  }, [loading, router, user]);

  return (
    <main className="grid min-h-screen place-items-center bg-background">
      <div className="flex flex-col items-center gap-4 text-center">
        <LogoMark />
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary/20 border-r-primary" />
        <p className="text-sm text-muted-foreground">Ouverture de votre espace qualité…</p>
      </div>
    </main>
  );
}
