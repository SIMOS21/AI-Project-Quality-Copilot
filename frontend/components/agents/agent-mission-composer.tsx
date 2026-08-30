"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { useToast } from "@/components/ui/toast";
import { runQualityAgent } from "@/lib/api/agents";
import { ApiError } from "@/lib/api/client";
import type { AgentAnalysisDepth, AgentMissionType } from "@/types/domain";

const MISSION_TEMPLATES: Array<{
  id: AgentMissionType;
  label: string;
  description: string;
  objective: string;
}> = [
  {
    id: "longitudinal",
    label: "Audit longitudinal",
    description: "Compare la référence initiale, les changements et l’état le plus récent.",
    objective:
      "Réalise un audit longitudinal du projet. Compare les engagements initiaux aux résultats réellement observés. Identifie les objectifs atteints, partiellement atteints ou non atteints, les retards persistants, les risques, les changements de périmètre, les restructurations et les incohérences entre documents. Produis des constats sourcés, hiérarchisés par sévérité, puis un plan d’actions priorisé sans exécuter de modification automatique.",
  },
  {
    id: "risks",
    label: "Risques et gouvernance",
    description: "Contrôle risques, responsabilités, décisions et plans de traitement.",
    objective:
      "Analyse les risques et la gouvernance du projet. Identifie les risques critiques ou substantiels, les incidents, les responsabilités vacantes ou ambiguës, les actions sans propriétaire ou échéance, les décisions non tracées et les contrôles manquants. Propose des mesures correctives sourcées, mesurables et priorisées, sans modification automatique.",
  },
  {
    id: "delivery",
    label: "Délais, budget et livraison",
    description: "Cherche les écarts de planning, budget, périmètre et critères d’acceptation.",
    objective:
      "Évalue la capacité du projet à tenir ses engagements de livraison. Analyse les jalons, retards, dépendances, budget, décaissements, réallocations, changements de périmètre et critères d’acceptation. Distingue les faits établis des informations manquantes et propose un plan de sécurisation avec responsables, échéances et preuves de clôture.",
  },
  {
    id: "documentation",
    label: "Conformité documentaire",
    description: "Évalue couverture, cohérence, versions et actualité des documents.",
    objective:
      "Audite la qualité documentaire du projet. Vérifie la couverture des documents attendus, leur actualité, les contradictions entre versions, les décisions non justifiées, les données manquantes et les éléments obsolètes. Produis une liste sourcée des écarts et un plan de remédiation priorisé.",
  },
  {
    id: "custom",
    label: "Mission personnalisée",
    description: "Définis librement le problème métier à résoudre.",
    objective: "",
  },
];

const DEPTHS: Array<{ id: AgentAnalysisDepth; label: string; hint: string }> = [
  { id: "concise", label: "Concise", hint: "Décision rapide · preuves ciblées" },
  { id: "standard", label: "Standard", hint: "Équilibre couverture / délai" },
  { id: "deep", label: "Approfondie", hint: "Couverture élargie · comparaison multi-sources" },
];

interface AgentMissionComposerProps {
  projectId: string;
  disabled?: boolean;
  initialObjective?: string;
  compact?: boolean;
}

interface MissionDraft {
  templateId: AgentMissionType;
  objective: string;
  analysisDepth: AgentAnalysisDepth;
  periodStart: string;
  periodEnd: string;
}

