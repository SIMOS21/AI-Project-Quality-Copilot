"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { DocumentOriginBadge, DocumentSecurityBadge, fileSecurityChecks, fileSecurityDescription } from "@/components/documents/document-security";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Icon } from "@/components/ui/icon";
import { Sheet } from "@/components/ui/modal";
import { Skeleton } from "@/components/ui/skeleton";
import { Select } from "@/components/ui/form";
import { ProcessingStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import {
  archiveDocument,
  downloadDocumentVersion,
  getDocument,
  getDocumentVersions,
  processDocumentVersion,
  reprocessDocument,
  updateDocument,
  uploadDocument,
} from "@/lib/api/documents";
import { triggerBrowserDownload } from "@/lib/api/client";
import { secureUploadError } from "@/lib/file-upload-errors";
import {
  documentTypeLabels,
  formatBytes,
  formatDate,
  shortId,
} from "@/lib/formatters";
import type { DocumentType, DocumentVersion, ProjectDocument } from "@/types/domain";

export function DocumentDetailSheet({
  projectId,
  documentId,
  open,
  projectArchived,
  onClose,
  onChanged,
}: {
  projectId: string;
  documentId: string | null;
  open: boolean;
  projectArchived: boolean;
  onClose: () => void;
  onChanged: () => void | Promise<void>;
}) {
  const { showToast } = useToast();
  const replacementInput = useRef<HTMLInputElement | null>(null);
  const [document, setDocument] = useState<ProjectDocument | null>(null);
  const [versions, setVersions] = useState<DocumentVersion[]>([]);
  const [loading, setLoading] = useState(false);
  const [action, setAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [documentType, setDocumentType] = useState<DocumentType>("other");

  const load = useCallback(async () => {
    if (!documentId) return;
    setLoading(true);
    setError(null);
    try {
      const [documentResponse, versionResponse] = await Promise.all([
        getDocument(projectId, documentId),
        getDocumentVersions(projectId, documentId),
      ]);
      setDocument(documentResponse.data);
      setDocumentType(documentResponse.data.document_type);
      setVersions(versionResponse.data);
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible de charger le document.");
    } finally {
      setLoading(false);
    }
  }, [documentId, projectId]);

  useEffect(() => {
    if (open && documentId) void load();
    if (!open) {
      setDocument(null);
      setVersions([]);
      setError(null);
      setDocumentType("other");
    }
  }, [documentId, load, open]);

  async function runAction(name: string, operation: () => Promise<unknown>, success: string) {
    setAction(name);
    try {
      await operation();
      showToast({ title: success, variant: "success" });
      await load();
      await onChanged();
    } catch (unknownError) {
      showToast({
        title: "Action impossible",
        description: name === "replace"
          ? secureUploadError(unknownError, "La nouvelle version n’a pas pu être importée.")
          : unknownError instanceof Error
            ? unknownError.message
            : "Une erreur est survenue.",
        variant: "error",
      });
    } finally {
      setAction(null);
    }
  }

  async function handleDownload(version: DocumentVersion) {
    if (!document) return;
    await runAction(`download-${version.version_number}`, async () => {
      const result = await downloadDocumentVersion(projectId, document.id, version.version_number, document.original_filename);
      triggerBrowserDownload(result.blob, result.filename);
    }, "Téléchargement préparé");
  }

  async function handleReplacement(file: File | null) {
    if (!file || !document) return;
    await runAction("replace", () => uploadDocument({
      projectId,
      file,
      documentType: document.document_type,
      replaceDocumentId: document.id,
    }), "Nouvelle version importée");
    if (replacementInput.current) replacementInput.current.value = "";
  }

  async function handleDocumentTypeUpdate() {
    if (!document || documentType === document.document_type) return;
    await runAction(
      "metadata",
      () => updateDocument(projectId, document.id, { documentType }),
      "Classification mise à jour",
    );
  }

  async function handleDelete() {
    if (!document) return;
    setAction("delete");
    try {
      await archiveDocument(projectId, document.id);
      showToast({ title: "Document archivé", description: "Le document n’apparaît plus dans la liste active.", variant: "success" });
      setDeleteOpen(false);
      onClose();
      await onChanged();
    } catch (unknownError) {
      showToast({ title: "Suppression impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setAction(null);
    }
  }

  return (
    <>
      <Sheet open={open} onClose={onClose} title={document?.original_filename ?? "Détail du document"} description={document ? `${documentTypeLabels[document.document_type]} · version ${document.current_version}` : "Métadonnées et historique des versions"}>
        {loading ? (
          <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-44" /><Skeleton className="h-56" /></div>
        ) : error ? (
          <ErrorState compact description={error} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />
        ) : document ? (
          <div className="space-y-6">
            <section className="rounded-2xl border border-border bg-muted/[0.35] p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-surface text-primary shadow-sm"><Icon name="file" size={18} /></span>
                  <div className="min-w-0">
                    <p className="break-all text-sm font-semibold text-foreground">{document.original_filename}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{documentTypeLabels[document.document_type]}</p>
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1.5">
                  <ProcessingStatusBadge status={document.version.processing_status} />
                  <DocumentSecurityBadge status={document.version.security_status} report={document.version.security_report} />
                </div>
              </div>
              <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-4 text-xs">
                <div><dt className="text-muted-foreground">Taille</dt><dd className="mt-1 font-semibold text-foreground">{formatBytes(document.version.file_size_bytes)}</dd></div>
                <div><dt className="text-muted-foreground">Type MIME</dt><dd className="mt-1 truncate font-mono text-[10px] text-foreground" title={document.version.mime_type}>{document.version.mime_type}</dd></div>
                <div><dt className="text-muted-foreground">Créé le</dt><dd className="mt-1 font-semibold text-foreground">{formatDate(document.created_at, true)}</dd></div>
                <div><dt className="text-muted-foreground">Chunks</dt><dd className="mt-1 font-semibold tabular-nums text-foreground">{document.version.chunk_count}</dd></div>
                <div className="col-span-2"><dt className="text-muted-foreground">Checksum SHA-256</dt><dd className="mt-1 flex items-center gap-2"><code className="min-w-0 flex-1 truncate rounded-lg border border-border bg-surface px-2.5 py-2 text-[10px] text-foreground" title={document.version.checksum_sha256}>{document.version.checksum_sha256}</code><Button variant="secondary" size="icon" onClick={() => { void navigator.clipboard.writeText(document.version.checksum_sha256); showToast({ title: "Checksum copié", variant: "success" }); }} aria-label="Copier le checksum"><Icon name="copy" size={15} /></Button></dd></div>
              </dl>
              <div className="mt-4 rounded-xl border border-border bg-surface p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <DocumentOriginBadge origin={document.origin} />
                  <DocumentSecurityBadge status={document.version.security_status} report={document.version.security_report} />
                  {document.version.security_scanned_at ? (
                    <span className="text-[10px] text-muted-foreground">Contrôlé le {formatDate(document.version.security_scanned_at, true)}</span>
                  ) : null}
                </div>
                <p className="mt-2 whitespace-pre-wrap text-[11px] leading-5 text-muted-foreground">
                  {fileSecurityDescription(document.version.security_status, document.version.security_report)}
                </p>
                {fileSecurityChecks(document.version.security_report).length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {fileSecurityChecks(document.version.security_report).map((check) => (
                      <span key={check} className="rounded-md bg-muted px-2 py-1 font-mono text-[9px] text-muted-foreground">{check}</span>
                    ))}
                  </div>
                ) : null}
              </div>
              {document.version.processing_error ? <div className="mt-4 rounded-xl border border-danger/20 bg-danger-subtle p-3 text-xs leading-5 text-danger-strong">{document.version.processing_error}</div> : null}
            </section>

            <section className="rounded-2xl border border-border bg-surface p-4">
              <div>
                <h3 className="text-sm font-semibold text-foreground">Classification documentaire</h3>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">Corrigez le type métier sans modifier le fichier ni son historique de versions. Le changement invalide les caches de connaissance du projet.</p>
              </div>
              <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                <Select
                  aria-label="Classification documentaire"
                  value={documentType}
                  onChange={(event) => setDocumentType(event.target.value as DocumentType)}
                  disabled={projectArchived || action === "metadata"}
                  className="sm:flex-1"
                >
                  {Object.entries(documentTypeLabels).map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </Select>
                <Button
                  variant="secondary"
                  onClick={() => void handleDocumentTypeUpdate()}
                  loading={action === "metadata"}
                  disabled={projectArchived || documentType === document.document_type}
                >
                  <Icon name="check" size={16} />
                  Enregistrer
                </Button>
              </div>
            </section>

            <section>
              <div className="flex items-center justify-between gap-3">
                <div><h3 className="text-sm font-semibold text-foreground">Actions</h3><p className="mt-1 text-xs text-muted-foreground">Opérations disponibles sur la version courante.</p></div>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                <Button variant="secondary" onClick={() => void handleDownload(document.version)} loading={action === `download-${document.version.version_number}`}><Icon name="download" size={16} />Télécharger</Button>
                {document.version.processing_status === "processed" ? (
                  <Button variant="secondary" onClick={() => void runAction("reprocess", () => reprocessDocument(projectId, document.id), "Document retraité")} loading={action === "reprocess"} disabled={projectArchived}><Icon name="refresh" size={16} />Retraiter</Button>
                ) : (
                  <Button onClick={() => void runAction("process", () => processDocumentVersion(projectId, document.id, document.current_version), "Traitement terminé")} loading={action === "process"} disabled={projectArchived || document.version.processing_status === "processing"}><Icon name="play" size={15} />Lancer le traitement</Button>
                )}
                <input ref={replacementInput} type="file" accept=".pdf,.docx,.xlsx,.txt" className="sr-only" onChange={(event) => void handleReplacement(event.target.files?.[0] ?? null)} />
                <Button variant="secondary" onClick={() => replacementInput.current?.click()} loading={action === "replace"} disabled={projectArchived}><Icon name="upload" size={16} />Nouvelle version</Button>
                <Button variant="outline" className="text-danger-strong hover:border-danger/25 hover:bg-danger-subtle hover:text-danger-strong" onClick={() => setDeleteOpen(true)} disabled={projectArchived}><Icon name="trash" size={16} />Supprimer</Button>
              </div>
            </section>

            <section>
              <div><h3 className="text-sm font-semibold text-foreground">Historique des versions</h3><p className="mt-1 text-xs text-muted-foreground">Les fichiers bruts restent immuables et traçables.</p></div>
              <div className="mt-3 overflow-hidden rounded-xl border border-border">
                {versions.length ? versions.map((version, index) => (
                  <div key={version.id} className={`p-4 ${index ? "border-t border-border" : ""}`}>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2"><p className="text-xs font-semibold text-foreground">Version {version.version_number}</p>{version.version_number === document.current_version ? <span className="rounded-full bg-primary-subtle px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-primary">Courante</span> : null}</div>
                        <p className="mt-1 text-[10px] text-muted-foreground">{formatDate(version.created_at, true)} · {formatBytes(version.file_size_bytes)} · {shortId(version.checksum_sha256, 12)}</p>
                        {version.extraction_completed_at ? <p className="mt-1 text-[10px] text-muted-foreground">Extraction {formatDate(version.extraction_completed_at, true)} · {version.chunk_count} chunk(s)</p> : null}
                      </div>
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        <ProcessingStatusBadge status={version.processing_status} />
                        <DocumentSecurityBadge status={version.security_status} report={version.security_report} />
                        <Button variant="ghost" size="icon" onClick={() => void handleDownload(version)} loading={action === `download-${version.version_number}`} aria-label={`Télécharger la version ${version.version_number}`}><Icon name="download" size={15} /></Button>
                      </div>
                    </div>
                  </div>
                )) : <EmptyState compact icon="layers" title="Aucun historique" description="Les versions importées apparaîtront ici." />}
              </div>
            </section>
          </div>
        ) : (
          <EmptyState compact title="Document indisponible" description="Sélectionnez un document dans la liste." />
        )}
      </Sheet>

      <ConfirmDialog open={deleteOpen} onClose={() => setDeleteOpen(false)} onConfirm={handleDelete} title="Supprimer ce document ?" description="Le document sera désactivé sans suppression physique de son historique." confirmLabel="Supprimer le document" loading={action === "delete"} details={<p>Les versions et événements d’ingestion restent enregistrés pour assurer la traçabilité.</p>} />
    </>
  );
}
