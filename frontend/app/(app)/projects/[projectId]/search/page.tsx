"use client";

import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge, type BadgeTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import { searchProject } from "@/lib/api/retrieval";
import type {
  HybridSearchResponse,
  Project,
  RetrievalMode,
  RetrievalResult,
} from "@/types/domain";

const suggestedQueries = [
  "Quels jalons sont en retard et qui en est responsable ?",
  "Quels objectifs ont été atteints et lesquels restent ouverts ?",
  "Quels changements de périmètre ou restructurations sont documentés ?",
  "Quels risques nécessitent une décision du comité de pilotage ?",
];

interface DocumentGroup {
  documentId: string;
  filename: string;
  version: number;
  documentType: string;
  results: RetrievalResult[];
  best: RetrievalResult;
}

function sourceLocation(result: RetrievalResult): string {
  const citation = result.citation;
  if (citation.page_number !== null && citation.page_number !== undefined) {
    return `Page ${citation.page_number}`;
  }
  if (citation.sheet_name) return `Feuille ${citation.sheet_name}`;
  if (citation.section_title) return citation.section_title;
  return `Passage ${citation.chunk_index + 1}`;
}

function rankingScore(result: RetrievalResult): number {
  return result.score.rerank_score ?? result.score.fusion_score;
}

function rankingLabel(result: RetrievalResult): { label: string; tone: BadgeTone; detail: string } {
  const hasVector = result.score.vector_similarity !== null && result.score.vector_similarity !== undefined;
  const hasLexical = result.score.lexical_score !== null && result.score.lexical_score !== undefined;
  if (result.rank <= 3 && hasVector && hasLexical) {
    return { label: "Correspondance forte", tone: "green", detail: "Confirmée par les moteurs sémantique et lexical" };
  }
  if (result.rank <= 8 && (hasVector || hasLexical)) {
    return { label: "Correspondance utile", tone: "blue", detail: "À vérifier dans le contexte du document" };
  }
  return { label: "Piste exploratoire", tone: "amber", detail: "Résultat de rappel à confirmer" };
}

