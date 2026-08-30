"use client";

import {
  useParams } from "next/navigation";
import { useCallback,
  useEffect,
  useMemo,
  useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge,
  type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card,
  CardHeader } from "@/components/ui/card";
import { EmptyState,
  ErrorState } from "@/components/ui/empty-state";
import { Field,
  Input,
  Select,
  Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Modal,
  Sheet } from "@/components/ui/modal";
import { PageSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import {
  addCorrectiveActionEvidence,
  createCorrectiveAction,
  getCorrectiveActionDashboard,
  importAgentCorrectiveActions,
  listCorrectiveActionEvents,
  listCorrectiveActions,
  transitionCorrectiveAction,
  deleteCorrectiveAction,
} from "@/lib/api/actions";
import { getProject } from "@/lib/api/projects";
import { formatDate } from "@/lib/formatters";
import type {
  CorrectiveAction,
  CorrectiveActionDashboard,
  CorrectiveActionEvent,
  CorrectiveActionPriority,
  CorrectiveActionStatus,
  Project,
} from "@/types/domain";

type ViewMode = "table" | "kanban" | "timeline";

const statusLabels: Record<CorrectiveActionStatus, string> = {
  to_validate: "À valider",
  open: "Ouverte",
  in_progress: "En cours",
  blocked: "Bloquée",
  completed: "Terminée",
  verified: "Vérifiée",
  cancelled: "Annulée",
  deleted: "Annulée",
};

const statusTones: Record<CorrectiveActionStatus, BadgeTone> = {
  to_validate: "amber",
  open: "blue",
  in_progress: "purple",
  blocked: "red",
  completed: "green",
  verified: "green",
  cancelled: "neutral",
  deleted: "neutral",
};

const priorityLabels: Record<CorrectiveActionPriority, string> = {
  p1: "P1 · Critique",
  p2: "P2 · Importante",
  p3: "P3 · Standard",
};

const priorityTones: Record<CorrectiveActionPriority, BadgeTone> = {
  p1: "red",
  p2: "amber",
  p3: "neutral",
};

const nextTransitions: Record<CorrectiveActionStatus, CorrectiveActionStatus[]> = {
  to_validate: ["open", "cancelled"],
  open: ["in_progress", "blocked", "cancelled"],
  in_progress: ["blocked", "completed", "cancelled"],
  blocked: ["in_progress", "cancelled"],
  completed: ["verified", "in_progress"],
  verified: [],
  cancelled: [],
  deleted: [],
};

const transitionLabels: Partial<Record<CorrectiveActionStatus, string>> = {
  open: "Valider",
  in_progress: "Démarrer / reprendre",
  blocked: "Bloquer",
  completed: "Marquer terminée",
  verified: "Vérifier la clôture",
  cancelled: "Annuler",
  deleted: "Annuler",
};

interface PageData {
  project: Project;
  dashboard: CorrectiveActionDashboard;
  actions: CorrectiveAction[];
}

interface CreateFormState {
  title: string;
  description: string;
  priority: CorrectiveActionPriority;
  ownerLabel: string;
  dueDate: string;
  expectedResult: string;
  closureRequirements: string;
  dependencies: string;
  riskIfNotDone: string;
}

const emptyForm: CreateFormState = {
  title: "",
  description: "",
  priority: "p2",
  ownerLabel: "",
  dueDate: "",
  expectedResult: "",
  closureRequirements: "",
  dependencies: "",
  riskIfNotDone: "",
};

function sourceLabel(action: CorrectiveAction): string {
  if (action.source_type === "agent_proposal") return "Agent · proposition";
  if (action.source_type === "agent_finding") return "Agent · constat";
  return "Manuelle";
}

function dueLabel(action: CorrectiveAction): string {
  if (!action.due_date) return "Sans échéance";
  return `${formatDate(action.due_date)}${action.is_overdue ? " · en retard" : ""}`;
}

function ActionSummary({ action, onOpen }: { action: CorrectiveAction; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="w-full rounded-xl border border-border bg-surface p-4 text-left transition hover:border-primary/30 hover:shadow-sm"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={priorityTones[action.priority]}>{priorityLabels[action.priority]}</Badge>
        <Badge tone={statusTones[action.status]} dot>{statusLabels[action.status]}</Badge>
        {action.is_overdue ? <Badge tone="red">En retard</Badge> : null}
      </div>
      <p className="mt-3 text-sm font-semibold leading-5 text-foreground">{action.title}</p>
      <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{action.description}</p>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        <span>{action.owner_label || "Responsable à assigner"}</span>
        <span>{dueLabel(action)}</span>
        <span>{action.closure_evidence.length} preuve(s)</span>
      </div>
    </button>
  );
}

export default function CorrectiveActionsPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [data, setData] = useState<PageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [view, setView] = useState<ViewMode>("table");
  const [statusFilter, setStatusFilter] = useState<CorrectiveActionStatus | "">("");
  const [priorityFilter, setPriorityFilter] = useState<CorrectiveActionPriority | "">("");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState<CreateFormState>(emptyForm);
  const [selected, setSelected] = useState<CorrectiveAction | null>(null);
  const [events, setEvents] = useState<CorrectiveActionEvent[]>([]);
  const [evidenceLabel, setEvidenceLabel] = useState("");
  const [evidenceReference, setEvidenceReference] = useState("");
  const [evidenceNote, setEvidenceNote] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, dashboardResponse, actionsResponse] = await Promise.all([
        getProject(projectId),
        getCorrectiveActionDashboard(projectId),
        listCorrectiveActions(projectId, { pageSize: 200 }),
      ]);
      setData({
        project: projectResponse.data,
        dashboard: dashboardResponse.data,
        actions: actionsResponse.data,
      });
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Impossible de charger le plan d’actions.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const filtered = useMemo(() => {
    if (!data) return [];
    const term = search.trim().toLocaleLowerCase("fr");
    return data.actions.filter((action) => {
      if (statusFilter && action.status !== statusFilter) return false;
      if (priorityFilter && action.priority !== priorityFilter) return false;
      if (!term) return true;
      return [action.title, action.description, action.owner_label ?? ""]
        .join(" ")
        .toLocaleLowerCase("fr")
        .includes(term);
    });
  }, [data, priorityFilter, search, statusFilter]);

  const openAction = useCallback(async (action: CorrectiveAction) => {
    setSelected(action);
    setEvents([]);
    try {
      const response = await listCorrectiveActionEvents(projectId, action.id);
      setEvents(response.data);
    } catch {
      setEvents([]);
    }
  }, [projectId]);

  const refreshSelected = useCallback((action: CorrectiveAction) => {
    setSelected(action);
    setData((current) => current ? {
      ...current,
      actions: current.actions.map((item) => item.id === action.id ? action : item),
    } : current);
  }, []);

  async function importAgentActions() {
    setBusy(true);
    try {
      const response = await importAgentCorrectiveActions(projectId);
      showToast({
        title: response.data.created > 0 ? "Actions Agent importées" : "Aucune nouvelle action",
        description: `${response.data.created} créée(s), ${response.data.skipped_existing} déjà présente(s), ${response.data.skipped_rejected} rejetée(s).`,
        variant: "success",
      });
      await load();
    } catch (importError) {
      showToast({
        title: "Import impossible",
        description: importError instanceof Error ? importError.message : "Aucune mission Agent terminée disponible.",
        variant: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  async function submitCreate() {
    if (!createForm.title.trim() || !createForm.description.trim()) {
      showToast({ title: "Informations manquantes", description: "Renseignez le titre et la description.", variant: "error" });
      return;
    }
    setBusy(true);
    try {
      await createCorrectiveAction(projectId, {
        title: createForm.title.trim(),
        description: createForm.description.trim(),
        priority: createForm.priority,
        owner_label: createForm.ownerLabel.trim() || null,
        due_date: createForm.dueDate || null,
        expected_result: createForm.expectedResult.trim() || null,
        closure_requirements: createForm.closureRequirements.trim() || null,
        dependencies: createForm.dependencies.split("\n").map((value) => value.trim()).filter(Boolean),
        risk_if_not_done: createForm.riskIfNotDone.trim() || null,
      });
      setCreateOpen(false);
      setCreateForm(emptyForm);
      showToast({ title: "Action créée", description: "Elle est en attente de validation humaine.", variant: "success" });
      await load();
    } catch (createError) {
      showToast({ title: "Création impossible", description: createError instanceof Error ? createError.message : undefined, variant: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function applyTransition(status: CorrectiveActionStatus) {
    if (!selected) return;
    setBusy(true);
    try {
      const response = await transitionCorrectiveAction(projectId, selected.id, status);
      refreshSelected(response.data);
      const eventResponse = await listCorrectiveActionEvents(projectId, selected.id);
      setEvents(eventResponse.data);
      await load();
      showToast({ title: "Statut mis à jour", description: statusLabels[status], variant: "success" });
    } catch (transitionError) {
      showToast({ title: "Transition refusée", description: transitionError instanceof Error ? transitionError.message : undefined, variant: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function deleteSelectedAction() {
    if (!selected || busy) return;

    setBusy(true);

    try {
      await deleteCorrectiveAction(
        projectId,
        selected.id,
      );

      setDeleteOpen(false);
      setSelected(null);
      setEvents([]);

      await load();

      showToast({
        title: "Action supprimée",
        description:
          "Elle a été retir?e du plan opérationnel. Sa traçabilité reste conservée.",
        variant: "success",
      });

    } catch (error) {
      showToast({
        title: "Suppression impossible",
        description:
          error instanceof Error
            ? error.message
            : "Une erreur est survenue.",
        variant: "error",
      });

    } finally {
      setBusy(false);
    }
  }

  async function addEvidence() {
    if (!selected || !evidenceLabel.trim()) return;
    setBusy(true);
    try {
      const response = await addCorrectiveActionEvidence(projectId, selected.id, {
        kind: evidenceReference.trim().startsWith("http") ? "url" : "note",
        label: evidenceLabel.trim(),
        reference: evidenceReference.trim() || undefined,
        note: evidenceNote.trim() || undefined,
      });
      refreshSelected(response.data);
      setEvidenceLabel("");
      setEvidenceReference("");
      setEvidenceNote("");
      const eventResponse = await listCorrectiveActionEvents(projectId, selected.id);
      setEvents(eventResponse.data);
      showToast({ title: "Preuve ajoutée", description: "La preuve de clôture est maintenant auditée.", variant: "success" });
    } catch (evidenceError) {
      showToast({ title: "Preuve non ajoutée", description: evidenceError instanceof Error ? evidenceError.message : undefined, variant: "error" });
    } finally {
      setBusy(false);
    }
  }

  if (loading && !data) return <PageSkeleton />;
  if (error || !data) return <ErrorState title="Plan d’actions inaccessible" description={error ?? "La ressource demandée est introuvable."} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} /> Réessayer</Button>} />;

  const { project, dashboard } = data;
  const activeActions = data.actions.filter((action) => !["verified", "cancelled"].includes(action.status)).length;
  const kpis: Array<{ label: string; value: number; tone: "red" | "green" | "amber" | "blue"; icon: "check-circle" | "alert" | "clock" | "activity" }> = [
    { label: "À valider", value: dashboard.to_validate, tone: "amber", icon: "check-circle" },
    { label: "P1 actives", value: dashboard.p1_active, tone: "red", icon: "alert" },
    { label: "En retard", value: dashboard.overdue, tone: "red", icon: "clock" },
    { label: "En cours", value: dashboard.in_progress, tone: "blue", icon: "activity" },
    { label: "Vérifiées", value: dashboard.verified, tone: "green", icon: "check-circle" },
  ];

  return (
    <div className="space-y-5">
      <ProjectHeader
        project={project}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => void importAgentActions()} loading={busy}>
              <Icon name="sparkles" size={14} /> Importer depuis Agent
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Icon name="plus" size={14} /> Nouvelle action
            </Button>
          </div>
        }
      />

      <Card className="overflow-hidden border-primary/15 bg-gradient-to-r from-primary-subtle/60 via-surface to-surface">
        <div className="flex flex-col gap-4 px-5 py-5 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-primary">
              <Icon name="check-circle" size={15} /> Plan d’actions correctives
            </div>
            <h2 className="mt-2 text-lg font-semibold tracking-tight text-foreground">Plan d&apos;actions correctives</h2>
            <p className="mt-1 max-w-3xl text-xs leading-5 text-muted-foreground">
              Transformez les constats Agent en actions assignées, datées, validées et clôturées avec des preuves auditables.
            </p>
          </div>
          <div className="rounded-xl border border-border bg-surface px-4 py-3 text-xs shadow-sm">
            <p className="font-semibold text-foreground">{activeActions} action(s) active(s)</p>
            <p className="mt-1 text-muted-foreground">Taux de clôture {dashboard.completion_rate_pct.toFixed(1)}%</p>
          </div>
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {kpis.map(({ label, value, tone, icon }) => (
          <Card key={label} className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{label}</p>
                <p className="mt-2 text-2xl font-semibold tracking-tight text-foreground">{value}</p>
              </div>
              <span className={`rounded-xl p-2 ${tone === "red" ? "bg-danger-subtle text-danger" : tone === "green" ? "bg-success-subtle text-success" : tone === "amber" ? "bg-warning-subtle text-warning" : "bg-primary-subtle text-primary"}`}>
                <Icon name={icon} size={17} />
              </span>
            </div>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader
          title="Pilotage opérationnel"
          description="Table, Kanban et timeline utilisent le même workflow de validation et la même piste d&apos;audit."
          action={
            <div className="flex rounded-xl border border-border bg-muted/50 p-1">
              {(["table", "kanban", "timeline"] as ViewMode[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setView(mode)}
                  className={`rounded-lg px-3 py-1.5 text-[11px] font-semibold transition ${view === mode ? "bg-surface text-primary shadow-sm" : "text-muted-foreground hover:text-foreground"}`}
                >
                  {mode === "table" ? "Table" : mode === "kanban" ? "Kanban" : "Timeline"}
                </button>
              ))}
            </div>
          }
        />
        <div className="grid gap-3 border-b border-border px-5 py-4 md:grid-cols-[minmax(0,1fr)_180px_180px]">
          <div className="relative">
            <Icon name="search" size={15} className="pointer-events-none absolute left-3 top-3 text-muted-foreground" />
            <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Rechercher une action, un responsable..." className="pl-9" />
          </div>
          <Select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as CorrectiveActionStatus | "")} aria-label="Filtrer par statut">
            <option value="">Tous les statuts</option>
            {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </Select>
          <Select value={priorityFilter} onChange={(event) => setPriorityFilter(event.target.value as CorrectiveActionPriority | "")} aria-label="Filtrer par priorité">
            <option value="">Toutes les priorités</option>
            {Object.entries(priorityLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </Select>
        </div>

        {filtered.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon="check-circle"
              title="Aucune action à afficher"
              description="Importez les recommandations de la dernière mission Agent ou créez une action manuelle."
            />
          </div>
        ) : view === "table" ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] border-collapse">
              <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                <tr>
                  <th className="px-5 py-3">Action</th>
                  <th className="px-4 py-3">Priorité</th>
                  <th className="px-4 py-3">Statut</th>
                  <th className="px-4 py-3">Responsable</th>
                  <th className="px-4 py-3">Échéance</th>
                  <th className="px-4 py-3">Source</th>
                  <th className="px-4 py-3 text-right">Détail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((action) => (
                  <tr key={action.id} className="hover:bg-muted/[0.3]">
                    <td className="max-w-md px-5 py-4">
                      <p className="text-sm font-semibold text-foreground">{action.title}</p>
                      <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">{action.description}</p>
                    </td>
                    <td className="px-4 py-4"><Badge tone={priorityTones[action.priority]}>{priorityLabels[action.priority]}</Badge></td>
                    <td className="px-4 py-4"><Badge tone={statusTones[action.status]} dot>{statusLabels[action.status]}</Badge></td>
                    <td className="px-4 py-4 text-xs text-muted-foreground">{action.owner_label || "À assigner"}</td>
                    <td className={`px-4 py-4 text-xs ${action.is_overdue ? "font-semibold text-danger" : "text-muted-foreground"}`}>{dueLabel(action)}</td>
                    <td className="px-4 py-4 text-xs text-muted-foreground">{sourceLabel(action)}</td>
                    <td className="px-4 py-4 text-right"><Button variant="ghost" size="sm" onClick={() => void openAction(action)}><Icon name="eye" size={14} /> Ouvrir</Button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : view === "kanban" ? (
          <div className="overflow-x-auto p-5">
            <div className="grid min-w-[1320px] grid-cols-6 gap-3">
              {(["to_validate", "open", "in_progress", "blocked", "completed", "verified"] as CorrectiveActionStatus[]).map((column) => {
                const items = filtered.filter((action) => action.status === column);
                return (
                  <section key={column} className="rounded-2xl border border-border bg-muted/25 p-3">
                    <div className="mb-3 flex items-center justify-between gap-2">
                      <Badge tone={statusTones[column]} dot>{statusLabels[column]}</Badge>
                      <span className="text-xs font-semibold text-muted-foreground">{items.length}</span>
                    </div>
                    <div className="space-y-2">
                      {items.length ? items.map((action) => <ActionSummary key={action.id} action={action} onOpen={() => void openAction(action)} />) : <p className="rounded-xl border border-dashed border-border p-4 text-center text-[11px] text-muted-foreground">Aucune action</p>}
                    </div>
                  </section>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="space-y-3 p-5">
            {[...filtered].sort((a, b) => (a.due_date ?? "9999").localeCompare(b.due_date ?? "9999")).map((action) => (
              <div key={action.id} className="grid gap-3 rounded-xl border border-border p-4 md:grid-cols-[150px_1fr_auto] md:items-center">
                <div>
                  <p className={`text-xs font-semibold ${action.is_overdue ? "text-danger" : "text-foreground"}`}>{dueLabel(action)}</p>
                  <p className="mt-1 text-[10px] text-muted-foreground">{sourceLabel(action)}</p>
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2"><Badge tone={priorityTones[action.priority]}>{action.priority.toUpperCase()}</Badge><Badge tone={statusTones[action.status]}>{statusLabels[action.status]}</Badge></div>
                  <p className="mt-2 text-sm font-semibold text-foreground">{action.title}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{action.owner_label || "Responsable à assigner"}</p>
                </div>
                <Button variant="secondary" size="sm" onClick={() => void openAction(action)}>Voir le détail <Icon name="chevron-right" size={14} /></Button>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Nouvelle action corrective"
        description="Toute action manuelle démarre en statut À valider pour conserver le contrôle humain."
        size="lg"
        footer={<><Button variant="secondary" onClick={() => setCreateOpen(false)}>Annuler</Button><Button onClick={() => void submitCreate()} loading={busy}>Créer l&apos;action</Button></>}
      >
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Titre" htmlFor="action-title" required className="md:col-span-2">
            <Input id="action-title" value={createForm.title} onChange={(event) => setCreateForm((current) => ({ ...current, title: event.target.value }))} placeholder="Ex. Mettre à jour le registre des risques" />
          </Field>
          <Field label="Description" htmlFor="action-description" required className="md:col-span-2">
            <Textarea id="action-description" value={createForm.description} onChange={(event) => setCreateForm((current) => ({ ...current, description: event.target.value }))} />
          </Field>
          <Field label="Priorité" htmlFor="action-priority">
            <Select id="action-priority" value={createForm.priority} onChange={(event) => setCreateForm((current) => ({ ...current, priority: event.target.value as CorrectiveActionPriority }))}>
              {Object.entries(priorityLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
          </Field>
          <Field label="Échéance" htmlFor="action-due-date"><Input id="action-due-date" type="date" value={createForm.dueDate} onChange={(event) => setCreateForm((current) => ({ ...current, dueDate: event.target.value }))} /></Field>
          <Field label="Responsable" htmlFor="action-owner" className="md:col-span-2"><Input id="action-owner" value={createForm.ownerLabel} onChange={(event) => setCreateForm((current) => ({ ...current, ownerLabel: event.target.value }))} placeholder="Chef de projet / PMO" /></Field>
          <Field label="Résultat attendu" htmlFor="action-expected" className="md:col-span-2"><Textarea id="action-expected" value={createForm.expectedResult} onChange={(event) => setCreateForm((current) => ({ ...current, expectedResult: event.target.value }))} /></Field>
          <Field label="Preuve de clôture attendue" htmlFor="action-closure" className="md:col-span-2"><Textarea id="action-closure" value={createForm.closureRequirements} onChange={(event) => setCreateForm((current) => ({ ...current, closureRequirements: event.target.value }))} /></Field>
          <Field label="Dépendances" htmlFor="action-dependencies" hint="Une par ligne"><Textarea id="action-dependencies" value={createForm.dependencies} onChange={(event) => setCreateForm((current) => ({ ...current, dependencies: event.target.value }))} /></Field>
          <Field label="Risque si non réalisée" htmlFor="action-risk"><Textarea id="action-risk" value={createForm.riskIfNotDone} onChange={(event) => setCreateForm((current) => ({ ...current, riskIfNotDone: event.target.value }))} /></Field>
        </div>
      </Modal>

      <Sheet
        open={selected !== null}
        onClose={() => setSelected(null)}
        title={selected?.title ?? "Action corrective"}
        description={selected ? `${priorityLabels[selected.priority]} · ${statusLabels[selected.status]}` : undefined}
      >
        {selected ? (
          <div className="space-y-5">
            <div className="flex flex-wrap gap-2">
              <Badge tone={priorityTones[selected.priority]}>{priorityLabels[selected.priority]}</Badge>
              <Badge tone={statusTones[selected.status]} dot>{statusLabels[selected.status]}</Badge>
              {selected.is_overdue ? <Badge tone="red">En retard</Badge> : null}
              <Badge tone="neutral">{sourceLabel(selected)}</Badge>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-border p-3"><p className="text-[10px] font-semibold uppercase tracking-[0.1em] text-muted-foreground">Responsable</p><p className="mt-1 text-xs font-semibold text-foreground">{selected.owner_label || "À assigner"}</p></div>
              <div className="rounded-xl border border-border p-3"><p className="text-[10px] font-semibold uppercase tracking-[0.1em] text-muted-foreground">Échéance</p><p className={`mt-1 text-xs font-semibold ${selected.is_overdue ? "text-danger" : "text-foreground"}`}>{dueLabel(selected)}</p></div>
            </div>

            <section><p className="text-xs font-semibold text-foreground">Description</p><p className="mt-2 whitespace-pre-wrap text-xs leading-6 text-muted-foreground">{selected.description}</p></section>
            {selected.expected_result ? <section><p className="text-xs font-semibold text-foreground">Résultat attendu</p><p className="mt-2 text-xs leading-6 text-muted-foreground">{selected.expected_result}</p></section> : null}
            {selected.risk_if_not_done ? <section className="rounded-xl border border-danger/15 bg-danger-subtle/40 p-4"><p className="text-xs font-semibold text-danger-strong">Risque si non réalisée</p><p className="mt-2 text-xs leading-5 text-muted-foreground">{selected.risk_if_not_done}</p></section> : null}
            {selected.dependencies.length ? <section><p className="text-xs font-semibold text-foreground">Dépendances</p><ul className="mt-2 space-y-1 text-xs text-muted-foreground">{selected.dependencies.map((dependency, index) => <li key={`${dependency}-${index}`}>• {dependency}</li>)}</ul></section> : null}

            <section className="rounded-xl border border-border p-4">
              <div className="flex items-start justify-between gap-3">
                <div><p className="text-xs font-semibold text-foreground">Preuves de clôture</p><p className="mt-1 text-[11px] text-muted-foreground">Une preuve est obligatoire avant le passage à Terminée.</p></div>
                <Badge tone={selected.closure_evidence.length ? "green" : "amber"}>{selected.closure_evidence.length}</Badge>
              </div>
              {selected.closure_requirements ? <p className="mt-3 rounded-lg bg-muted/50 p-3 text-xs leading-5 text-muted-foreground"><strong className="text-foreground">Attendu :</strong> {selected.closure_requirements}</p> : null}
              <div className="mt-3 space-y-2">
                {selected.closure_evidence.map((evidence, index) => (
                  <div key={String(evidence.id ?? index)} className="rounded-lg border border-border p-3">
                    <p className="text-xs font-semibold text-foreground">{String(evidence.label ?? `Preuve ${index + 1}`)}</p>
                    {evidence.reference ? <p className="mt-1 break-all text-[11px] text-primary">{String(evidence.reference)}</p> : null}
                    {evidence.note ? <p className="mt-1 text-[11px] leading-5 text-muted-foreground">{String(evidence.note)}</p> : null}
                  </div>
                ))}
              </div>
              <div className="mt-4 space-y-2 border-t border-border pt-4">
                <Input value={evidenceLabel} onChange={(event) => setEvidenceLabel(event.target.value)} placeholder="Libellé de la preuve" />
                <Input value={evidenceReference} onChange={(event) => setEvidenceReference(event.target.value)} placeholder="URL ou référence (optionnel)" />
                <Textarea value={evidenceNote} onChange={(event) => setEvidenceNote(event.target.value)} placeholder="Note de validation (optionnel)" className="min-h-20" />
                <Button variant="secondary" size="sm" onClick={() => void addEvidence()} loading={busy} disabled={!evidenceLabel.trim()}><Icon name="plus" size={14} /> Ajouter la preuve</Button>
              </div>
            </section>

            {nextTransitions[selected.status].length ? (
              <section className="rounded-xl border border-border p-4">
                <p className="text-xs font-semibold text-foreground">Workflow</p>
                <p className="mt-1 text-[11px] leading-5 text-muted-foreground">Chaque transition est enregistrée dans la piste d&apos;audit.</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {nextTransitions[selected.status].map((target) => (
                    <Button
                      key={target}
                      size="sm"
                      variant={target === "cancelled" ? "danger" : target === "verified" ? "primary" : "secondary"}
                      disabled={busy || (target === "completed" && selected.closure_evidence.length === 0)}
                      onClick={() => void applyTransition(target)}
                    >
                      {transitionLabels[target] ?? statusLabels[target]}
                    </Button>
                  ))}
                </div>
                {selected.status === "in_progress" && selected.closure_evidence.length === 0 ? <p className="mt-2 text-[11px] font-medium text-warning-strong">Ajoutez une preuve de clôture avant de terminer cette action.</p> : null}
              </section>
            ) : null}

            <section className="rounded-xl border border-danger/20 bg-danger-subtle/20 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold text-danger-strong">
                    Suppression
                  </p>

                  <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                    Retire cette action du plan opérationnel tout en conservant sa trace d?audit.
                  </p>
                </div>

                <Button
                  variant="outline"
                  size="sm"
                  className="text-danger-strong"
                  onClick={() => setDeleteOpen(true)}
                  disabled={busy}
                >
                  <Icon name="trash" size={14} />
                  Supprimer l&apos;action
                </Button>
              </div>
            </section>

            <section>
              <p className="text-xs font-semibold text-foreground">Historique auditable</p>
              <div className="mt-3 space-y-2">
                {events.length ? events.map((event) => (
                  <div key={event.id} className="rounded-xl border border-border p-3">
                    <div className="flex items-center justify-between gap-3"><p className="text-xs font-semibold text-foreground">{event.event_type.replaceAll("_", " ")}</p><span className="text-[10px] text-muted-foreground">{formatDate(event.created_at)}</span></div>
                    {Object.keys(event.event_data).length ? <pre className="mt-2 overflow-x-auto whitespace-pre-wrap text-[10px] leading-4 text-muted-foreground">{JSON.stringify(event.event_data, null, 2)}</pre> : null}
                  </div>
                )) : <p className="text-xs text-muted-foreground">Aucun événement chargé.</p>}
              </div>
            </section>
          </div>
        ) : null}
      </Sheet>

      <ConfirmDialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        onConfirm={deleteSelectedAction}
        title="Supprimer cette action ?"
        description="L?action sera retirée des vues opérationnelles. Son historique restera conservé pour l?audit."
        confirmLabel="Supprimer l?action"
        loading={busy}
      />

    </div>
  );
}
