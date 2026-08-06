import { Badge } from "@/components/ui/badge";
import { Icon } from "@/components/ui/icon";
import type { DocumentOrigin, FileSecurityStatus } from "@/types/domain";

export function fileSecurityLabel(status: FileSecurityStatus): string {
  if (status === "safe") return "Fichier vérifié";
  if (status === "warning") return "Vérifié avec alerte";
  return "Import historique";
}

export function fileSecurityChecks(report?: Record<string, unknown> | null): string[] {
  const checks = report?.checks;
  return Array.isArray(checks)
    ? checks.filter((item): item is string => typeof item === "string")
    : [];
}

export function fileSecurityDescription(
  status: FileSecurityStatus,
  report?: Record<string, unknown> | null,
): string {
  const warnings = report?.warnings;
  if (Array.isArray(warnings)) {
    const safeWarnings = warnings.filter((item): item is string => typeof item === "string");
    if (safeWarnings.length > 0) return safeWarnings.join("\n");
  }
  if (status === "legacy") {
    return "Ce fichier a été importé avant l’activation du contrôle de sécurité renforcé.";
  }
  return "Signature, structure, contenu actif et lisibilité contrôlés côté serveur.";
}

export function DocumentSecurityBadge({
  status,
  report,
}: {
  status: FileSecurityStatus;
  report?: Record<string, unknown> | null;
}) {
  return (
    <Badge
      tone={status === "safe" ? "green" : status === "warning" ? "amber" : "neutral"}
      dot
      title={fileSecurityDescription(status, report)}
    >
      {fileSecurityLabel(status)}
    </Badge>
  );
}

export function DocumentOriginBadge({ origin }: { origin: DocumentOrigin }) {
  return (
    <Badge tone={origin === "chat_attachment" ? "blue" : "neutral"}>
      <Icon name={origin === "chat_attachment" ? "chat" : "upload"} size={11} />
      {origin === "chat_attachment" ? "Ajouté depuis le Chat IA" : "Bibliothèque projet"}
    </Badge>
  );
}