function cleanPreview(value: string, maxLength = 560): string {
  const cleaned = value
    .replace(/^\s*\|?\s*[-:]+(?:\s*\|\s*[-:]+)+\s*\|?\s*$/gm, " ")
    .replace(/\|/g, " · ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.length > maxLength ? `${cleaned.slice(0, maxLength - 1).trim()}…` : cleaned;
}

function scoreText(value: number | null | undefined, decimals = 3): string {
  return value === null || value === undefined ? "—" : value.toFixed(decimals);
}

function yearFromResult(result: RetrievalResult): string | null {
  const match = `${result.citation.filename} ${result.content.slice(0, 300)}`.match(/\b(?:19|20)\d{2}\b/);
  return match?.[0] ?? null;
}

export default function ProjectSearchPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const requestController = useRef<AbortController | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [projectLoading, setProjectLoading] = useState(true);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<RetrievalMode>("hybrid");
  const [rerank, setRerank] = useState(false);
  const [topK, setTopK] = useState(12);
  const [response, setResponse] = useState<HybridSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [view, setView] = useState<"documents" | "passages">("documents");
  const [selectedDocument, setSelectedDocument] = useState("all");
  const [expandedDocuments, setExpandedDocuments] = useState<Set<string>>(new Set());

  useEffect(() => {
    let active = true;
    setProjectLoading(true);
    getProject(projectId)
      .then((result) => {
        if (active) setProject(result.data);
      })
      .catch((error) => {
        if (active) {
          setProjectError(error instanceof ApiError ? error.message : "Impossible de charger le projet.");
        }
      })
      .finally(() => {
        if (active) setProjectLoading(false);
      });
    return () => {
      active = false;
      requestController.current?.abort();
    };
  }, [projectId]);

  const results = useMemo(() => response?.results ?? [], [response?.results]);
  const groups = useMemo<DocumentGroup[]>(() => {
    const grouped = new Map<string, RetrievalResult[]>();
    for (const result of results) {
      const rows = grouped.get(result.citation.document_id) ?? [];
      rows.push(result);
      grouped.set(result.citation.document_id, rows);
    }
    return [...grouped.entries()]
      .flatMap(([documentId, rows]) => {
        const first = rows[0];
        if (!first) return [];
        const sortedRows = [...rows].sort((left, right) => left.rank - right.rank);
        const best = sortedRows.reduce(
          (currentBest, item) =>
            rankingScore(item) > rankingScore(currentBest) ? item : currentBest,
          first,
        );
        return [{
          documentId,
          filename: first.citation.filename,
          version: first.citation.version_number,
          documentType: first.citation.document_type,
          results: sortedRows,
          best,
        }];
      })
      .sort((left, right) => left.best.rank - right.best.rank);
  }, [results]);
  const filteredResults = useMemo(
    () => selectedDocument === "all" ? results : results.filter((item) => item.citation.document_id === selectedDocument),
    [results, selectedDocument],
  );
  const years = useMemo(
    () => [...new Set(results.map(yearFromResult).filter((value): value is string => Boolean(value)))].sort(),
    [results],
  );

  async function submitSearch(value = query) {
    const cleaned = value.trim();
    if (cleaned.length < 2) return;
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setQuery(cleaned);
    setSearching(true);
    setSearchError(null);
    setSelectedDocument("all");
    setExpandedDocuments(new Set());
    try {
      const result = await searchProject(
        projectId,
        { query: cleaned, mode, top_k: topK, rerank },
        controller.signal,
      );
      setResponse(result.data);
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      setSearchError(error instanceof ApiError ? error.message : "La recherche n’a pas pu être exécutée.");
    } finally {
      if (requestController.current === controller) {
        requestController.current = null;
        setSearching(false);
      }
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitSearch();
    }
  }

  function toggleDocument(documentId: string) {
    setExpandedDocuments((current) => {
      const next = new Set(current);
      if (next.has(documentId)) next.delete(documentId);
      else next.add(documentId);
      return next;
    });
  }

  if (projectLoading) return <PageSkeleton />;
  if (projectError || !project) {
    return <ErrorState title="Recherche inaccessible" description={projectError ?? "Une erreur inattendue s’est produite."} />;
  }

  return (
    <div className="space-y-5">
      <ProjectHeader project={project} />

      <Card className="overflow-hidden">
        <CardHeader
          title="Recherche de preuves"
          description="Retrouvez les faits, décisions, risques, responsables et échéances dans la base documentaire du projet."
          action={<Badge tone="blue" dot>Hybride · citations vérifiables</Badge>}
        />
        <div className="p-4 sm:p-5">
          <div className="rounded-2xl border border-border bg-surface p-2 shadow-card focus-within:border-primary/30 focus-within:ring-4 focus-within:ring-primary/[0.06]">
            <Textarea
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Exemple : quels jalons sont encore en retard en 2026 et quelles preuves le confirment ?"
              rows={3}
              className="min-h-24 resize-y border-0 shadow-none focus:ring-0"
              aria-label="Question de recherche"
            />
            <div className="flex items-center justify-between gap-3 border-t border-border px-1 pt-2">
              <details className="group">
                <summary className="cursor-pointer list-none text-xs font-medium text-muted-foreground hover:text-foreground">
                  <span className="inline-flex items-center gap-1.5"><Icon name="settings" size={14} /> Options avancées</span>
                </summary>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Select value={mode} onChange={(event) => setMode(event.target.value as RetrievalMode)} className="w-48" aria-label="Mode de recherche">
                    <option value="hybrid">Hybride recommandée</option>
                    <option value="vector">Sémantique</option>
                    <option value="lexical">Lexicale exacte</option>
                  </Select>
                  <Select value={String(topK)} onChange={(event) => setTopK(Number(event.target.value))} className="w-40" aria-label="Nombre de passages">
                    <option value="8">8 passages</option>
                    <option value="12">12 passages</option>
                    <option value="20">20 passages</option>
                  </Select>
                  <label className="flex h-10 items-center gap-2 rounded-xl border border-border px-3 text-xs font-medium text-muted-foreground">
                    <input type="checkbox" checked={rerank} onChange={(event) => setRerank(event.target.checked)} className="h-4 w-4 rounded border-border text-primary" />
                    Second classement
                  </label>
                </div>
              </details>
              <Button onClick={() => void submitSearch()} loading={searching} disabled={query.trim().length < 2}>
                <Icon name="search" size={16} /> Rechercher
              </Button>
            </div>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {suggestedQueries.map((suggestion) => (
              <button key={suggestion} type="button" onClick={() => void submitSearch(suggestion)} disabled={searching} className="rounded-full border border-border bg-muted/40 px-3 py-1.5 text-[11px] font-medium text-muted-foreground transition hover:border-primary/25 hover:bg-primary-subtle hover:text-primary disabled:opacity-50">
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {searching ? (
        <div className="space-y-3">{Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-40 rounded-2xl" />)}</div>
      ) : searchError ? (
        <ErrorState title="Recherche impossible" description={searchError} action={<Button onClick={() => void submitSearch()}><Icon name="refresh" size={16} /> Réessayer</Button>} />
      ) : response ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Documents pertinents" value={groups.length} icon="file" description={`${results.length} passage(s) retenu(s)`} />
            <MetricCard label="Périodes couvertes" value={years.length || "—"} icon="clock" tone="green" description={years.length ? years.join(" · ") : "Aucune année détectée"} />
            <MetricCard label="Temps de recherche" value={`${Math.round(response.meta.elapsed_ms)} ms`} icon="trend" tone="blue" description={`${response.meta.fused_candidates} candidat(s) fusionné(s)`} />
            <MetricCard label="Diversité documentaire" value={response.meta.diversity_applied ? "Active" : "Standard"} icon="layers" tone={response.meta.diversity_applied ? "green" : "neutral"} description="Évite qu’un seul document monopolise les résultats" />
          </div>

          <Card className="overflow-hidden">
            <CardHeader
              title="Résultats exploitables"
              description="Vue regroupée par document pour éviter une longue liste de fragments techniques."
              action={
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant={view === "documents" ? "primary" : "outline"} onClick={() => setView("documents")}>Par document</Button>
                  <Button size="sm" variant={view === "passages" ? "primary" : "outline"} onClick={() => setView("passages")}>Tous les passages</Button>
                </div>
              }
            />
            <div className="flex flex-col gap-3 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap gap-2">
                <Badge tone="green">{response.meta.query_variants.length} variante(s) exécutée(s)</Badge>
                <Badge tone="blue">{groups.length} document(s)</Badge>
                {years.length ? <Badge tone="neutral">{years.join(" · ")}</Badge> : null}
              </div>
              <Select value={selectedDocument} onChange={(event) => setSelectedDocument(event.target.value)} className="sm:w-72" aria-label="Filtrer par document">
                <option value="all">Tous les documents</option>
                {groups.map((group) => <option key={group.documentId} value={group.documentId}>{group.filename}</option>)}
              </Select>
            </div>
            <details className="border-b border-border bg-muted/20 px-5 py-3">
              <summary className="cursor-pointer text-xs font-semibold text-muted-foreground">Voir le plan technique de récupération</summary>
              <div className="mt-3 space-y-3 text-xs text-muted-foreground">
                <div className="flex flex-wrap gap-2">{response.meta.query_variants.map((variant, index) => <span key={`${variant}-${index}`} className="rounded-lg border border-border bg-surface px-2.5 py-1.5">{variant}</span>)}</div>
                {response.meta.expanded_terms.length ? <p><strong className="text-foreground">Termes associés :</strong> {response.meta.expanded_terms.join(" · ")}</p> : null}
              </div>
            </details>

            {results.length === 0 ? (
              <EmptyState icon="search" title="Aucune preuve pertinente" description="Reformulez la question, utilisez un terme métier présent dans les documents ou augmentez le nombre de passages." />
            ) : view === "documents" ? (
              <div className="divide-y divide-border">
                {groups.filter((group) => selectedDocument === "all" || group.documentId === selectedDocument).map((group) => {
                  const ranking = rankingLabel(group.best);
                  const expanded = expandedDocuments.has(group.documentId);
                  const locations = [...new Set(group.results.map(sourceLocation))];
                  return (
                    <article key={group.documentId} className="px-5 py-5 sm:px-6">
                      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary-subtle text-primary"><Icon name="file" size={16} /></span>
                            <h3 className="min-w-0 truncate text-sm font-semibold text-foreground" title={group.filename}>{group.filename}</h3>
                            <Badge tone="neutral">v{group.version}</Badge>
                            <Badge tone={ranking.tone}>{ranking.label}</Badge>
                          </div>
                          <p className="mt-2 text-xs text-muted-foreground">{group.results.length} passage(s) · {locations.slice(0, 4).join(" · ")}</p>
                          <p className="mt-3 text-sm leading-7 text-foreground">{cleanPreview(group.best.content)}</p>
                          <p className="mt-2 text-[11px] text-muted-foreground">{ranking.detail}</p>
                        </div>
                        <Button size="sm" variant="outline" onClick={() => toggleDocument(group.documentId)}>
                          <Icon name="chevron-down"
                            className={`transition-transform duration-200 ${
                              expanded ? "rotate-180" : ""
                            }`} size={14} /> {expanded ? "Réduire" : "Voir les preuves"}
                        </Button>
                      </div>
                      {expanded ? (
                        <div className="mt-5 space-y-3 border-t border-border pt-4">
                          {group.results.map((result) => (
                            <details key={result.citation.chunk_id} className="rounded-xl border border-border bg-muted/20 p-4">
                              <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3">
                                <span className="flex items-center gap-2 text-xs font-semibold text-foreground"><Badge tone="blue">#{result.rank}</Badge>{sourceLocation(result)}</span>
                                <span className="text-[10px] text-muted-foreground">RRF {scoreText(result.score.fusion_score)} · cosinus {scoreText(result.score.vector_similarity)}</span>
                              </summary>
                              <MarkdownContent content={result.content} className="mt-4 text-foreground" />
                            </details>
                          ))}
                        </div>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            ) : (
              <div className="divide-y divide-border">
                {filteredResults.map((result) => {
                  const ranking = rankingLabel(result);
                  return (
                    <article key={result.citation.chunk_id} className="px-5 py-4 sm:px-6">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone="blue">#{result.rank}</Badge>
                        <span className="text-xs font-semibold text-foreground">{result.citation.filename}</span>
                        <Badge tone="neutral">{sourceLocation(result)}</Badge>
                        <Badge tone={ranking.tone}>{ranking.label}</Badge>
                      </div>
                      <p className="mt-3 text-sm leading-7 text-foreground">{cleanPreview(result.content, 760)}</p>
                      <details className="mt-3"><summary className="cursor-pointer text-xs font-medium text-primary">Afficher le passage complet</summary><MarkdownContent content={result.content} className="mt-3 text-foreground" /></details>
                    </article>
                  );
                })}
              </div>
            )}
          </Card>
        </>
      ) : (
        <EmptyState icon="search" title="Posez une question métier" description="Le système retournera les documents, passages et emplacements exacts qui peuvent être vérifiés par un professionnel." />
      )}
    </div>
  );
}
