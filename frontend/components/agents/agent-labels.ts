import type {
  AgentActionStatus,
  AgentAnalysisDepth,
  AgentExecutionStatus,
  AgentFollowUpStatus,
  AgentMissionType,
  AgentRunStatus,
  AgentSeverity,
  AgentToolCallStatus,
} from "@/types/domain";

export const runStatusLabels: Record<AgentRunStatus, string> = {
  queued: "En file",
  running: "En cours",
  cancelling: "Annulation…",
  cancelled: "Annulée",
  completed: "Terminée",
  failed: "Échec",
};

export const missionTypeLabels: Record<AgentMissionType, string> = {
  longitudinal: "Audit longitudinal",
  risks: "Risques et gouvernance",
  delivery: "Délais, budget et livraison",
  documentation: "Conformité documentaire",
  custom: "Mission personnalisée",
};

export const analysisDepthLabels: Record<AgentAnalysisDepth, string> = {
  concise: "Concise",
  standard: "Standard",
  deep: "Approfondie",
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
  planning: "Planning",
  scope: "Périmètre",
  governance: "Gouvernance",
  finance: "Finance",
  risk: "Risques",
  performance: "Performance",
};

export const auditEventLabels: Record<string, string> = {
  run_queued: "Mission mise en file",
  run_started: "Analyse démarrée",
  run_completed: "Analyse terminée",
  run_failed: "Analyse échouée",
  run_dispatch_failed: "Démarrage du worker impossible",
  run_cancellation_requested: "Annulation demandée",
  run_cancelled: "Mission annulée",
  run_timed_out: "Délai maximal dépassé",
  stale_run_recovered: "Mission bloquée récupérée",
  run_retried: "Mission relancée",
  retry_requested: "Relance demandée",
  action_decided: "Décision humaine enregistrée",
  action_execution_prepared: "Exécution préparée",
  action_executed: "Action exécutée",
  action_execution_failed: "Exécution échouée",
  action_rolled_back: "Retour arrière effectué",
};
