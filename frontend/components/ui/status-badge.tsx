import { Badge, type BadgeTone } from "@/components/ui/badge";
import {
  processingStatusLabels,
  projectStatusLabels,
  severityLabels,
} from "@/lib/formatters";
import type {
  DataQualityFindingStatus,
  DataQualityRunStatus,
  DataQualitySeverity,
  ProcessingStatus,
  ProjectStatus,
} from "@/types/domain";

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  const tone: Record<ProjectStatus, BadgeTone> = { draft: "neutral", active: "green", archived: "amber" };
  return <Badge tone={tone[status]} dot>{projectStatusLabels[status]}</Badge>;
}

export function ProcessingStatusBadge({ status }: { status: ProcessingStatus }) {
  const tone: Record<ProcessingStatus, BadgeTone> = {
    uploaded: "blue",
    processing: "amber",
    processed: "green",
    failed: "red",
  };
  return <Badge tone={tone[status]} dot>{processingStatusLabels[status]}</Badge>;
}

export function FindingStatusBadge({ status }: { status: DataQualityFindingStatus }) {
  const tone: Record<DataQualityFindingStatus, BadgeTone> = { passed: "green", warning: "amber", failed: "red" };
  const label = { passed: "Réussi", warning: "Attention", failed: "Échec" }[status];
  return <Badge tone={tone[status]} dot>{label}</Badge>;
}

export function SeverityBadge({ severity }: { severity: DataQualitySeverity }) {
  const tone: Record<DataQualitySeverity, BadgeTone> = {
    info: "blue",
    low: "neutral",
    medium: "amber",
    high: "red",
    critical: "red",
  };
  return <Badge tone={tone[severity]}>{severityLabels[severity]}</Badge>;
}

export function QualityRunStatusBadge({ status }: { status: DataQualityRunStatus }) {
  const tone: Record<DataQualityRunStatus, BadgeTone> = { running: "blue", completed: "green", failed: "red" };
  const label = { running: "En cours", completed: "Terminée", failed: "Échec" }[status];
  return <Badge tone={tone[status]} dot>{label}</Badge>;
}
