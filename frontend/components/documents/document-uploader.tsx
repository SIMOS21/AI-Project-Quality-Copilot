"use client";

import { FormEvent, useRef, useState, type DragEvent } from "react";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { uploadDocument } from "@/lib/api/documents";
import { documentTypeLabels, formatBytes } from "@/lib/formatters";
import { secureUploadError } from "@/lib/file-upload-errors";
import type { DocumentType, UploadResult } from "@/types/domain";

const MAX_BYTES = 25 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ["pdf", "docx", "xlsx", "txt"];

function validateFile(file: File): string | null {
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ALLOWED_EXTENSIONS.includes(extension)) {
    return "Format non pris en charge. Utilisez PDF, DOCX, XLSX ou TXT.";
  }
  if (file.size <= 0) return "Le fichier est vide.";
  if (file.size > MAX_BYTES) return "Le fichier dépasse la limite de 25 Mo.";
  return null;
}

export function DocumentUploader({
  projectId,
  disabled = false,
  onUploaded,
}: {
  projectId: string;
  disabled?: boolean;
  onUploaded: (result: UploadResult) => void | Promise<void>;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [documentType, setDocumentType] = useState<DocumentType>("other");
  const [dragActive, setDragActive] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function chooseFile(nextFile: File | null) {
    setError(null);
    if (!nextFile) {
      setFile(null);
      return;
    }
    const validationError = validateFile(nextFile);
    if (validationError) {
      setFile(null);
      setError(validationError);
      return;
    }
    setFile(nextFile);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setError("Sélectionnez un fichier avant de lancer l’import.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await uploadDocument({ projectId, file, documentType });
      await onUploaded(response.data);
      setFile(null);
      setDocumentType("other");
      if (inputRef.current) inputRef.current.value = "";
    } catch (unknownError) {
      setError(secureUploadError(unknownError, "L’import n’a pas pu être finalisé."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-2xl border border-border bg-surface p-4 shadow-card sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-foreground">Importer un document</h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">Le fichier est d’abord placé en quarantaine, puis sa signature, sa structure et son contenu actif sont contrôlés avant le stockage.</p>
        </div>
        <span className="hidden rounded-full border border-border bg-muted px-2.5 py-1 text-[10px] font-medium text-muted-foreground sm:inline-flex">Max. 25 Mo</span>
      </div>

      <div
        className={`relative flex min-h-44 flex-col items-center justify-center rounded-xl border-2 border-dashed px-5 py-7 text-center transition ${dragActive ? "border-primary bg-primary-subtle" : "border-border-strong bg-muted/[0.35] hover:border-primary/50 hover:bg-primary-subtle/40"} ${disabled ? "pointer-events-none opacity-60" : ""}`}
        onDragEnter={(event: DragEvent<HTMLDivElement>) => { event.preventDefault(); setDragActive(true); }}
        onDragOver={(event: DragEvent<HTMLDivElement>) => event.preventDefault()}
        onDragLeave={(event: DragEvent<HTMLDivElement>) => { event.preventDefault(); if (event.currentTarget === event.target) setDragActive(false); }}
        onDrop={(event: DragEvent<HTMLDivElement>) => {
          event.preventDefault();
          setDragActive(false);
          chooseFile(event.dataTransfer.files[0] ?? null);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.docx,.xlsx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/plain"
          className="sr-only"
          onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
          disabled={disabled || loading}
          id="document-upload-file"
        />
        <span className={`grid h-11 w-11 place-items-center rounded-xl ${file ? "bg-success-subtle text-success-strong" : "bg-surface text-primary shadow-sm"}`}>
          <Icon name={file ? "check-circle" : "upload"} size={20} />
        </span>
        {file ? (
          <div className="mt-3 max-w-full">
            <p className="max-w-md truncate text-sm font-semibold text-foreground">{file.name}</p>
            <p className="mt-1 text-xs text-muted-foreground">{formatBytes(file.size)} · prêt pour le contrôle de sécurité</p>
            <button type="button" onClick={() => chooseFile(null)} className="mt-2 text-xs font-semibold text-danger-strong hover:underline">Retirer</button>
          </div>
        ) : (
          <>
            <p className="mt-3 text-sm font-semibold text-foreground">Déposez votre fichier ici</p>
            <p className="mt-1 text-xs text-muted-foreground">PDF, DOCX, XLSX ou TXT · 25 Mo maximum</p>
            <button type="button" onClick={() => inputRef.current?.click()} className="mt-3 text-xs font-semibold text-primary hover:underline">Parcourir les fichiers</button>
          </>
        )}
      </div>

      <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
        <Field label="Classification documentaire" htmlFor="document-type" className="flex-1">
          <Select id="document-type" value={documentType} onChange={(event) => setDocumentType(event.target.value as DocumentType)} disabled={disabled || loading}>
            {Object.entries(documentTypeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </Select>
        </Field>
        <Button type="submit" loading={loading} disabled={disabled || !file} className="sm:min-w-40">
          <Icon name="upload" size={16} /> {loading ? "Import…" : "Importer"}
        </Button>
      </div>
      <div className="mt-4 flex items-start gap-2 rounded-xl border border-success/20 bg-success-subtle px-3.5 py-3 text-[11px] leading-5 text-success-strong">
        <Icon name="shield" size={16} className="mt-0.5 shrink-0" />
        <span>Les fichiers refusés ne sont jamais déplacés vers le stockage permanent. Les documents acceptés conservent le rapport de sécurité et le checksum SHA-256 pour l’audit.</span>
      </div>
      {error ? <div className="mt-4 flex gap-2 rounded-xl border border-danger/20 bg-danger-subtle px-3.5 py-3 text-xs leading-5 text-danger-strong" role="alert"><Icon name="alert" size={16} className="mt-0.5 shrink-0" />{error}</div> : null}
    </form>
  );
}
