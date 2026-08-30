"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { HorizontalBars, ScoreRing, type ChartDatum } from "@/components/ui/charts";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { ApiError, triggerBrowserDownload } from "@/lib/api/client";
import {
  createEvaluationRun,
  deleteEvaluationRun,
  downloadEvaluationReport,
  getLatestEvaluationRun,
  getQualityIntelligence,
  listEvaluationRuns,
} from "@/lib/api/evaluation";
import { getProject } from "@/lib/api/projects";
import { formatDate, formatNumber, formatPercent } from "@/lib/formatters";
import type {
  EvaluationRun,
  EvaluationSuiteKind,
  Project,
  QualityDimensionScore,
  QualityIntelligence,
  RetrievalBenchmarkMetric,
} from "@/types/domain";

interface EvaluationPageData {
  project: Project;
  latest: EvaluationRun | null;
  history: EvaluationRun[];
  intelligence: QualityIntelligence;
}

const statusLabel: Record<QualityDimensionScore["status"], string> = {
  good: "Maîtrisé",
  watch: "À surveiller",
  critical: "Prioritaire",
  not_assessed: "Non évalué",
};


const suiteSourceLabels: Record<string, string> = {
  pacc_gold_v1: "Gold PACC v1",
  agent_evidence_regression: "Régression Agent",
  agent_evidence_bootstrap: "Régression Agent",
  agent_evidence_smoke: "Smoke Agent",
  manual: "Manuel",
};

const metricHelp = {
  precision: "Part des 5 premiers résultats qui appartiennent au gold set. Le dénominateur reste k=5.",
  recall5: "Part des ancres pertinentes retrouvées dans les 5 premiers résultats.",
  recall10: "Part des ancres pertinentes retrouvées dans les 10 premiers résultats.",
  mrr: "Réciproque du rang de la première preuve pertinente, moyennée sur les cas.",
  ndcg: "Qualité du classement des preuves pertinentes jusqu'au rang 10, normalisée entre 0 et 100%.",
  hit: "Part des questions pour lesquelles au moins une preuve pertinente apparaît dans le top 10.",
  score: "Score transparent: 30% nDCG@10 + 25% MRR + 20% Recall@10 + 15% Precision@5 + 10% Hit@10.",
};

function metricTone(score: number | null): "green" | "amber" | "red" | undefined {
  if (score === null) return undefined;
  if (score >= 80) return "green";
  if (score >= 55) return "amber";
  return "red";
}

function scoreTone(score: number | null): "success" | "warning" | "danger" | "neutral" {
  if (score === null) return "neutral";
  if (score >= 80) return "success";
  if (score >= 55) return "warning";
  return "danger";
}

function fmtMetric(value: number | null | undefined, suffix = "%"): string {
  return value === null || value === undefined ? "—" : `${value.toFixed(value >= 100 ? 0 : 1)}${suffix}`;
}

function configNumber(run: EvaluationRun | null, key: string): number | null {
  if (!run) return null;
  const value = run.configuration[key];
  return typeof value === "number" ? value : null;
}

function retrievalMetricHasSignal(metric: RetrievalBenchmarkMetric): boolean {
  if (!metric.available || metric.case_count <= 0) return false;

  return [
    metric.benchmark_score,
    metric.precision_at_5,
    metric.recall_at_5,
    metric.recall_at_10,
    metric.mrr,
    metric.ndcg_at_10,
    metric.hit_rate_at_10,
  ].some(
    (value) =>
      typeof value === "number" &&
      Number.isFinite(value) &&
      value > 0,
  );
}

function MetricHeader({ label, help }: { label: string; help: string }) {
  return (
    <span className="inline-flex items-center gap-1" title={help}>
      {label}
      <span className="cursor-help text-muted-foreground/70" aria-label={help}>ⓘ</span>
    </span>
  );
}

