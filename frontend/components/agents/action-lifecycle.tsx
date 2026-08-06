import type { AgentActionProposal, AgentActionExecution } from "@/types/domain";

type StepState = "done" | "current" | "pending" | "failed";

type LifecycleStep = {
  label: string;
  description: string;
  state: StepState;
};

function dotClass(state: StepState): string {
  if (state === "done") return "border-success bg-success";
  if (state === "failed") return "border-danger bg-danger";
  if (state === "current") return "border-primary bg-primary";
  return "border-border-strong bg-surface";
}

function textClass(state: StepState): string {
  return state === "pending" ? "text-muted-foreground" : "text-foreground";
}

function lifecycle(action: AgentActionProposal, execution?: AgentActionExecution): LifecycleStep[] {
  const steps: LifecycleStep[] = [
    {
      label: "Proposée",
      description: "L’agent a formulé l’action, sans l’exécuter.",
      state: "done",
    },
  ];

  if (action.status === "rejected") {
    steps.push({
      label: "Rejetée",
      description: "Une décision humaine a arrêté le workflow.",
      state: "failed",
    });
    return steps;
  }

  steps.push({
    label: action.status === "approved" ? "Approuvée" : "Approbation",
    description: action.status === "approved"
      ? "Une personne autorisée a validé l’action."
      : "Une décision humaine est requise.",
    state: action.status === "approved" ? "done" : "current",
  });

  if (action.status !== "approved") return steps;

  if (!execution) {
    steps.push({
      label: "Exécution",
      description: "Une seconde confirmation sera nécessaire.",
      state: "current",
    });
    return steps;
  }

  if (execution.status === "prepared") {
    steps.push({
      label: "Préparée",
      description: "La confirmation finale n’a pas encore été donnée.",
      state: "current",
    });
    return steps;
  }

  if (execution.status === "failed") {
    steps.push({
      label: "Échec d’exécution",
      description: "L’effet contrôlé n’a pas pu être appliqué.",
      state: "failed",
    });
    return steps;
  }

  steps.push({
    label: "Exécutée",
    description: "L’effet autorisé a été appliqué et audité.",
    state: "done",
  });

  steps.push({
    label: execution.status === "rolled_back" ? "Restaurée" : "Retour arrière",
    description: execution.status === "rolled_back"
      ? "L’effet a été annulé sans supprimer l’historique."
      : "L’effet reste réversible par une personne autorisée.",
    state: execution.status === "rolled_back" ? "done" : "pending",
  });

  return steps;
}

export function ActionLifecycle({
  action,
  execution,
}: {
  action: AgentActionProposal;
  execution?: AgentActionExecution;
}) {
  const steps = lifecycle(action, execution);

  return (
    <div className="mt-4 rounded-xl border border-border bg-muted/30 p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Cycle de contrôle</p>
      <ol className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map((step, index) => (
          <li key={`${step.label}-${index}`} className="relative flex gap-2.5">
            <span className={`mt-1 h-3 w-3 shrink-0 rounded-full border-2 ${dotClass(step.state)}`} aria-hidden="true" />
            <div>
              <p className={`text-xs font-semibold ${textClass(step.state)}`}>{step.label}</p>
              <p className="mt-0.5 text-[11px] leading-4 text-muted-foreground">{step.description}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
