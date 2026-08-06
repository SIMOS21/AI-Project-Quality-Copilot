"use client";

import { FormEvent, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Modal } from "@/components/ui/modal";
import type { Project, ProjectCreateInput, ProjectUpdateInput } from "@/types/domain";

export function ProjectFormModal({
  open,
  onClose,
  project,
  onSubmit,
  loading,
}: {
  open: boolean;
  onClose: () => void;
  project?: Project | null;
  onSubmit: (input: ProjectCreateInput | ProjectUpdateInput) => Promise<void>;
  loading: boolean;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<"draft" | "active">("draft");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setName(project?.name ?? "");
    setDescription(project?.description ?? "");
    setStatus(project?.status === "active" ? "active" : "draft");
    setError(null);
  }, [open, project]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setError("Le nom doit contenir au moins deux caractères.");
      return;
    }
    try {
      await onSubmit({
        name: trimmed,
        description: description.trim() || null,
        status,
      });
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible d’enregistrer le projet.");
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={project ? "Modifier le projet" : "Créer un projet"}
      description={project ? "Mettez à jour les informations visibles dans l’espace projet." : "Démarrez un nouvel espace de documents et de qualité."}
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={loading}>Annuler</Button>
          <Button type="submit" form="project-form" loading={loading}>{project ? "Enregistrer" : "Créer le projet"}</Button>
        </>
      }
    >
      <form id="project-form" className="space-y-5" onSubmit={handleSubmit}>
        {error ? <div className="rounded-xl border border-danger/20 bg-danger-subtle px-3.5 py-3 text-sm text-danger-strong" role="alert">{error}</div> : null}
        <Field label="Nom du projet" htmlFor="project-name" hint={`${name.trim().length}/255`} required>
          <Input id="project-name" maxLength={255} placeholder="Ex. Programme de transformation CRM" value={name} onChange={(event) => setName(event.target.value)} autoFocus />
        </Field>
        <Field label="Description" htmlFor="project-description" hint={`${description.length}/5000`}>
          <Textarea id="project-description" maxLength={5000} placeholder="Contexte, objectifs et périmètre du projet…" value={description} onChange={(event) => setDescription(event.target.value)} />
        </Field>
        <Field label="Statut initial" htmlFor="project-status">
          <Select id="project-status" value={status} onChange={(event) => setStatus(event.target.value as "draft" | "active")} disabled={project?.status === "archived"}>
            <option value="draft">Brouillon</option>
            <option value="active">Actif</option>
          </Select>
        </Field>
      </form>
    </Modal>
  );
}