function RetrievalTable({ metrics, totalCases }: { metrics: RetrievalBenchmarkMetric[]; totalCases: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1120px] border-collapse">
        <caption className="sr-only">Comparaison scientifique des stratégies de retrieval</caption>
        <thead className="bg-muted/[0.55] text-left text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
          <tr>
            <th className="px-5 py-3">Stratégie</th>
            <th className="px-4 py-3"><MetricHeader label="Score" help={metricHelp.score} /></th>
            <th className="px-4 py-3"><MetricHeader label="Precision@5" help={metricHelp.precision} /></th>
            <th className="px-4 py-3"><MetricHeader label="Recall@5" help={metricHelp.recall5} /></th>
            <th className="px-4 py-3"><MetricHeader label="Recall@10" help={metricHelp.recall10} /></th>
            <th className="px-4 py-3"><MetricHeader label="MRR" help={metricHelp.mrr} /></th>
            <th className="px-4 py-3"><MetricHeader label="nDCG@10" help={metricHelp.ndcg} /></th>
            <th className="px-4 py-3"><MetricHeader label="Hit@10" help={metricHelp.hit} /></th>
            <th className="px-4 py-3">Latence moy.</th>
            <th className="px-4 py-3">P95</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {metrics.map((metric) => (
            <tr key={metric.strategy} className={metric.recommended ? "bg-primary-subtle/50" : "hover:bg-muted/[0.35]"}>
              <td className="px-5 py-4">
                <div className="flex items-center gap-2">
                  <p className="text-sm font-semibold text-foreground">{metric.label}</p>
                  {metric.recommended ? <Badge tone="blue">Recommandée</Badge> : null}
                </div>
                <p className="mt-1 max-w-xs text-[10px] leading-4 text-muted-foreground">
                  {metric.available
                    ? `${metric.case_count}/${totalCases} cas scorés${metric.rerank_provider ? ` · ${metric.rerank_provider}` : ""}`
                    : metric.note ?? "Indisponible"}
                </p>
              </td>
              <td className="px-4 py-4 text-xs font-bold tabular-nums text-primary">{metric.available ? fmtMetric(metric.benchmark_score, "/100") : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.precision_at_5) : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.recall_at_5) : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.recall_at_10) : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.mrr) : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.ndcg_at_10) : "—"}</td>
              <td className="px-4 py-4 text-xs font-semibold tabular-nums">{metric.available ? fmtMetric(metric.hit_rate_at_10) : "—"}</td>
              <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">{metric.avg_latency_ms == null ? "—" : `${Math.round(metric.avg_latency_ms)} ms`}</td>
              <td className="px-4 py-4 text-xs tabular-nums text-muted-foreground">{metric.p95_latency_ms == null ? "—" : `${Math.round(metric.p95_latency_ms)} ms`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function EvaluationPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const [data, setData] = useState<EvaluationPageData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [suiteKind, setSuiteKind] = useState<EvaluationSuiteKind>("auto");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, intelligenceResponse, historyResponse] = await Promise.all([
        getProject(projectId),
        getQualityIntelligence(projectId),
        listEvaluationRuns(projectId),
      ]);
      const latest = await getLatestEvaluationRun(projectId).catch((evaluationError: unknown) => {
        if (evaluationError instanceof ApiError && evaluationError.status === 404) return null;
        throw evaluationError;
      });
      setData({
        project: projectResponse.data,
        latest: latest?.data ?? null,
        history: historyResponse.data,
        intelligence: intelligenceResponse.data,
      });
    } catch (unknownError) {
      setError(unknownError instanceof Error ? unknownError.message : "Impossible de charger l'évaluation.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function runBenchmark() {
    setRunning(true);
    try {
      const suiteName = suiteKind === "gold"
        ? "PACC P149995 Gold v1"
        : suiteKind === "smoke"
          ? "Agent evidence smoke suite"
          : suiteKind === "regression"
            ? "Agent evidence regression suite"
            : "Automatic benchmark suite";
      const response = await createEvaluationRun(projectId, {
        suite_name: suiteName,
        suite_kind: suiteKind,
        bootstrap_from_latest_agent: true,
        top_k: 10,
        candidate_k: 50,
        include_rerank: true,
        llm_window_days: 30,
      });
      showToast({
        title: "Benchmark terminé",
        description: `${response.data.case_count} cas conservés dans la suite ${suiteSourceLabels[response.data.suite_source] ?? response.data.suite_source}.`,
        variant: "success",
      });
      await load();
    } catch (unknownError) {
      showToast({
        title: "Benchmark impossible",
        description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
        variant: "error",
      });
    } finally {
      setRunning(false);
    }
  }

  async function deleteLatestBenchmark() {
    if (!data?.latest || deleting) return;

    const confirmed = window.confirm(
      "Supprimer ce benchmark ?\n\n" +
      "Il sera retir? de l?historique actif. " +
      "Ses donn?es resteront conserv?es pour la tra?abilit?."
    );

    if (!confirmed) return;

    setDeleting(true);

    try {
      await deleteEvaluationRun(
        projectId,
        data.latest.id,
      );

      showToast({
        title: "Benchmark supprim?",
        description:
          "Le run a ?t? retir? des vues actives.",
        variant: "success",
      });

      await load();

    } catch (unknownError) {
      showToast({
        title: "Suppression impossible",
        description:
          unknownError instanceof Error
            ? unknownError.message
            : "Une erreur est survenue.",
        variant: "error",
      });

    } finally {
      setDeleting(false);
    }
  }

  async function exportReport() {
    if (!data?.latest) return;
    setDownloading(true);
    try {
      const result = await downloadEvaluationReport(projectId, data.latest.id);
      triggerBrowserDownload(result.blob, result.filename);
      showToast({ title: "Rapport d'évaluation téléchargé", variant: "success" });
    } catch (unknownError) {
      showToast({ title: "Export impossible", description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.", variant: "error" });
    } finally {
      setDownloading(false);
    }
  }

  const retrievalChart = useMemo<ChartDatum[]>(() => {
    return (data?.latest?.retrieval_metrics ?? [])
      .filter((item) => item.available && item.ndcg_at_10 != null)
      .map((item) => ({ label: item.label, value: item.ndcg_at_10 ?? 0, tone: "primary" }));
  }, [data?.latest]);

  const categorySummary = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of data?.latest?.cases ?? []) {
      const category = typeof item.category === "string" ? item.category : "non classé";
      counts.set(category, (counts.get(category) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => a[0].localeCompare(b[0], "fr"));
  }, [data?.latest?.cases]);

  if (loading) return <PageSkeleton />;
  if (error || !data) {
    return <ErrorState title="Évaluation inaccessible" description={error ?? "Une erreur inattendue s'est produite."} action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>} />;
  }

  const latest = data.latest;
  const intelligence = latest?.quality_intelligence ?? data.intelligence;
  const llm = latest?.llm_metrics ?? null;
  const rawRecommendedMetric = latest?.retrieval_metrics.find((item) => item.recommended) ?? null;
  const recommendedMetric = rawRecommendedMetric && retrievalMetricHasSignal(rawRecommendedMetric) ? rawRecommendedMetric : null;
  const answerableCases = configNumber(latest, "answerable_cases") ?? latest?.case_count ?? 0;
  const noAnswerCases = configNumber(latest, "no_answer_cases") ?? 0;
  const latestSuiteLabel = latest ? suiteSourceLabels[latest.suite_source] ?? latest.suite_source : null;
  const readinessProfile = intelligence.dimensions.flatMap((dimension) =>
    dimension.score == null
      ? []
      : [{ label: dimension.label, value: dimension.score, tone: scoreTone(dimension.score) }],
  );

  return (
    <div className="space-y-6">
      <ProjectHeader
        project={data.project}
        actions={
          <>
            {latest ? (
              <>
                <Button
                  variant="secondary"
                  onClick={() => void exportReport()}
                  loading={downloading}
                >
                  <Icon name="download" size={16} />
                  Rapport JSON
                </Button>

                <Button
                  variant="outline"
                  className="text-danger-strong"
                  onClick={() => void deleteLatestBenchmark()}
                  loading={deleting}
                >
                  <Icon name="trash" size={16} />
                  Supprimer le benchmark
                </Button>
              </>
            ) : null}

            <Button
              onClick={() => void runBenchmark()}
              loading={running}
            >
              <Icon name="play" size={16} />
              Lancer le benchmark
            </Button>
          </>
        }
      />

      <section className="rounded-2xl border border-primary/[0.16] bg-gradient-to-br from-primary-subtle via-surface to-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-primary">
              <Icon name="trend" size={15} /> Évaluation Retrieval & qualité
              <Badge tone="purple">Scientific benchmark</Badge>
            </div>
            <h2 className="mt-2 text-xl font-semibold tracking-tight text-foreground">RAG benchmark & Business Quality Intelligence</h2>
            <p className="mt-2 max-w-3xl text-xs leading-5 text-muted-foreground">
              {"Comparez lexical, vectoriel, hybride et reranking avec des définitions métriques explicites. En mode Auto, le corpus PACC active le Gold PACC v1; les autres projets retombent sur la régression Agent."}
            </p>
          </div>
          <div className="flex min-w-[260px] flex-col gap-2 rounded-xl border border-border bg-surface/90 p-3">
            <label htmlFor="evaluation-suite-kind" className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Type de benchmark</label>
            <Select id="evaluation-suite-kind" value={suiteKind} onChange={(event) => setSuiteKind(event.target.value as EvaluationSuiteKind)}>
              <option value="auto">Auto — Gold si PACC, sinon régression</option>
              <option value="gold">Gold PACC v1 — 40 cas</option>
              <option value="regression">Régression Agent</option>
              <option value="smoke">Smoke — 5 cas</option>
            </Select>
            {latest ? <p className="text-[10px] text-muted-foreground"><span className="font-semibold text-foreground">Dernier :</span> {latestSuiteLabel} · {latest.case_count} cas · {formatDate(latest.completed_at ?? latest.created_at, true)}</p> : <p className="text-[10px] text-muted-foreground">Aucun benchmark persistant.</p>}
          </div>
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Decision readiness" value={intelligence.decision_readiness_score == null ? "—" : Math.round(intelligence.decision_readiness_score)} icon="trend" tone={metricTone(intelligence.decision_readiness_score)} description="Score explicable, pas un verdict automatique" />
        <MetricCard label="Qualité technique" value={intelligence.technical_score == null ? "—" : Math.round(intelligence.technical_score)} icon="server" tone={metricTone(intelligence.technical_score)} description="Pipeline déterministe" />
        <MetricCard label="Qualité documentaire" value={intelligence.documentary_score == null ? "—" : Math.round(intelligence.documentary_score)} icon="file" tone={metricTone(intelligence.documentary_score)} description="Documents et versions" />
        <MetricCard label="Qualité métier" value={intelligence.business_score == null ? "—" : Math.round(intelligence.business_score)} icon="sparkles" tone={metricTone(intelligence.business_score)} description={intelligence.business_score == null ? "Non évaluée sans preuves Agent" : "Constats Agent sourcés"} />
      </section>

      <div className="grid gap-5 xl:grid-cols-[0.8fr_1.2fr]">
        <Card>
          <CardHeader title="Intelligence qualité" description="Chaque dimension expose sa couverture et ses facteurs explicatifs." />
          <div className="space-y-3 p-5">
            {intelligence.dimensions.map((dimension) => (
              <div key={dimension.key} className="rounded-xl border border-border bg-muted/20 p-4">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-sm font-semibold text-foreground">{dimension.label}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">{statusLabel[dimension.status]} · {dimension.evidence_count} preuve(s)/contrôle(s)</p>
                  </div>
                  <span className={`text-lg font-semibold tabular-nums ${dimension.score == null ? "text-muted-foreground" : dimension.score >= 80 ? "text-success-strong" : dimension.score >= 55 ? "text-warning-strong" : "text-danger-strong"}`}>{dimension.score == null ? "—" : Math.round(dimension.score)}</span>
                </div>
                {dimension.score == null ? (
                  <div className="mt-3 rounded-md border border-dashed border-border bg-muted/20 px-2.5 py-1.5 text-[10px] font-medium text-muted-foreground">Non évalué — aucun score artificiel n’est affiché.</div>
                ) : (
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted"><div className={`h-full rounded-full ${dimension.status === "good" ? "bg-success" : dimension.status === "watch" ? "bg-warning" : dimension.status === "critical" ? "bg-danger" : "bg-muted-foreground/30"}`} style={{ width: `${dimension.score}%` }} /></div>
                )}
                <p className="mt-2 text-[11px] leading-5 text-muted-foreground">{dimension.explanation}</p>
                {dimension.drivers.length ? <ul className="mt-2 space-y-1 text-[10px] text-muted-foreground">{dimension.drivers.slice(0, 3).map((driver) => <li key={driver}>• {driver}</li>)}</ul> : null}
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader title="Profil de readiness" description="Vue synthétique, avec les dimensions non évaluées laissées explicitement vides." />
          <div className="grid gap-5 p-5 lg:grid-cols-[180px_1fr] lg:items-center">
            <div className="mx-auto"><ScoreRing score={intelligence.decision_readiness_score} label="Decision readiness" /></div>
            {readinessProfile.length ? (
              <HorizontalBars
                data={readinessProfile}
                valueFormatter={(value) => `${Math.round(value)}/100`}
              />
            ) : (
              <EmptyState
                compact
                icon="trend"
                title="Dimensions métier non évaluées"
                description="Aucun score n’est affiché tant qu’aucune preuve Agent suffisante ne permet d’évaluer ces dimensions."
              />
            )}
          </div>
          <div className="border-t border-border px-5 py-4 text-[10px] leading-5 text-muted-foreground">{intelligence.methodology.map((line) => <p key={line}>• {line}</p>)}</div>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <CardHeader
          title="Benchmark retrieval"
          description={latest ? `${answerableCases} cas de pertinence scorés · ${noAnswerCases} contrôle(s) information absente · ${latestSuiteLabel}.` : "Lancez un benchmark pour comparer les stratégies sur un même jeu d'évaluation."}
          action={latestSuiteLabel ? <Badge tone={latest?.suite_source === "pacc_gold_v1" ? "purple" : "blue"}>{latestSuiteLabel}</Badge> : undefined}
        />
        {latest ? <>
          <RetrievalTable metrics={latest.retrieval_metrics} totalCases={answerableCases} />
          {recommendedMetric ? (
            <div className="border-t border-border bg-primary-subtle/35 p-5">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                <div>
                  <div className="flex items-center gap-2"><Icon name="check-circle" size={17} /><p className="text-sm font-semibold text-foreground">{latest.case_count < 5 ? "Meilleure stratégie sur ce benchmark limité" : "Meilleure stratégie sur ce benchmark"} : {recommendedMetric.label}</p></div>
                  <div className="mt-2 space-y-1 text-[11px] leading-5 text-muted-foreground">
                    {recommendedMetric.recommendation_reasons.map((reason) => <p key={reason}>• {reason}</p>)}
                  </div>
                </div>
                <Badge tone="blue">Score {fmtMetric(recommendedMetric.benchmark_score, "/100")}</Badge>
              </div>
            </div>
          ) : rawRecommendedMetric ? (
            <div className="border-t border-border bg-warning-subtle/30 p-5 text-xs leading-5 text-warning-strong">
              Aucune stratégie concluante : le run marque une stratégie comme recommandée mais toutes les métriques Retrieval utiles sont nulles. Relancez un benchmark avec des cas de pertinence réellement scorables avant d’en tirer une conclusion.
            </div>
          ) : null}
          <div className="grid gap-3 border-t border-border p-5 sm:grid-cols-2 xl:grid-cols-5">
            {[
              ["Precision@5", metricHelp.precision],
              ["Recall@10", metricHelp.recall10],
              ["MRR", metricHelp.mrr],
              ["nDCG@10", metricHelp.ndcg],
              ["Hit@10", metricHelp.hit],
            ].map(([label, help]) => <div key={label} className="rounded-xl border border-border bg-muted/20 p-3"><p className="text-xs font-semibold text-foreground">{label}</p><p className="mt-1 text-[10px] leading-4 text-muted-foreground">{help}</p></div>)}
          </div>
          {retrievalChart.length ? <div className="border-t border-border p-5"><p className="mb-4 text-xs font-semibold text-foreground">nDCG@10 par stratégie</p><HorizontalBars data={retrievalChart} valueFormatter={(value) => `${value.toFixed(1)}%`} /></div> : null}
        </> : <EmptyState compact icon="trend" title="Benchmark non exécuté" description="Le mode Auto choisit Gold PACC v1 si le corpus officiel est détecté, sinon une suite de régression Agent." action={<Button onClick={() => void runBenchmark()} loading={running}><Icon name="play" size={16} />Lancer maintenant</Button>} />}
      </Card>

      {latest?.cases.length ? (
        <Card>
          <CardHeader title="Jeu d'évaluation" description={`${latest.case_count} cas persistés avec catégorie, difficulté et unité de pertinence. Les contrôles information absente ne sont pas mélangés aux métriques de retrieval.`} />
          {categorySummary.length ? <div className="flex flex-wrap gap-2 border-b border-border px-5 py-4">{categorySummary.map(([category, count]) => <Badge key={category} tone={category === "information-absente" ? "amber" : "neutral"}>{category} · {count}</Badge>)}</div> : null}
          <div className="divide-y divide-border">
            {latest.cases.slice(0, 12).map((item, index) => {
              const query = typeof item.query === "string" ? item.query : `Cas ${index + 1}`;
              const label = typeof item.source_label === "string" ? item.source_label : latest.suite_source;
              const category = typeof item.category === "string" ? item.category : "non classé";
              const difficulty = typeof item.difficulty === "string" ? item.difficulty : "—";
              const answerable = item.answerable !== false;
              const documentIds = Array.isArray(item.relevant_document_ids) ? item.relevant_document_ids.length : 0;
              const chunkIds = Array.isArray(item.relevant_chunk_ids) ? item.relevant_chunk_ids.length : 0;
              return (
                <div key={String(item.id ?? index)} className="flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <div className="mb-1 flex flex-wrap gap-1.5"><Badge tone="neutral">{category}</Badge><Badge tone="neutral">{difficulty}</Badge>{!answerable ? <Badge tone="amber">Information absente</Badge> : null}</div>
                    <p className="text-xs font-semibold leading-5 text-foreground">{query}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">{label}</p>
                  </div>
                  <span className="shrink-0 rounded-full border border-border bg-muted px-2.5 py-1 text-[10px] font-semibold text-muted-foreground">{answerable ? `${chunkIds} chunk(s) · ${documentIds} doc(s)` : "Non scoré en retrieval"}</span>
                </div>
              );
            })}
          </div>
          {latest.cases.length > 12 ? <div className="border-t border-border px-5 py-3 text-[10px] text-muted-foreground">{latest.cases.length - 12} cas supplémentaires sont conservés dans le rapport JSON.</div> : null}
        </Card>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Qualité opérationnelle LLM" description={llm ? `Fenêtre glissante de ${llm.window_days} jours.` : "Disponible après le premier benchmark."} />
          {llm ? <div className="grid gap-3 p-5 sm:grid-cols-2">
            <MetricCard label="Groundedness" value={fmtMetric(llm.grounded_rate_pct)} icon="shield" tone={metricTone(llm.grounded_rate_pct)} description={`${llm.grounded_messages}/${llm.grounded_messages + llm.ungrounded_messages} réponses validées`} />
            <MetricCard label="Couverture citations" value={fmtMetric(llm.citation_coverage_pct)} icon="file" tone={metricTone(llm.citation_coverage_pct)} description={`${llm.messages_with_citations}/${llm.assistant_messages} réponses avec sources`} />
            <MetricCard label="Intégrité citations" value={fmtMetric(llm.citation_integrity_pct)} icon="check-circle" tone={metricTone(llm.citation_integrity_pct)} description="Chunks cités toujours présents" />
            <MetricCard label="Proxy hallucination" value={fmtMetric(llm.hallucination_proxy_pct)} icon="alert" tone={llm.hallucination_proxy_pct == null ? undefined : llm.hallucination_proxy_pct <= 5 ? "green" : llm.hallucination_proxy_pct <= 15 ? "amber" : "red"} description="Signal opérationnel, pas jugement humain" />
          </div> : <EmptyState compact icon="chat" title="Aucune mesure consolidée" description="Lancez le benchmark pour figer les indicateurs LLM observés." />}
        </Card>

        <Card>
          <CardHeader title="Performance & coût LLM" description="Mesures issues de la télémétrie persistée, sans stocker les prompts bruts." />
          {llm ? <div className="space-y-3 p-5">
            {[
              ["Appels LLM", formatNumber(llm.llm_calls)],
              ["Latence moyenne", llm.avg_latency_ms == null ? "—" : `${Math.round(llm.avg_latency_ms)} ms`],
              ["P95", llm.p95_latency_ms == null ? "—" : `${Math.round(llm.p95_latency_ms)} ms`],
              ["Tokens", formatNumber(llm.total_tokens)],
              ["Cache", formatPercent(llm.cache_hit_rate_pct)],
              ["Fallback", formatPercent(llm.fallback_rate_pct)],
              ["Réparation citations", formatPercent(llm.citation_repair_rate_pct)],
              ["Coût estimé", llm.estimated_cost_usd == null ? "Non configuré" : `$${llm.estimated_cost_usd.toFixed(4)}`],
            ].map(([label, value]) => <div key={label} className="flex items-center justify-between rounded-lg border border-border bg-muted/20 px-3 py-2.5 text-xs"><span className="text-muted-foreground">{label}</span><span className="font-semibold tabular-nums text-foreground">{value}</span></div>)}
            <p className="pt-1 text-[10px] leading-5 text-muted-foreground">{llm.cost_methodology}</p>
            <p className="text-[10px] leading-5 text-muted-foreground">{llm.methodology_note}</p>
          </div> : <EmptyState compact icon="activity" title="Télémétrie non consolidée" description="Le prochain benchmark figera latence, tokens, cache, fallback et réparations." />}
        </Card>
      </div>

      <Card>
        <CardHeader title="Historique d'évaluation" description="Chaque run conserve type de suite, configuration, cas, métriques et snapshot de qualité." />
        {data.history.length ? <div className="divide-y divide-border">{data.history.slice(0, 8).map((run) => {
          const hybrid = run.retrieval_metrics.find((item) => item.strategy === "hybrid");
          const rawRecommended = run.retrieval_metrics.find((item) => item.recommended);
          const recommended = rawRecommended && retrievalMetricHasSignal(rawRecommended) ? rawRecommended : null;
          return <div key={run.id} className="flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"><div><div className="flex flex-wrap items-center gap-2"><p className="text-sm font-semibold text-foreground">{run.suite_name}</p><Badge tone="neutral">{suiteSourceLabels[run.suite_source] ?? run.suite_source}</Badge></div><p className="mt-1 text-[10px] text-muted-foreground">{run.case_count} cas · {formatDate(run.completed_at ?? run.created_at, true)}</p></div><div className="flex flex-wrap gap-5 text-xs"><span><span className="text-muted-foreground">Hybrid nDCG </span><strong>{hybrid?.ndcg_at_10 == null ? "—" : `${hybrid.ndcg_at_10.toFixed(1)}%`}</strong></span><span><span className="text-muted-foreground">Meilleure sur ce run </span><strong>{recommended?.label ?? "Non concluant"}</strong></span><span><span className="text-muted-foreground">Readiness </span><strong>{run.quality_intelligence.decision_readiness_score == null ? "—" : `${Math.round(run.quality_intelligence.decision_readiness_score)}/100`}</strong></span></div></div>;
        })}</div> : <EmptyState compact icon="clock" title="Aucun historique" description="Les exécutions futures apparaîtront ici." />}
      </Card>
    </div>
  );
}
