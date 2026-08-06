"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { useToast } from "@/components/ui/toast";
import { runQualityAgent } from "@/lib/api/agents";
import { ApiError } from "@/lib/api/client";

const MISSION_TEMPLATES = [
  {
    id: "longitudinal",
    label: "Audit longitudinal",
    description: "Compare une référence initiale avec la situation la plus récente.",
    objective:
      "Réalise un audit longitudinal du projet. Compare les engagements initiaux aux résultats réellement observés. Identifie les objectifs atteints, partiellement atteints ou non atteints, les retards persistants, les risques, les changements de périmètre, les restructurations et les incohérences entre documents. Produis des constats sourcés, hiérarchisés par sévérité, puis un plan d’actions priorisé sans exécuter de modification automatique.",
  },
  {
    id: "risks",
    label: "Risques et gouvernance",
    description: "Contrôle les risques, responsabilités, décisions et plans de traitement.",
    objective:
      "Analyse les risques et la gouvernance du projet. Identifie les risques critiques ou substantiels, les incidents, les responsabilités vacantes ou ambiguës, les actions sans propriétaire ou échéance, les décisions non tracées et les contrôles manquants. Propose des mesures correctives sourcées, mesurables et priorisées, sans modification automatique.",
  },
  {
    id: "delivery",
    label: "Délais, budget et livraison",
    description: "Cherche les écarts de planning, de budget et de périmètre.",
    objective:
      "Évalue la capacité du projet à tenir ses engagements de livraison. Analyse les jalons, retards, dépendances, budget, décaissements, réallocations, changements de périmètre et critères d’acceptation. Distingue les faits établis des informations manquantes et propose un plan de sécurisation avec responsables, échéances et preuves de clôture.",
  },
  {
    id: "documentation",
    label: "Conformité documentaire",
    description: "Évalue la couverture, la cohérence et l’actualité des documents.",
    objective:
      "Audite la qualité documentaire du projet. Vérifie la couverture des documents attendus, leur actualité, les contradictions entre versions, les décisions non justifiées, les données manquantes et les éléments obsolètes. Produis une liste sourcée des écarts et un plan de remédiation priorisé.",
  },
  {
    id: "custom",
    label: "Mission personnalisée",
    description: "Définis librement le problème métier à résoudre.",
    objective: "",
  },
] as const;

interface AgentMissionComposerProps {
  projectId: string;
  disabled?: boolean;
  initialObjective?: string;
  compact?: boolean;
}

export function AgentMissionComposer({
  projectId,
  disabled = false,
  initialObjective,
  compact = false,
}: AgentMissionComposerProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const initialTemplate = initialObjective ? "custom" : "longitudinal";
  const [templateId, setTemplateId] = useState(initialTemplate);
  const [objective, setObjective] = useState(
    initialObjective ?? MISSION_TEMPLATES[0].objective,
  );
  const [running, setRunning] = useState(false);
  const draftKey = `aqc_agent_mission_${projectId}`;

  useEffect(() => {
    if (initialObjective) return;
    const saved = window.sessionStorage.getItem(draftKey);
    if (saved && saved.trim().length >= 10) {
      setTemplateId("custom");
      setObjective(saved);
    }
  }, [draftKey, initialObjective]);

  useEffect(() => {
    if (objective.trim().length >= 10) {
      window.sessionStorage.setItem(draftKey, objective);
    }
  }, [draftKey, objective]);

  const selectedTemplate = useMemo(
    () => MISSION_TEMPLATES.find((item) => item.id === templateId) ?? MISSION_TEMPLATES[0],
    [templateId],
  );
  const objectiveError =
    objective.trim().length > 0 && objective.trim().length < 10
      ? "Décris le problème métier avec au moins 10 caractères."
      : undefined;

  function changeTemplate(nextId: string) {
    setTemplateId(nextId);
    const template = MISSION_TEMPLATES.find((item) => item.id === nextId);
    if (template && template.id !== "custom") setObjective(template.objective);
  }

  async function launch() {
    const cleaned = objective.trim();
    if (cleaned.length < 10 || cleaned.length > 2000 || disabled || running) return;
    setRunning(true);
    try {
      const response = await runQualityAgent(projectId, cleaned);
      showToast({
        title: "Mission terminée",
        description: "Le dossier de décision, les constats et les actions sont prêts.",
        variant: "success",
      });
      window.sessionStorage.removeItem(draftKey);
      router.push(`/projects/${projectId}/agents/runs/${response.data.run.id}`);
    } catch (error) {
      showToast({
        title: "Mission impossible",
        description: error instanceof ApiError ? error.message : "L’agent n’a pas pu terminer l’analyse.",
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
        description={
          compact
            ? "Modifiez l’objectif ou choisissez un autre angle d’analyse."
            : "Décrivez un problème métier précis. L’agent recherche les preuves, consolide les constats et propose des actions sans modifier automatiquement le projet."
        }
        action={<Badge tone="purple">Lecture seule · validation humaine</Badge>}
      />
      <div className="grid gap-4 p-5 lg:grid-cols-[18rem_1fr]">
        <Field label="Type de mission" htmlFor="agent-template" hint="Cadre d’analyse">
          <Select
            id="agent-template"
            value={templateId}
            onChange={(event) => changeTemplate(event.target.value)}
            disabled={disabled || running}
          >
            {MISSION_TEMPLATES.map((template) => (
              <option key={template.id} value={template.id}>
                {template.label}
              </option>
            ))}
          </Select>
          <p className="text-xs leading-5 text-muted-foreground">{selectedTemplate.description}</p>
        </Field>

        <Field
          label="Objectif métier"
          htmlFor="agent-objective"
          hint={`${objective.length}/2000`}
          error={objectiveError}
          required
        >
          <Textarea
            id="agent-objective"
            value={objective}
            onChange={(event) => {
              setObjective(event.target.value);
              if (templateId !== "custom") setTemplateId("custom");
            }}
            rows={compact ? 5 : 7}
            maxLength={2000}
            disabled={disabled || running}
            placeholder="Exemple : compare les engagements initiaux aux résultats actuels, identifie les écarts, leurs impacts et les décisions prioritaires…"
          />
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs leading-5 text-muted-foreground">
              {running
                ? "Recherche des preuves, comparaison des sources et préparation du dossier de décision…"
                : "Indique le périmètre, la période, les problèmes à vérifier et le livrable attendu. Le brouillon est conservé pendant la session."}
            </p>
            <Button
              onClick={() => void launch()}
              loading={running}
              disabled={disabled || objective.trim().length < 10 || objective.length > 2000}
            >
              <Icon name="sparkles" size={16} /> Lancer la mission
            </Button>
          </div>
        </Field>
      </div>
    </Card>
  );
}
