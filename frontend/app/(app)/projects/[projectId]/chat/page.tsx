"use client";

import { useParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import {
  archiveChatConversation,
  createChatConversation,
  getChatConversation,
  getChatTelemetry,
  listChatConversations,
  sendChatMessageStream,
} from "@/lib/api/chat";
import { ApiError } from "@/lib/api/client";
import { getProject } from "@/lib/api/projects";
import { formatRelativeDate } from "@/lib/formatters";
import type {
  ChatCitation,
  ChatConversation,
  ChatConversationDetail,
  ChatMessage,
  LLMChatTelemetry,
  Project,
  RetrievalMode,
} from "@/types/domain";

const suggestedQuestions = [
  "Quels sont les principaux risques identifiés dans les documents ?",
  "Quelles actions correctives ont un responsable et une échéance ?",
  "Résume les constats qualité les plus importants.",
  "Quels éléments manquent pour considérer le projet comme complet ?",
];

function sourceLocation(citation: ChatCitation): string {
  if (citation.page_number !== null && citation.page_number !== undefined) {
    return `Page ${citation.page_number}`;
  }
  if (citation.sheet_name) return `Feuille ${citation.sheet_name}`;
  if (citation.section_title) return citation.section_title;
  return `Chunk ${citation.chunk_index + 1}`;
}

function AssistantMessageCard({ message }: { message: ChatMessage }) {
  const { showToast } = useToast();

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(message.content);
      showToast({ title: "Réponse copiée", variant: "success" });
    } catch {
      showToast({
        title: "Copie impossible",
        description: "Le presse-papiers n’est pas disponible dans ce navigateur.",
        variant: "error",
      });
    }
  }

  return (
    <article className="flex items-start gap-3" aria-label="Réponse de Quality Copilot">
      <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-primary text-primary-foreground shadow-sm">
        <Icon name="sparkles" size={17} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-4 shadow-card sm:px-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-foreground">Quality Copilot</span>
              {message.grounded ? (
                <Badge tone="green" dot>Réponse sourcée</Badge>
              ) : (
                <Badge tone="amber" dot>Preuves insuffisantes</Badge>
              )}
              {message.usage_metadata?.cache_hit === true ? <Badge tone="blue">Cache sémantique</Badge> : null}
              {message.usage_metadata?.citation_repaired === true ? <Badge tone="amber">Citations réparées</Badge> : null}
              {message.usage_metadata?.fallback_used === true ? <Badge tone="neutral">Fallback LLM</Badge> : null}
            </div>
            <Button variant="ghost" size="sm" onClick={() => void copyAnswer()}>
              <Icon name="copy" size={14} /> Copier
            </Button>
          </div>
          <p className="whitespace-pre-wrap text-sm leading-7 text-foreground">{message.content}</p>

          {message.citations.length > 0 ? (
            <div className="mt-5 border-t border-border pt-4">
              <div className="mb-2 flex items-center gap-2">
                <Icon name="file" size={15} className="text-primary" />
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                  Sources utilisées
                </p>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {message.citations.map((citation) => (
                  <details
                    key={citation.id}
                    className="group rounded-xl border border-border bg-muted/[0.45] p-3 open:bg-surface"
                  >
                    <summary className="flex cursor-pointer list-none items-start gap-2">
                      <span className="grid h-6 min-w-6 place-items-center rounded-md bg-primary-subtle px-1.5 text-[10px] font-bold text-primary">
                        S{citation.source_rank}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-xs font-semibold text-foreground" title={citation.filename}>
                          {citation.filename}
                        </span>
                        <span className="mt-0.5 block text-[10px] text-muted-foreground">
                          v{citation.version_number} · {sourceLocation(citation)}
                        </span>
                      </span>
                      <Icon name="chevron-down" size={14} className="mt-0.5 text-muted-foreground transition group-open:rotate-180" />
                    </summary>
                    <blockquote className="mt-3 border-l-2 border-primary/30 pl-3 text-xs leading-6 text-muted-foreground">
                      {citation.quote}
                    </blockquote>
                  </details>
                ))}
              </div>
            </div>
          ) : null}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-2 px-1 text-[10px] text-muted-foreground">
          <span>{formatRelativeDate(message.created_at)}</span>
          {message.model ? <span>· {message.model}</span> : null}
        </div>
      </div>
    </article>
  );
}

