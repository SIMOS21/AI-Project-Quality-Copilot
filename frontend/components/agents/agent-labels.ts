import type {
  AgentActionStatus,
  AgentExecutionStatus,
  AgentFollowUpStatus,
  AgentRunStatus,
  AgentSeverity,
  AgentToolCallStatus,
} from "@/types/domain";

export const runStatusLabels: Record<AgentRunStatus, string> = {
  running: "En cours",
  completed: "Terminée",
  failed: "Échec",
};

export const toolStatusLabels: Record<AgentToolCallStatus, string> = {
  succeeded: "Réussi",
  failed: "Échec",
};

export const severityLabels: Record<AgentSeverity, string> = {
  info: "Information",
  low: "Faible",
  medium: "Moyen",
  high: "Élevé",
  critical: "Critique",
};

export const actionStatusLabels: Record<AgentActionStatus, string> = {
  pending: "En attente",
  approved: "Approuvée",
  rejected: "Rejetée",
};

export const executionStatusLabels: Record<AgentExecutionStatus, string> = {
  prepared: "Préparée",
  succeeded: "Exécutée",
  failed: "Échec",
  rolled_back: "Restaurée",
};

export const followUpStatusLabels: Record<AgentFollowUpStatus, string> = {
  open: "Ouverte",
  cancelled: "Annulée",
};

export const toolLabels: Record<string, string> = {
  project_snapshot: "Instantané du projet",
  quality_snapshot: "Instantané qualité",
  document_evidence_search: "Recherche de preuves documentaires",
  grounded_synthesis: "Synthèse sourcée",
};

export const categoryLabels: Record<string, string> = {
  document_evidence: "Preuve documentaire",
  documentation: "Documentation",
  quality: "Qualité",
};

export const auditEventLabels: Record<string, string> = {
  run_started: "Analyse démarrée",
  run_completed: "Analyse terminée",
  run_failed: "Analyse échouée",
  action_decided: "Décision humaine enregistrée",
  action_execution_prepared: "Exécution préparée",
  action_executed: "Action exécutée",
  action_execution_failed: "Exécution échouée",
  action_rolled_back: "Retour arrière effectué",
};