export function AgentMissionComposer({
  projectId,
  disabled = false,
  initialObjective,
  compact = false,
}: AgentMissionComposerProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const [templateId, setTemplateId] = useState<AgentMissionType>(initialObjective ? "custom" : "longitudinal");
  const [objective, setObjective] = useState(initialObjective ?? MISSION_TEMPLATES[0]!.objective);
  const [analysisDepth, setAnalysisDepth] = useState<AgentAnalysisDepth>("standard");
  const [periodStart, setPeriodStart] = useState("");
  const [periodEnd, setPeriodEnd] = useState("");
  const [running, setRunning] = useState(false);
  const draftKey = `aqc_agent_mission_${projectId}`;

  useEffect(() => {
    if (initialObjective) return;
    const saved = window.sessionStorage.getItem(draftKey);
    if (!saved) return;
    try {
      const draft = JSON.parse(saved) as Partial<MissionDraft>;
      if (typeof draft.objective === "string" && draft.objective.trim().length >= 10) {
        setTemplateId(draft.templateId ?? "custom");
        setObjective(draft.objective);
        setAnalysisDepth(draft.analysisDepth ?? "standard");
        setPeriodStart(draft.periodStart ?? "");
        setPeriodEnd(draft.periodEnd ?? "");
      }
    } catch {
      if (saved.trim().length >= 10) {
        setTemplateId("custom");
        setObjective(saved);
      }
    }
  }, [draftKey, initialObjective]);

  useEffect(() => {
    if (objective.trim().length < 10) return;
    const draft: MissionDraft = { templateId, objective, analysisDepth, periodStart, periodEnd };
    window.sessionStorage.setItem(draftKey, JSON.stringify(draft));
  }, [analysisDepth, draftKey, objective, periodEnd, periodStart, templateId]);

  const selectedTemplate = useMemo(
    () => MISSION_TEMPLATES.find((item) => item.id === templateId) ?? MISSION_TEMPLATES[0]!,
    [templateId],
  );
  const startYear = periodStart ? Number(periodStart) : null;
  const endYear = periodEnd ? Number(periodEnd) : null;
  const periodInvalid = Boolean(startYear && endYear && startYear > endYear);
  const objectiveError = objective.trim().length > 0 && objective.trim().length < 10
    ? "Décris le problème métier avec au moins 10 caractères."
    : objective.length > 4000
      ? "L’objectif dépasse 4000 caractères."
      : undefined;

  function changeTemplate(nextId: AgentMissionType) {
    setTemplateId(nextId);
    const template = MISSION_TEMPLATES.find((item) => item.id === nextId);
    if (template && template.id !== "custom") setObjective(template.objective);
  }

  async function launch() {
    const cleaned = objective.trim();
    if (cleaned.length < 10 || cleaned.length > 4000 || periodInvalid || disabled || running) return;
    setRunning(true);
    try {
      const response = await runQualityAgent(projectId, {
        objective: cleaned,
        mission_type: templateId,
        analysis_depth: analysisDepth,
        period_start_year: startYear,
        period_end_year: endYear,
        document_ids: [],
      });
      showToast({
        title: response.data.run.status === "completed" ? "Mission terminée" : "Mission lancée",
        description: response.data.run.status === "completed"
          ? "Le dossier de décision est prêt."
          : "L’analyse continue en arrière-plan. Vous pouvez suivre sa progression ou l’annuler.",
        variant: "success",
      });
      window.sessionStorage.removeItem(draftKey);
      router.push(`/projects/${projectId}/agents/runs/${response.data.run.id}`);
    } catch (error) {
      showToast({
        title: "Mission impossible",
        description: error instanceof ApiError ? error.message : "La mission n’a pas pu être lancée.",
        variant: "error",
      });
    } finally {
      setRunning(false);
    }
  }

  return (
    <Card id="agent-mission" className="overflow-hidden">
      <CardHeader
        title={compact ? "Relancer une mission" : "Configurer une mission d’analyse"}
        description={compact
          ? "Réutilisez l’objectif avec un autre niveau de profondeur ou une autre période."
          : "Cadrez le problème métier. L’agent travaille en arrière-plan, conserve les preuves et ne modifie rien sans validation humaine."}
        action={<Badge tone="purple">Contrôlé · traçable · annulable</Badge>}
      />
      <div className="grid gap-5 p-5 xl:grid-cols-[18rem_1fr]">
        <div className="space-y-4">
          <Field label="Type de mission" htmlFor="agent-template" hint="Cadre d’analyse">
            <Select
              id="agent-template"
              value={templateId}
              onChange={(event) => changeTemplate(event.target.value as AgentMissionType)}
              disabled={disabled || running}
            >
              {MISSION_TEMPLATES.map((template) => <option key={template.id} value={template.id}>{template.label}</option>)}
            </Select>
            <p className="text-xs leading-5 text-muted-foreground">{selectedTemplate.description}</p>
          </Field>

          <div>
            <p className="text-xs font-medium text-foreground">Profondeur d’analyse</p>
            <div className="mt-2 grid gap-2">
              {DEPTHS.map((depth) => (
                <button
                  key={depth.id}
                  type="button"
                  onClick={() => setAnalysisDepth(depth.id)}
                  disabled={disabled || running}
                  className={`rounded-xl border px-3 py-2.5 text-left transition ${analysisDepth === depth.id ? "border-primary bg-primary-subtle" : "border-border bg-surface hover:border-primary/40"}`}
                >
                  <span className="block text-xs font-semibold text-foreground">{depth.label}</span>
                  <span className="mt-0.5 block text-[11px] leading-4 text-muted-foreground">{depth.hint}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <Field label="Début" htmlFor="agent-period-start" hint="Optionnel">
              <Input id="agent-period-start" type="number" min={1900} max={2200} value={periodStart} onChange={(event) => setPeriodStart(event.target.value)} placeholder="2017" disabled={disabled || running} />
            </Field>
            <Field label="Fin" htmlFor="agent-period-end" hint="Optionnel" error={periodInvalid ? "Période invalide" : undefined}>
              <Input id="agent-period-end" type="number" min={1900} max={2200} value={periodEnd} onChange={(event) => setPeriodEnd(event.target.value)} placeholder="2026" disabled={disabled || running} />
            </Field>
          </div>
        </div>

        <div className="space-y-4">
          <Field label="Objectif métier" htmlFor="agent-objective" hint={`${objective.length}/4000`} error={objectiveError} required>
            <Textarea
              id="agent-objective"
              value={objective}
              onChange={(event) => {
                setObjective(event.target.value);
                if (templateId !== "custom") setTemplateId("custom");
              }}
              rows={compact ? 6 : 9}
              maxLength={4000}
              disabled={disabled || running}
              placeholder="Exemple : compare les engagements initiaux aux résultats actuels, identifie les écarts, impacts et décisions prioritaires…"
            />
          </Field>

          {!compact ? (
            <div className="rounded-xl border border-border bg-muted/45 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-foreground"><Icon name="layers" size={14} /> Plan prévu avant exécution</div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {["Contexte projet et qualité", "Recherche hybride multi-sources", "Constats et écarts métier", "Synthèse et actions sous validation"].map((item, index) => (
                  <div key={item} className="flex items-center gap-2 text-[11px] text-muted-foreground"><span className="grid h-5 w-5 place-items-center rounded-md bg-surface font-semibold text-primary">{index + 1}</span>{item}</div>
                ))}
              </div>
            </div>
          ) : null}

          <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="max-w-2xl text-xs leading-5 text-muted-foreground">
              Le lancement retourne immédiatement un dossier de mission. Le worker traite ensuite les étapes et publie la progression en direct.
            </p>
            <Button onClick={() => void launch()} loading={running} disabled={disabled || objective.trim().length < 10 || objective.length > 4000 || periodInvalid}>
              <Icon name="sparkles" size={16} /> Lancer la mission
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
