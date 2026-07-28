"use client";

import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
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


function formatSearchResultContent(content: string): string {
  return content
    .replace(/\r\n?/g, "\n")
    .trim()
    .split(/\n{2,}/)
    .map((paragraph) =>
      paragraph
        .split(/\n+/)
        .map((line) => line.trim())
        .filter(Boolean)
        .join(" "),
    )
    .filter(Boolean)
    .join("\n\n");
}

const suggestedQueries = [
  "risques principaux du projet",
  "responsable qualité et fréquence des contrôles",
  "date de livraison prévisionnelle",
  "actions correctives pour les anomalies critiques",
];

function sourceLocation(result: RetrievalResult): string {
  const citation = result.citation;
  if (citation.page_number !== null && citation.page_number !== undefined) {
    return `Page ${citation.page_number}`;
  }
  if (citation.sheet_name) return `Feuille ${citation.sheet_name}`;
  if (citation.section_title) return citation.section_title;
  return `Chunk ${citation.chunk_index + 1}`;
}

function scorePercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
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
  const [topK, setTopK] = useState(8);
  const [response, setResponse] = useState<HybridSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setProjectLoading(true);
    getProject(projectId)
      .then((result) => {
        if (active) setProject(result.data);
      })
      .catch((unknownError) => {
        if (active) {
          setProjectError(
            unknownError instanceof ApiError
              ? unknownError.message
              : "Impossible de charger le projet.",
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

  const results = response?.results ?? [];
  const averageFusionScore = useMemo(() => {
    if (!results.length) return null;
    return results.reduce((sum, result) => sum + result.score.fusion_score, 0) / results.length;
  }, [results]);

  async function submitSearch(value = query) {
    const cleaned = value.trim();
    if (cleaned.length < 2 || searching) return;
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setQuery(cleaned);
    setSearching(true);
    setSearchError(null);
    try {
      const result = await searchProject(
        projectId,
        {
          query: cleaned,
          mode,
          top_k: topK,
          rerank,
        },
        controller.signal,
      );
      setResponse(result.data);
    } catch (unknownError) {
      if (unknownError instanceof DOMException && unknownError.name === "AbortError") return;
      setSearchError(
        unknownError instanceof ApiError
          ? unknownError.message
          : "La recherche n’a pas pu être exécutée.",
      );
    } finally {
      setSearching(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitSearch();
    }
  }

  if (projectLoading) return <PageSkeleton />;
  if (projectError || !project) {
    return (
      <ErrorState
        title="Recherche technique inaccessible"
        description={projectError ?? "Une erreur inattendue s’est produite."}
      />
    );
  }

  return (
    <div className="space-y-6">
      <ProjectHeader project={project} />

      <Card className="overflow-hidden">
        <CardHeader
          title="Recherche technique"
          description="Inspectez les passages utilisés par le RAG avant la génération d’une réponse."
          action={<Badge tone="blue" dot>Hybride · pgvector + PostgreSQL FTS</Badge>}
        />
        <div className="p-4 sm:p-5">
          <div className="rounded-2xl border border-border bg-surface p-2 shadow-card focus-within:border-primary/30 focus-within:ring-4 focus-within:ring-primary/[0.06]">
            <Textarea
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Recherchez un fait, un risque, une action ou une échéance dans les documents…"
              rows={3}
              className="min-h-24 resize-y border-0 shadow-none focus:ring-0"
              aria-label="Requête documentaire"
            />
            <div className="flex flex-col gap-2 border-t border-border px-1 pt-2 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-col gap-2 sm:flex-row">
                <Select
                  value={mode}
                  onChange={(event) => setMode(event.target.value as RetrievalMode)}
                  className="sm:w-48"
                  aria-label="Mode de recherche"
                >
                  <option value="hybrid">Recherche hybride</option>
                  <option value="vector">Recherche sémantique</option>
                  <option value="lexical">Recherche lexicale</option>
                </Select>
                <Select
                  value={String(topK)}
                  onChange={(event) => setTopK(Number(event.target.value))}
                  className="sm:w-36"
                  aria-label="Nombre de résultats"
                >
                  <option value="5">5 résultats</option>
                  <option value="8">8 résultats</option>
                  <option value="12">12 résultats</option>
                  <option value="20">20 résultats</option>
                </Select>
                <label className="flex h-10 items-center gap-2 rounded-xl border border-border px-3 text-xs font-medium text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={rerank}
                    onChange={(event) => setRerank(event.target.checked)}
                    className="h-4 w-4 rounded border-border text-primary focus:ring-primary/20"
                  />
                  Reranking
                </label>
              </div>
              <Button
                onClick={() => void submitSearch()}
                loading={searching}
                disabled={query.trim().length < 2}
              >
                <Icon name="search" size={16} /> Rechercher
              </Button>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            {suggestedQueries.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => void submitSearch(suggestion)}
                disabled={searching}
                className="rounded-full border border-border bg-muted/40 px-3 py-1.5 text-[11px] font-medium text-muted-foreground transition hover:border-primary/25 hover:bg-primary-subtle hover:text-primary disabled:opacity-50"
              >
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {searching ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-44 rounded-2xl" />
          ))}
        </div>
      ) : searchError ? (
        <ErrorState
          title="Recherche impossible"
          description={searchError}
          action={
            <Button onClick={() => void submitSearch()}>
              <Icon name="refresh" size={16} /> Réessayer
            </Button>
          }
        />
      ) : response ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Résultats retenus"
              value={results.length}
              icon="search"
              description={`${response.meta.fused_candidates} candidat(s) fusionné(s)`}
            />
            <MetricCard
              label="Temps de recherche"
              value={`${Math.round(response.meta.elapsed_ms)} ms`}
              icon="clock"
              tone="green"
              description={`${response.meta.mode} · top ${response.meta.top_k}`}
            />
            <MetricCard
              label="Score de fusion moyen"
              value={averageFusionScore === null ? "—" : scorePercent(averageFusionScore)}
              icon="trend"
              tone="blue"
              description="Indicateur relatif de classement"
            />
            <MetricCard
              label="Reranking"
              value={response.meta.rerank_applied ? "Actif" : "Inactif"}
              icon="layers"
              tone={response.meta.rerank_applied ? "green" : "neutral"}
              description={response.meta.rerank_model ?? "Aucun second classement"}
            />
          </div>

          {results.length === 0 ? (
            <EmptyState
              icon="search"
              title="Aucun passage pertinent"
              description="Essayez une formulation différente, un autre mode ou davantage de résultats."
            />
          ) : (
            <div className="space-y-3">
              {results.map((result) => (
                <Card key={result.citation.chunk_id} className="overflow-hidden">
                  <div className="flex flex-col gap-3 border-b border-border px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="grid h-7 min-w-7 place-items-center rounded-lg bg-primary text-xs font-bold text-white">
                          {result.rank}
                        </span>
                        <p className="max-w-xl truncate text-sm font-semibold text-foreground" title={result.citation.filename}>
                          {result.citation.filename}
                        </p>
                        <Badge tone="neutral">v{result.citation.version_number}</Badge>
                        <Badge tone="blue">{sourceLocation(result)}</Badge>
                      </div>
                      <p className="mt-2 font-mono text-[10px] text-muted-foreground">
                        Chunk {result.citation.chunk_index + 1} · {result.citation.source_kind}
                      </p>
                    </div>
                    <div className="grid shrink-0 grid-cols-2 gap-2 text-right text-[10px] text-muted-foreground sm:grid-cols-4">
                      <div><span className="block font-semibold text-foreground">{scorePercent(result.score.vector_similarity)}</span>Sémantique</div>
                      <div><span className="block font-semibold text-foreground">{scorePercent(result.score.lexical_score)}</span>Lexical</div>
                      <div><span className="block font-semibold text-foreground">{scorePercent(result.score.fusion_score)}</span>Fusion</div>
                      <div><span className="block font-semibold text-foreground">{scorePercent(result.score.rerank_score)}</span>Rerank</div>
                    </div>
                  </div>
                  <div className="px-5 py-4">
                    <p className="whitespace-pre-wrap text-sm leading-7 text-foreground min-w-0 break-words max-h-96 overflow-y-auto pr-2">
                      {formatSearchResultContent(result.content)}
                    </p>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      ) : (
        <EmptyState
          icon="search"
          title="Inspectez le moteur de récupération"
          description="Lancez une requête pour comparer les résultats vectoriels, lexicaux, fusionnés et rerankés."
        />
      )}
    </div>
  );
}
