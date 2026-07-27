import { ProtectedGate } from "@/components/auth/auth-gate";
import { AppShell } from "@/components/layout/app-shell";

export default function ApplicationLayout({ children }: { children: React.ReactNode }) {
  return (
    <ProtectedGate>
      <AppShell>{children}</AppShell>
    </ProtectedGate>
  );
}
