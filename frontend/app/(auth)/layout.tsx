import { PublicOnlyGate } from "@/components/auth/auth-gate";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return <PublicOnlyGate>{children}</PublicOnlyGate>;
}
