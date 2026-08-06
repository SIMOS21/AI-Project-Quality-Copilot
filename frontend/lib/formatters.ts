import type {
  DataQualityDimension,
  DataQualitySeverity,
  DocumentType,
  ProcessingStatus,
  ProjectStatus,
  UserRole,
} from "@/types/domain";

export function formatDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    ...(withTime ? { timeStyle: "short" } : {}),
  }).format(date);
}

export function formatRelativeDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  const deltaSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat("fr-FR", { numeric: "auto" });
  const ranges: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ["year", 31_536_000],
    ["month", 2_592_000],
    ["week", 604_800],
    ["day", 86_400],
    ["hour", 3_600],
    ["minute", 60],
  ];
  for (const [unit, seconds] of ranges) {
    if (Math.abs(deltaSeconds) >= seconds) {
      return formatter.format(Math.round(deltaSeconds / seconds), unit);
    }
  }
  return "à l’instant";
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 o";
  const units = ["o", "Ko", "Mo", "Go"];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** index;
  return `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: index === 0 ? 0 : 1 }).format(value)} ${units[index]}`;
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value)} %`;
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat("fr-FR").format(value);
}

export function shortId(value: string, length = 8): string {
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("") || "U";
}

export const roleLabels: Record<UserRole, string> = {
  administrator: "Administrateur",
  project_manager: "Chef de projet",
  quality_manager: "Responsable qualité",
  project_member: "Membre projet",
};

export const projectStatusLabels: Record<ProjectStatus, string> = {
  draft: "Brouillon",
  active: "Actif",
  archived: "Archivé",
};

export const documentTypeLabels: Record<DocumentType, string> = {
  kickoff_report: "Rapport de lancement",
  audit_report: "Rapport d’audit",
  quality_checklist: "Checklist qualité",
  action_plan: "Plan d’action",
  skill_matrix: "Matrice de compétences",
  activity_report: "Rapport d’activité",
  other: "Autre document",
};

export const processingStatusLabels: Record<ProcessingStatus, string> = {
  uploaded: "Importé",
  processing: "Traitement",
  processed: "Traité",
  failed: "Échec",
};

export const severityLabels: Record<DataQualitySeverity, string> = {
  info: "Information",
  low: "Faible",
  medium: "Moyenne",
  high: "Élevée",
  critical: "Critique",
};

export const dimensionLabels: Record<DataQualityDimension, string> = {
  completeness: "Complétude",
  uniqueness: "Unicité",
  freshness: "Fraîcheur",
  validity: "Validité",
  reliability: "Fiabilité",
};

export function readMetricNumber(
  metrics: Record<string, unknown> | null | undefined,
  key: string,
): number | null {
  const value = metrics?.[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function readMetricRecord(
  metrics: Record<string, unknown> | null | undefined,
  key: string,
): Record<string, number> {
  const value = metrics?.[key];
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const result: Record<string, number> = {};
  for (const [entryKey, entryValue] of Object.entries(value)) {
    if (typeof entryValue === "number" && Number.isFinite(entryValue)) {
      result[entryKey] = entryValue;
    }
  }
  return result;
}

export function formatDateTime(
  value: string | Date | null | undefined,
): string {
  if (!value) return "—";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}