function UserMessageCard({ message }: { message: ChatMessage }) {
  return (
    <article className="flex justify-end" aria-label="Votre question">
      <div className="max-w-[88%] rounded-2xl rounded-tr-md bg-sidebar px-4 py-3 text-sm leading-6 text-white shadow-sm sm:max-w-[76%]">
        <p className="whitespace-pre-wrap">{message.content}</p>
        <p className="mt-1.5 text-right text-[9px] text-slate-400">{formatRelativeDate(message.created_at)}</p>
      </div>
    </article>
  );
}

function PendingUserMessageCard({ content }: { content: string }) {
  return (
    <article className="flex justify-end" aria-label="Votre question en cours d’envoi">
      <div className="max-w-[88%] rounded-2xl rounded-tr-md bg-sidebar px-4 py-3 text-sm leading-6 text-white shadow-sm opacity-80 sm:max-w-[76%]">
        <p className="whitespace-pre-wrap">{content}</p>
        <p className="mt-1.5 text-right text-[9px] text-slate-400">Envoi en cours…</p>
      </div>
    </article>
  );
}

export default function ProjectChatPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { showToast } = useToast();
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const conversationRequestRef = useRef(0);
  const streamControllerRef = useRef<AbortController | null>(null);

  const [project, setProject] = useState<Project | null>(null);
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [telemetry, setTelemetry] = useState<LLMChatTelemetry | null>(null);
  const [activeConversation, setActiveConversation] = useState<ChatConversationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [conversationLoading, setConversationLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [mode, setMode] = useState<RetrievalMode>("hybrid");
  const [rerank, setRerank] = useState(false);
  const [sending, setSending] = useState(false);
  const [streamStatus, setStreamStatus] = useState("Recherche des preuves…");
  const [streamedAnswer, setStreamedAnswer] = useState("");
  const [creating, setCreating] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [archiving, setArchiving] = useState(false);

  const loadConversation = useCallback(async (conversationId: string) => {
    const requestId = conversationRequestRef.current + 1;
    conversationRequestRef.current = requestId;
    setConversationLoading(true);
    try {
      const response = await getChatConversation(projectId, conversationId);
      if (conversationRequestRef.current === requestId) {
        setActiveConversation(response.data);
      }
    } catch (unknownError) {
      if (conversationRequestRef.current === requestId) {
        showToast({
          title: "Conversation inaccessible",
          description:
            unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
          variant: "error",
        });
      }
    } finally {
      if (conversationRequestRef.current === requestId) {
        setConversationLoading(false);
      }
    }
  }, [projectId, showToast]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [projectResponse, conversationsResponse] = await Promise.all([
        getProject(projectId),
        listChatConversations(projectId),
      ]);
      setProject(projectResponse.data);
      setConversations(conversationsResponse.data);
      void getChatTelemetry(projectId)
        .then((telemetryResponse) => setTelemetry(telemetryResponse.data))
        .catch(() => setTelemetry(null));
      if (conversationsResponse.data[0]) {
        await loadConversation(conversationsResponse.data[0].id);
      } else {
        setActiveConversation(null);
      }
    } catch (unknownError) {
      setError(unknownError instanceof ApiError ? unknownError.message : "Impossible de charger le chat du projet.");
    } finally {
      setLoading(false);
    }
  }, [loadConversation, projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    return () => streamControllerRef.current?.abort();
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [activeConversation?.messages.length, pendingQuestion, sending]);

  const activeId = activeConversation?.id ?? null;
  const canSend = Boolean(
    project &&
      project.status !== "archived" &&
      question.trim().length >= 2 &&
      !sending &&
      !creating &&
      !archiving,
  );
  const providerLabel = activeConversation
    ? `${activeConversation.provider} · ${activeConversation.model}`
    : "Fournisseur configuré côté backend";

  async function createConversation(): Promise<ChatConversation> {
    setCreating(true);
    try {
      const response = await createChatConversation(projectId);
      const newConversation = response.data;
      setConversations((current) => [newConversation, ...current]);
      setActiveConversation({ ...newConversation, messages: [] });
      return newConversation;
    } finally {
      setCreating(false);
    }
  }

  async function startNewConversation() {
    try {
      await createConversation();
      setQuestion("");
    } catch (unknownError) {
      showToast({
        title: "Création impossible",
        description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
        variant: "error",
      });
    }
  }

  async function submitQuestion(value = question) {
    const cleaned = value.trim();
    if (cleaned.length < 2 || sending || project?.status === "archived") return;
    setSending(true);
    setPendingQuestion(cleaned);
    setQuestion("");
    try {
      let conversation = activeConversation;
      if (!conversation) {
        const created = await createConversation();
        conversation = { ...created, messages: [] };
      }
      const controller = new AbortController();
      streamControllerRef.current = controller;
      setStreamedAnswer("");
      setStreamStatus("Recherche des preuves…");
      const streamed = await sendChatMessageStream(
        projectId,
        conversation.id,
        {
          question: cleaned,
          mode,
          top_k: 8,
          rerank,
        },
        {
          onStatus: (_stage, message) => setStreamStatus(message),
          onDelta: (text) => setStreamedAnswer((current) => current + text),
        },
        controller.signal,
      );
      const { user_message: userMessage, assistant_message: assistantMessage, conversation: updated } = streamed;
      setActiveConversation((current) => ({
        ...(current ?? { ...updated, messages: [] }),
        ...updated,
        messages: [...(current?.messages ?? []), userMessage, assistantMessage],
      }));
      setConversations((current) => [
        updated,
        ...current.filter((item) => item.id !== updated.id),
      ]);
    } catch (unknownError) {
      setQuestion(cleaned);
      if (unknownError instanceof DOMException && unknownError.name === "AbortError") {
        showToast({ title: "Affichage du flux arrêté", variant: "info" });
      } else {
        showToast({
          title: "Réponse impossible",
          description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
          variant: "error",
        });
      }
    } finally {
      streamControllerRef.current = null;
      setPendingQuestion(null);
      setStreamedAnswer("");
      setSending(false);
    }
  }

  function handleQuestionKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (canSend) void submitQuestion();
    }
  }

  async function archiveActiveConversation() {
    if (!activeConversation) return;
    setArchiving(true);
    try {
      await archiveChatConversation(projectId, activeConversation.id);
      const remaining = conversations.filter((item) => item.id !== activeConversation.id);
      setConversations(remaining);
      setActiveConversation(null);
      setArchiveOpen(false);
      if (remaining[0]) await loadConversation(remaining[0].id);
      showToast({ title: "Conversation archivée", variant: "success" });
    } catch (unknownError) {
      showToast({
        title: "Archivage impossible",
        description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
        variant: "error",
      });
    } finally {
      setArchiving(false);
    }
  }

  const messages = activeConversation?.messages ?? [];
  const lastGroundedCount = useMemo(
    () => messages.filter((message) => message.role === "assistant" && message.grounded).length,
    [messages],
  );

  if (loading) return <PageSkeleton />;
  if (error || !project) {
    return (
      <ErrorState
        title="Chat IA inaccessible"
        description={error ?? "Une erreur inattendue s’est produite."}
        action={<Button onClick={() => void load()}><Icon name="refresh" size={16} />Réessayer</Button>}
      />
    );
  }

  return (
    <div className="space-y-5">
      <ProjectHeader
        project={project}
        actions={
          <Button onClick={() => void startNewConversation()} loading={creating} disabled={project.status === "archived" || sending || conversationLoading}>
            <Icon name="plus" size={16} /> Nouvelle conversation
          </Button>
        }
      />

      {telemetry && telemetry.total_requests > 0 ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <MetricCard label="Appels LLM (7 j)" value={telemetry.total_requests} icon="sparkles" description={`${telemetry.failed_requests} échec(s)`} />
          <MetricCard label="Cache sémantique" value={`${Math.round(telemetry.cache_hit_rate_pct)}%`} icon="database" tone={telemetry.cache_hits ? "green" : "neutral"} description={`${telemetry.cache_hits} réponse(s) réutilisée(s)`} />
          <MetricCard label="Latence moyenne" value={telemetry.average_latency_ms === null || telemetry.average_latency_ms === undefined ? "—" : `${Math.round(telemetry.average_latency_ms)} ms`} icon="clock" tone="blue" description={`${telemetry.total_prompt_tokens + telemetry.total_completion_tokens} tokens suivis`} />
          <MetricCard label="Réparations de citations" value={telemetry.citation_repairs} icon="shield" tone={telemetry.citation_repairs ? "amber" : "neutral"} description={`${telemetry.fallback_uses} fallback(s) fournisseur`} />
        </div>
      ) : null}

      <div className="grid min-h-[680px] gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="flex min-h-0 flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-border px-4 py-4">
            <div>
              <h2 className="text-sm font-semibold text-foreground">Conversations</h2>
              <p className="mt-0.5 text-[10px] text-muted-foreground">{conversations.length} active(s)</p>
            </div>
            <Button variant="ghost" size="icon" onClick={() => void startNewConversation()} loading={creating} aria-label="Nouvelle conversation" disabled={project.status === "archived" || sending || conversationLoading}>
              <Icon name="plus" size={16} />
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {conversations.length === 0 ? (
              <EmptyState
                compact
                icon="chat"
                title="Aucune conversation"
                description="Créez une conversation pour interroger les documents du projet."
              />
            ) : (
              <div className="space-y-1">
                {conversations.map((conversation) => {
                  const active = conversation.id === activeId;
                  return (
                    <button
                      key={conversation.id}
                      type="button"
                      onClick={() => void loadConversation(conversation.id)}
                      disabled={sending || conversationLoading}
                      className={`w-full disabled:cursor-not-allowed disabled:opacity-60 rounded-xl border px-3 py-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30 ${
                        active
                          ? "border-primary/20 bg-primary-subtle"
                          : "border-transparent hover:border-border hover:bg-muted/60"
                      }`}
                    >
                      <div className="flex items-start gap-2.5">
                        <span className={`mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg ${active ? "bg-primary text-white" : "bg-muted text-muted-foreground"}`}>
                          <Icon name="chat" size={14} />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-xs font-semibold text-foreground">{conversation.title}</span>
                          <span className="mt-1 block text-[10px] text-muted-foreground">{formatRelativeDate(conversation.updated_at)}</span>
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </Card>

        <Card className="flex min-h-[680px] min-w-0 flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3 sm:px-5">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate text-sm font-semibold text-foreground">
                  {activeConversation?.title ?? "Assistant documentaire"}
                </h2>
                <Badge tone="blue" dot>RAG sécurisé</Badge>
              </div>
              <p className="mt-1 truncate text-[10px] text-muted-foreground" title={providerLabel}>
                {providerLabel} · KB v{activeConversation?.knowledge_base_version ?? project.knowledge_base_version}
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <Badge tone="green">{lastGroundedCount} réponse(s) sourcée(s)</Badge>
              <Button
                variant="ghost"
                size="icon"
                disabled={!activeConversation || sending || conversationLoading}
                onClick={() => setArchiveOpen(true)}
                aria-label="Archiver la conversation"
                title="Archiver la conversation"
              >
                <Icon name="archive" size={16} />
              </Button>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto bg-muted/[0.22] px-4 py-5 sm:px-6">
            {conversationLoading ? (
              <div className="space-y-5">
                <Skeleton className="ml-auto h-20 w-2/3 rounded-2xl" />
                <Skeleton className="h-44 w-5/6 rounded-2xl" />
              </div>
            ) : messages.length === 0 && !pendingQuestion ? (
              <div className="mx-auto flex h-full max-w-3xl flex-col items-center justify-center py-10 text-center">
                <div className="grid h-14 w-14 place-items-center rounded-2xl bg-primary text-white shadow-brand">
                  <Icon name="sparkles" size={25} />
                </div>
                <h3 className="mt-5 text-xl font-semibold tracking-tight text-foreground">Interrogez les preuves du projet</h3>
                <p className="mt-2 max-w-xl text-sm leading-6 text-muted-foreground">
                  Les réponses sont construites à partir des chunks actifs du projet. Chaque affirmation exploitable doit être reliée à un document, une version et une localisation.
                </p>
                <div className="mt-7 grid w-full gap-2 sm:grid-cols-2">
                  {suggestedQuestions.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => void submitQuestion(suggestion)}
                      disabled={sending || project.status === "archived"}
                      className="group flex items-start gap-3 rounded-xl border border-border bg-surface p-3.5 text-left transition hover:border-primary/25 hover:bg-primary-subtle disabled:opacity-50"
                    >
                      <Icon name="sparkles" size={16} className="mt-0.5 shrink-0 text-primary" />
                      <span className="text-xs font-medium leading-5 text-foreground">{suggestion}</span>
                      <Icon name="arrow-up-right" size={14} className="ml-auto mt-0.5 shrink-0 text-muted-foreground transition group-hover:text-primary" />
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="mx-auto max-w-4xl space-y-6">
                {messages.map((message) =>
                  message.role === "user" ? (
                    <UserMessageCard key={message.id} message={message} />
                  ) : (
                    <AssistantMessageCard key={message.id} message={message} />
                  ),
                )}
                {pendingQuestion ? <PendingUserMessageCard content={pendingQuestion} /> : null}
                {sending ? (
                  <div className="flex items-start gap-3" aria-live="polite">
                    <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-primary text-white">
                      <Icon name="sparkles" size={17} />
                    </div>
                    <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-3 text-xs text-muted-foreground shadow-card">
                      <div className="flex items-center justify-between gap-3">
                        <span className="flex items-center gap-2">
                          <span className="h-2 w-2 animate-pulse rounded-full bg-primary" />
                          {streamStatus}
                        </span>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => streamControllerRef.current?.abort()}
                        >
                          Arrêter l’affichage
                        </Button>
                      </div>
                      {streamedAnswer ? (
                        <p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-foreground">{streamedAnswer}</p>
                      ) : null}
                    </div>
                  </div>
                ) : null}
                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          <div className="border-t border-border bg-surface p-3 sm:p-4">
            {project.status === "archived" ? (
              <div className="mb-3 flex items-center gap-2 rounded-xl border border-warning/20 bg-warning-subtle px-3 py-2 text-xs text-warning-strong">
                <Icon name="archive" size={15} /> Le projet archivé est consultable, mais aucune nouvelle question ne peut être envoyée.
              </div>
            ) : null}
            <div className="mx-auto max-w-4xl rounded-2xl border border-border bg-surface p-2 shadow-card focus-within:border-primary/30 focus-within:ring-4 focus-within:ring-primary/[0.06]">
              <Textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={handleQuestionKeyDown}
                placeholder="Posez une question précise sur les documents du projet…"
                className="min-h-20 resize-none border-0 px-2 py-2 shadow-none hover:border-0 focus:border-0 focus:ring-0"
                maxLength={4000}
                disabled={project.status === "archived" || sending}
                aria-label="Question à Quality Copilot"
              />
              <div className="flex flex-col gap-2 border-t border-border px-1 pt-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex flex-wrap items-center gap-2">
                  <Select
                    value={mode}
                    onChange={(event) => setMode(event.target.value as RetrievalMode)}
                    className="h-8 w-auto min-w-32 rounded-lg py-0 text-xs"
                    aria-label="Mode de recherche"
                    disabled={sending}
                  >
                    <option value="hybrid">Recherche hybride</option>
                    <option value="vector">Sémantique</option>
                    <option value="lexical">Lexicale</option>
                  </Select>
                  <label className="flex h-8 cursor-pointer items-center gap-2 rounded-lg border border-border px-2.5 text-[11px] font-medium text-muted-foreground">
                    <input
                      type="checkbox"
                      checked={rerank}
                      onChange={(event) => setRerank(event.target.checked)}
                      disabled={sending}
                      className="h-3.5 w-3.5 rounded border-border text-primary focus:ring-primary/30"
                    />
                    Reranking
                  </label>
                </div>
                <div className="flex items-center justify-between gap-3 sm:justify-end">
                  <span className="text-[10px] text-muted-foreground">Entrée pour envoyer · Maj+Entrée pour une ligne</span>
                  <Button onClick={() => void submitQuestion()} loading={sending} disabled={!canSend}>
                    <Icon name="send" size={15} /> Envoyer
                  </Button>
                </div>
              </div>
            </div>
            <p className="mx-auto mt-2 max-w-4xl text-center text-[10px] leading-4 text-muted-foreground">
              Quality Copilot peut refuser de répondre lorsqu’aucune preuve documentaire suffisante n’est disponible.
            </p>
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={archiveOpen}
        onClose={() => setArchiveOpen(false)}
        onConfirm={archiveActiveConversation}
        title="Archiver cette conversation ?"
        description="Elle disparaîtra de la liste active, mais restera conservée dans la base pour l’audit."
        confirmLabel="Archiver"
        loading={archiving}
        details={<p>Les messages et leurs citations seront conservés. Aucune nouvelle question ne pourra être ajoutée.</p>}
      />
    </div>
  );
}
