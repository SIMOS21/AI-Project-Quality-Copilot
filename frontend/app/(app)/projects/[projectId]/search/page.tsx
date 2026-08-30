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
import { aiProviderErrorMessage } from "@/lib/ai-provider-errors";
import { downloadDocumentVersion } from "@/lib/api/documents";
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
  year: number | null;
  results: RetrievalResult[];
  best: RetrievalResult;
}

type RelevanceFilter = "all" | "strong" | "useful" | "exploratory";

function sourceLocation(result: RetrievalResult): string {
  const citation = result.citation;
  if (citation.page_number !== null && citation.page_number !== undefined) {
    return `Page ${citation.page_number}`;
  }
  if (citation.sheet_name) return `Feuille ${citation.sheet_name}`;
  if (citation.section_title) return citation.section_title;
  return `Passage ${citation.chunk_index + 1}`;
}

function rankingLabel(result: RetrievalResult): {
  key: Exclude<RelevanceFilter, "all">;
  label: string;
  tone: BadgeTone;
  detail: string;
} {
  const score = result.score.business_relevance;
  const dualEngine =
    result.score.vector_similarity !== null &&
    result.score.vector_similarity !== undefined &&
    result.score.lexical_score !== null &&
    result.score.lexical_score !== undefined;
  if (score >= 0.52 || (score >= 0.42 && dualEngine)) {
    return {
      key: "strong",
      label: "Correspondance forte",
      tone: "green",
      detail: "La preuve couvre directement plusieurs termes de la question.",
    };
  }
  if (score >= 0.24) {
    return {
      key: "useful",
      label: "Correspondance utile",
      tone: "blue",
      detail: "La preuve est liée au sujet et doit être vérifiée dans son contexte.",
    };
  }
  return {
    key: "exploratory",
    label: "Piste exploratoire",
    tone: "amber",
    detail: "Résultat de rappel : confirmation professionnelle recommandée.",
  };
}

