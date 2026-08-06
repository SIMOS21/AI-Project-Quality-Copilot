"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DocumentDetailSheet } from "@/components/documents/document-detail-sheet";
import { DocumentUploader } from "@/components/documents/document-uploader";
import { DocumentOriginBadge, DocumentSecurityBadge } from "@/components/documents/document-security";
import { ProjectHeader } from "@/components/projects/project-header";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { Skeleton } from "@/components/ui/skeleton";
import { ProcessingStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { ApiError } from "@/lib/api/client";
import { listDocuments } from "@/lib/api/documents";
import { getProject } from "@/lib/api/projects";
import {
  documentTypeLabels,
  formatBytes,
  formatDate,
  formatRelativeDate,
} from "@/lib/formatters";
import type {
  DocumentType,
  ProcessingStatus,
  Project,
  ProjectDocument,
  UploadResult,
} from "@/types/domain";

export default function ProjectDocumentsPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [project, setProject] = useState<Project | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search);
  const [documentType, setDocumentType] = useState<DocumentType | "">("");
  const [processingStatus, setProcessingStatus] = useState<ProcessingStatus | "">("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, documentResponse] = await Promise.all([
        getProject(projectId),
        listDocuments(projectId, {
          page,
          pageSize: 20,
          documentType,
          processingStatus,
          search: debouncedSearch,
          isActive: true,
        }),
      ]);
      setProject(projectResponse.data);
      setDocuments(documentResponse.data);
      setTotal(Number(documentResponse.meta.total ?? documentResponse.data.length));
      setPages(Number(documentResponse.meta.pages ?? 0));
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger les documents.");
    } finally {
      setLoading(false);
    }
  }, [debouncedSearch, documentType, page, processingStatus, projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => setPage(1), [debouncedSearch, documentType, processingStatus]);

  async function handleUploaded(result: UploadResult) {
    showToast({
      title: "Document importé",
      description: `${result.original_filename} a été vérifié puis stocké en version ${result.version_number}.`,
      variant: result.security_status === "safe" ? "success" : "info",
    });
    await load();
    setSelectedDocumentId(result.document_id);
  }

  if (!project && loading) {
    return <div className="space-y-5"><Skeleton className="h-52 rounded-2xl" /><Skeleton className="h-72 rounded-2xl" /></div>;
  }
  if (!project && error) {
    return <ErrorState title="Espace documentaire inaccessible" description={error} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />;
  }
  if (!project) return null;

  return (
    <div className="space-y-6">
      <ProjectHeader project={project} />

      <DocumentUploader projectId={project.id} disabled={project.status === "archived"} onUploaded={handleUploaded} />

      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-border p-4 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-foreground">Bibliothèque documentaire</h2>
            <p className="mt-1 text-xs text-muted-foreground">{total} document(s) actif(s) dans le projet.</p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row lg:justify-end">
            <div className="relative min-w-0 sm:w-64">
              <Icon name="search" size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Rechercher un fichier…" className="pl-9" aria-label="Rechercher un document" />
            </div>
            <Select value={documentType} onChange={(event) => setDocumentType(event.target.value as DocumentType | "")} className="sm:w-52" aria-label="Filtrer par type">
              <option value="">Tous les types</option>
              {Object.entries(documentTypeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <Select value={processingStatus} onChange={(event) => setProcessingStatus(event.target.value as ProcessingStatus | "")} className="sm:w-44" aria-label="Filtrer par traitement">
              <option value="">Tous les états</option>
              <option value="uploaded">Importé</option>
              <option value="processing">Traitement</option>
              <option value="processed">Traité</option>
              <option value="failed">Échec</option>
            </Select>
            <Button variant="secondary" size="icon" onClick={() => void load()} aria-label="Actualiser"><Icon name="refresh" size={16} /></Button>
          </div>
        </div>

        {loading ? (
          <div className="space-y-2 p-4 sm:p-5">{Array.from({ length: 6 }, (_, index) => <Skeleton key={index} className="h-16 rounded-xl" />)}</div>
        ) : error ? (
          <ErrorState compact description={error} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />
        ) : documents.length === 0 ? (
          <EmptyState
            icon="file"
            title={search || documentType || processingStatus ? "Aucun document correspondant" : "Bibliothèque vide"}
            description={search || documentType || processingStatus ? "Modifiez les filtres ou la recherche." : project.status === "archived" ? "Ce projet archivé ne contient aucun document actif." : "Utilisez la zone d’import ci-dessus pour ajouter le premier fichier."}
          />
        ) : (
          <>
            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full min-w-[980px] border-collapse">
                <caption className="sr-only">Documents du projet</caption>
                <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  <tr>
                    <th className="px-5 py-3">Document</th>
                    <th className="px-4 py-3">Classification</th>
                    <th className="px-4 py-3">Version</th>
                    <th className="px-4 py-3">Taille</th>
                    <th className="px-4 py-3">Traitement</th>
                    <th className="px-4 py-3">Mise à jour</th>
                    <th className="w-14 px-4 py-3"><span className="sr-only">Détails</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {documents.map((document) => (
                    <tr key={document.id} className="group cursor-pointer transition hover:bg-muted/[0.45]" onClick={() => setSelectedDocumentId(document.id)}>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-3">
                          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-border bg-muted text-muted-foreground"><Icon name="file" size={16} /></span>
                          <div className="min-w-0">
                            <p className="max-w-sm truncate text-sm font-semibold text-foreground group-hover:text-primary" title={document.original_filename}>{document.original_filename}</p>
                            <p className="mt-0.5 truncate font-mono text-[9px] text-muted-foreground" title={document.version.mime_type}>{document.version.mime_type}</p>
                            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                              <DocumentSecurityBadge status={document.version.security_status} report={document.version.security_report} />
                              {document.origin === "chat_attachment" ? <DocumentOriginBadge origin={document.origin} /> : null}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-4 text-xs text-muted-foreground">{documentTypeLabels[document.document_type]}</td>
                      <td className="px-4 py-4"><span className="rounded-lg border border-border bg-muted px-2 py-1 text-[10px] font-semibold text-muted-foreground">v{document.current_version}</span></td>
                      <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">{formatBytes(document.version.file_size_bytes)}</td>
                      <td className="px-4 py-4"><ProcessingStatusBadge status={document.version.processing_status} /></td>
                      <td className="px-4 py-4"><p className="text-xs font-medium text-foreground">{formatDate(document.updated_at)}</p><p className="mt-0.5 text-[10px] text-muted-foreground">{formatRelativeDate(document.updated_at)}</p></td>
                      <td className="px-4 py-4"><Button variant="ghost" size="icon" onClick={(event) => { event.stopPropagation(); setSelectedDocumentId(document.id); }} aria-label={`Voir ${document.original_filename}`}><Icon name="chevron-right" size={16} /></Button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="divide-y divide-border lg:hidden">
              {documents.map((document) => (
                <button key={document.id} type="button" onClick={() => setSelectedDocumentId(document.id)} className="block w-full p-4 text-left transition hover:bg-muted/[0.45]">
                  <div className="flex items-start gap-3">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-border bg-muted text-muted-foreground"><Icon name="file" size={16} /></span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-foreground">{document.original_filename}</p>
                      <p className="mt-1 text-xs text-muted-foreground">{documentTypeLabels[document.document_type]} · v{document.current_version} · {formatBytes(document.version.file_size_bytes)}</p>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <ProcessingStatusBadge status={document.version.processing_status} />
                        <DocumentSecurityBadge status={document.version.security_status} report={document.version.security_report} />
                        {document.origin === "chat_attachment" ? <DocumentOriginBadge origin={document.origin} /> : null}
                        <span className="text-[10px] text-muted-foreground">{formatRelativeDate(document.updated_at)}</span>
                      </div>
                    </div>
                    <Icon name="chevron-right" size={16} className="mt-1 shrink-0 text-muted-foreground" />
                  </div>
                </button>
              ))}
            </div>

            <div className="flex flex-col gap-3 border-t border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <p className="text-xs text-muted-foreground">{total} document(s) · Page {page} sur {Math.max(1, pages)}</p>
              <div className="flex gap-2">
                <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}><Icon name="chevron-left" size={14} />Précédent</Button>
                <Button variant="secondary" size="sm" disabled={pages === 0 || page >= pages} onClick={() => setPage((value) => value + 1)}>Suivant<Icon name="chevron-right" size={14} /></Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <DocumentDetailSheet
        projectId={project.id}
        documentId={selectedDocumentId}
        open={Boolean(selectedDocumentId)}
        projectArchived={project.status === "archived"}
        onClose={() => setSelectedDocumentId(null)}
        onChanged={load}
      />
    </div>
  );
}