function scorePercent(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${Math.round(value * 100)} %`;
}

function statusTone(label: string): BadgeTone {
  if (["Retardé", "Annulé", "Non atteint", "Risque signalé"].includes(label)) return "amber";
  if (["Atteint", "En cours", "Pas encore exigible", "Prévu"].includes(label)) return "green";
  if (label === "Restructuré") return "purple";
  return "neutral";
}

function downloadText(filename: string, content: string, type: string) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function csvCell(value: unknown): string {
  const text = String(value ?? "").replace(/\r?\n/g, " ");
  return `"${text.replace(/"/g, '""')}"`;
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
  const [selectedYear, setSelectedYear] = useState("all");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [selectedRelevance, setSelectedRelevance] = useState<RelevanceFilter>("all");
  const [expandedDocuments, setExpandedDocuments] = useState<Set<string>>(new Set());
  const [sourceAction, setSourceAction] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setProjectLoading(true);
    getProject(projectId)
      .then((result) => {
        if (active) setProject(result.data);
      })
      .catch((error) => {
        if (active) {
          setProjectError(
            error instanceof ApiError ? error.message : "Impossible de charger le projet.",
          );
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
  const hasCredibleEvidence = useMemo(
    () => results.some((item) => item.score.business_relevance >= 0.18),
    [results],
  );
  const years = useMemo(() => response?.meta.years_covered ?? [], [response?.meta.years_covered]);
  const categories = useMemo(
    () =>
      [...new Map(results.map((item) => [item.evidence_category, item.evidence_category_label])).entries()]
        .sort((left, right) => left[1].localeCompare(right[1], "fr")),
    [results],
  );

  const filteredResults = useMemo(
    () =>
      results.filter((item) => {
        if (selectedDocument !== "all" && item.citation.document_id !== selectedDocument) {
          return false;
        }
        if (selectedYear !== "all" && String(item.citation.document_year ?? "") !== selectedYear) {
          return false;
        }
        if (selectedCategory !== "all" && item.evidence_category !== selectedCategory) {
          return false;
        }
        if (selectedRelevance !== "all" && rankingLabel(item).key !== selectedRelevance) {
          return false;
        }
        return true;
      }),
    [results, selectedCategory, selectedDocument, selectedRelevance, selectedYear],
  );

  const groups = useMemo<DocumentGroup[]>(() => {
    const grouped = new Map<string, RetrievalResult[]>();
    for (const result of filteredResults) {
      const rows = grouped.get(result.citation.document_id) ?? [];
      rows.push(result);
      grouped.set(result.citation.document_id, rows);
    }
    return [...grouped.entries()]
      .flatMap(([documentId, rows]) => {
        const sortedRows = [...rows].sort(
          (left, right) => right.score.business_relevance - left.score.business_relevance,
        );
        const first = sortedRows[0];
        if (!first) return [];
        return [
          {
            documentId,
            filename: first.citation.filename,
            version: first.citation.version_number,
            documentType: first.citation.document_type,
            year: first.citation.document_year ?? null,
            results: sortedRows,
            best: first,
          },
        ];
      })
      .sort((left, right) => right.best.score.business_relevance - left.best.score.business_relevance);
  }, [filteredResults]);

  const filteredTimeline = useMemo(
    () =>
      (response?.timeline ?? []).filter((item) => {
        if (selectedDocument !== "all" && item.document_id !== selectedDocument) return false;
        if (selectedYear !== "all" && String(item.year ?? "") !== selectedYear) return false;
        if (selectedCategory !== "all" && item.category !== selectedCategory) return false;
        return true;
      }),
    [response?.timeline, selectedCategory, selectedDocument, selectedYear],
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
    setSelectedYear("all");
    setSelectedCategory("all");
    setSelectedRelevance("all");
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
      setSearchError(aiProviderErrorMessage(error, "La recherche n’a pas pu être exécutée."));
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

  async function openSource(result: RetrievalResult) {
    const key = result.citation.chunk_id;
    setSourceAction(key);
    try {
      const downloaded = await downloadDocumentVersion(
        projectId,
        result.citation.document_id,
        result.citation.version_number,
        result.citation.filename,
      );
      const url = URL.createObjectURL(downloaded.blob);
      const page = result.citation.page_number;
      window.open(page ? `${url}#page=${page}` : url, "_blank", "noopener,noreferrer");
      window.setTimeout(() => URL.revokeObjectURL(url), 120_000);
    } finally {
      setSourceAction(null);
    }
  }

  function exportCsv() {
    const header = [
      "Rang",
      "Document",
      "Année",
      "Emplacement",
      "Catégorie",
      "Statuts",
      "Pertinence métier",
      "Résumé de preuve",
    ];
    const rows = filteredResults.map((item) => [
      item.rank,
      item.citation.filename,
      item.citation.document_year ?? "",
      sourceLocation(item),
      item.evidence_category_label,
      item.status_labels.join("; "),
      item.score.business_relevance,
      item.evidence_summary,
    ]);
    downloadText(
      `preuves-${projectId}.csv`,
      [header, ...rows].map((row) => row.map(csvCell).join(",")).join("\n"),
      "text/csv;charset=utf-8",
    );
  }

  function exportMarkdown() {
    const blocks = filteredResults.map(
      (item) =>
        `## ${item.citation.filename} — ${sourceLocation(item)}\n\n` +
        `- Année : ${item.citation.document_year ?? "non déterminée"}\n` +
        `- Catégorie : ${item.evidence_category_label}\n` +
        `- Pertinence métier : ${scorePercent(item.score.business_relevance)}\n` +
        `- Statuts : ${item.status_labels.join(", ") || "aucun signal"}\n\n` +
        `${item.evidence_summary}\n`,
    );
    downloadText(
      `dossier-preuves-${projectId}.md`,
      `# Dossier de preuves\n\nQuestion : ${query}\n\n${blocks.join("\n")}`,
      "text/markdown;charset=utf-8",
    );
  }

  if (projectLoading) return <PageSkeleton />;
  if (projectError || !project) {
    return (
      <ErrorState
        title="Recherche inaccessible"
        description={projectError ?? "Une erreur inattendue s’est produite."}
      />
    );
  }

  return (
    <div className="space-y-5">
      <ProjectHeader project={project} />

      <Card className="overflow-hidden">
        <CardHeader
          title="Professional Evidence Explorer"
          description="Retrouvez, classez et vérifiez les faits utiles à une décision professionnelle."
          action={<Badge tone="blue" dot>Recherche RAG · preuves décisionnelles</Badge>}
        />
        <div className="p-5 sm:p-6">
          <Textarea
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={handleKeyDown}
            rows={4}
            placeholder="Ex. Quels modules restent incomplets, quels impacts cela crée-t-il et quelles preuves le démontrent ?"
          />
          <div className="mt-3 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
            <details className="group flex-1">
              <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                <span className="inline-flex items-center gap-2"><Icon name="filter" size={14} />Options de récupération</span>
              </summary>
              <div className="mt-3 flex flex-wrap gap-3">
                <Select value={mode} onChange={(event) => setMode(event.target.value as RetrievalMode)} className="w-52" aria-label="Mode de recherche">
                  <option value="hybrid">Hybride recommandée</option>
                  <option value="vector">Sémantique</option>
                  <option value="lexical">Mots-clés</option>
                </Select>
                <Select value={topK} onChange={(event) => setTopK(Number(event.target.value))} className="w-40" aria-label="Nombre de passages">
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
            <MetricCard label="Documents pertinents" value={response.meta.documents_covered} icon="file" description={`${results.length} preuve(s) après nettoyage`} />
            <MetricCard label="Période documentaire" value={response.meta.period_start && response.meta.period_end ? `${response.meta.period_start}–${response.meta.period_end}` : "—"} icon="clock" tone="green" description={`${years.length} année(s) issue(s) des documents`} />
            <MetricCard label="Temps de recherche" value={`${Math.round(response.meta.elapsed_ms)} ms`} icon="trend" tone="blue" description={`${response.meta.fused_candidates} candidat(s) fusionné(s)`} />
            <MetricCard label="Nettoyage RAG" value={response.meta.duplicates_removed + response.meta.low_quality_filtered} icon="layers" tone="green" description={`${response.meta.duplicates_removed} doublon(s), ${response.meta.low_quality_filtered} fragment(s) bruité(s)`} />
          </div>

          {results.length > 0 && !hasCredibleEvidence ? (
            <div className="rounded-2xl border border-warning/25 bg-warning-subtle px-4 py-3 text-xs leading-5 text-warning-strong" role="status">
              <div className="flex items-start gap-2">
                <Icon name="alert" size={16} className="mt-0.5 shrink-0" />
                <p><strong>Aucune preuve suffisamment pertinente.</strong> Les éléments ci-dessous sont les meilleurs candidats disponibles pour revue humaine ; ils ne doivent pas être interprétés comme des preuves confirmées.</p>
              </div>
            </div>
          ) : null}

          {response.meta.temporal_evolution_detected && filteredTimeline.length > 1 ? (
            <Card className="overflow-hidden">
              <CardHeader title="Évolution documentaire détectée" description="Les sources couvrent plusieurs années et contiennent des statuts différents. Cette vue signale une évolution à vérifier, sans conclure automatiquement à une contradiction." action={<Badge tone="purple">Chronologie</Badge>} />
              <div className="grid gap-3 p-5 md:grid-cols-2 xl:grid-cols-3">
                {filteredTimeline.slice(0, 9).map((item, index) => (
                  <div key={`${item.document_id}-${item.rank}-${index}`} className="rounded-xl border border-border bg-muted/20 p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="blue">{item.year ?? "Année ?"}</Badge>
                      <Badge tone="neutral">{item.category_label}</Badge>
                      {item.status_labels.slice(0, 2).map((label) => <Badge key={label} tone={statusTone(label)}>{label}</Badge>)}
                    </div>
                    <p className="mt-3 line-clamp-2 text-xs font-semibold text-foreground">{item.filename}</p>
                    <p className="mt-2 text-xs leading-5 text-muted-foreground">{item.summary}</p>
                  </div>
                ))}
              </div>
            </Card>
          ) : null}

          <Card className="overflow-hidden">
            <CardHeader
              title="Dossier de preuves exploitable"
              description="Les passages sont dédupliqués, classés par pertinence métier et regroupés par document."
              action={
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" onClick={exportCsv}><Icon name="download" size={14} /> CSV</Button>
                  <Button size="sm" variant="outline" onClick={exportMarkdown}><Icon name="download" size={14} /> Markdown</Button>
                  <Button size="sm" variant={view === "documents" ? "primary" : "outline"} onClick={() => setView("documents")}>Par document</Button>
                  <Button size="sm" variant={view === "passages" ? "primary" : "outline"} onClick={() => setView("passages")}>Passages</Button>
                </div>
              }
            />

            <div className="grid gap-3 border-b border-border p-4 md:grid-cols-2 xl:grid-cols-4">
              <Select value={selectedDocument} onChange={(event) => setSelectedDocument(event.target.value)} aria-label="Filtrer par document">
                <option value="all">Tous les documents</option>
                {[...new Map(results.map((item) => [item.citation.document_id, item.citation.filename])).entries()].map(([id, filename]) => <option key={id} value={id}>{filename}</option>)}
              </Select>
              <Select value={selectedYear} onChange={(event) => setSelectedYear(event.target.value)} aria-label="Filtrer par année">
                <option value="all">Toutes les années</option>
                {years.map((year) => <option key={year} value={String(year)}>{year}</option>)}
              </Select>
              <Select value={selectedCategory} onChange={(event) => setSelectedCategory(event.target.value)} aria-label="Filtrer par catégorie">
                <option value="all">Toutes les catégories</option>
                {categories.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </Select>
              <Select value={selectedRelevance} onChange={(event) => setSelectedRelevance(event.target.value as RelevanceFilter)} aria-label="Filtrer par pertinence">
                <option value="all">Tous les niveaux</option>
                <option value="strong">Correspondance forte</option>
                <option value="useful">Correspondance utile</option>
                <option value="exploratory">Piste exploratoire</option>
              </Select>
            </div>

            <details className="border-b border-border bg-muted/20 px-5 py-3">
              <summary className="cursor-pointer text-xs font-semibold text-muted-foreground">Voir le plan technique de récupération</summary>
              <div className="mt-3 space-y-3 text-xs text-muted-foreground">
                <div className="flex flex-wrap gap-2">{response.meta.query_variants.map((variant, index) => <span key={`${variant}-${index}`} className="rounded-lg border border-border bg-surface px-2.5 py-1.5">{variant}</span>)}</div>
                {response.meta.expanded_terms.length ? <p><strong className="text-foreground">Termes associés :</strong> {response.meta.expanded_terms.join(" · ")}</p> : null}
                <p><strong className="text-foreground">Statuts détectés :</strong> {Object.entries(response.meta.status_distribution).map(([key, count]) => `${key} (${count})`).join(" · ") || "aucun"}</p>
              </div>
            </details>

            {filteredResults.length === 0 ? (
              <EmptyState icon="search" title="Aucune preuve avec ces filtres" description="Réinitialisez un filtre ou reformulez la question." />
            ) : view === "documents" ? (
              <div className="divide-y divide-border">
                {groups.map((group) => {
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
                            {group.year ? <Badge tone="blue">{group.year}</Badge> : null}
                            <Badge tone={ranking.tone}>{ranking.label}</Badge>
                            <Badge tone="purple">{group.best.evidence_category_label}</Badge>
                          </div>
                          <p className="mt-2 text-xs text-muted-foreground">{group.results.length} preuve(s) · {locations.slice(0, 4).join(" · ")}</p>
                          <p className="mt-3 text-sm leading-7 text-foreground">{group.best.evidence_summary}</p>
                          <div className="mt-3 flex flex-wrap gap-2">
                            {group.best.status_labels.map((label) => <Badge key={label} tone={statusTone(label)}>{label}</Badge>)}
                            {group.best.matched_terms.slice(0, 6).map((term) => <Badge key={term} tone="neutral">{term}</Badge>)}
                          </div>
                          <p className="mt-2 text-[11px] text-muted-foreground">Pertinence métier {scorePercent(group.best.score.business_relevance)} · {ranking.detail}</p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <Button size="sm" variant="outline" onClick={() => void openSource(group.best)} loading={sourceAction === group.best.citation.chunk_id}>
                            <Icon name="external" size={14} /> Ouvrir la source
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => toggleDocument(group.documentId)}>
                            <Icon name="chevron-down" size={14} className={`transition-transform duration-200 ${expanded ? "rotate-180" : ""}`} />
                            {expanded ? "Réduire" : "Voir les preuves"}
                          </Button>
                        </div>
                      </div>
                      {expanded ? (
                        <div className="mt-5 space-y-3 border-t border-border pt-4">
                          {group.results.map((result) => (
                            <details key={result.citation.chunk_id} className="rounded-xl border border-border bg-muted/20 p-4">
                              <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3">
                                <span className="flex items-center gap-2 text-xs font-semibold text-foreground"><Badge tone="blue">#{result.rank}</Badge>{sourceLocation(result)} · {result.evidence_category_label}</span>
                                <span className="text-[10px] text-muted-foreground">Métier {scorePercent(result.score.business_relevance)} · RRF {scorePercent(result.score.fusion_score)} · bruit {scorePercent(result.score.noise_score)}</span>
                              </summary>
                              <p className="mt-4 rounded-lg bg-surface p-3 text-sm leading-6 text-foreground">{result.evidence_summary}</p>
                              <MarkdownContent content={result.content} className="mt-4 text-foreground" />
                              <Button size="sm" variant="ghost" className="mt-3" onClick={() => void openSource(result)} loading={sourceAction === result.citation.chunk_id}><Icon name="external" size={14} /> Ouvrir à la source</Button>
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
                        {result.citation.document_year ? <Badge tone="neutral">{result.citation.document_year}</Badge> : null}
                        <Badge tone="neutral">{sourceLocation(result)}</Badge>
                        <Badge tone={ranking.tone}>{ranking.label}</Badge>
                        <Badge tone="purple">{result.evidence_category_label}</Badge>
                      </div>
                      <p className="mt-3 text-sm leading-7 text-foreground">{result.evidence_summary}</p>
                      <div className="mt-3 flex flex-wrap gap-2">{result.status_labels.map((label) => <Badge key={label} tone={statusTone(label)}>{label}</Badge>)}</div>
                      <details className="mt-3"><summary className="cursor-pointer text-xs font-medium text-primary">Afficher le passage complet</summary><MarkdownContent content={result.content} className="mt-3 text-foreground" /></details>
                      <Button size="sm" variant="ghost" className="mt-3" onClick={() => void openSource(result)} loading={sourceAction === result.citation.chunk_id}><Icon name="external" size={14} /> Ouvrir la source</Button>
                    </article>
                  );
                })}
              </div>
            )}
          </Card>
        </>
      ) : (
        <EmptyState icon="search" title="Posez une question métier" description="Le système retournera un dossier de preuves, une chronologie et les emplacements vérifiables." />
      )}
    </div>
  );
}
