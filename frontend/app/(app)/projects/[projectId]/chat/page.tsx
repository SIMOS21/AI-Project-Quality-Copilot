"use client";

import { useParams, useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from "react";
import {
  ChatAttachmentChip,
  MessageAttachmentList,
} from "@/components/chat/chat-attachment";
import { ProjectHeader } from "@/components/projects/project-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState, ErrorState } from "@/components/ui/empty-state";
import { Select, Textarea } from "@/components/ui/form";
import { Icon } from "@/components/ui/icon";
import { MarkdownContent } from "@/components/ui/markdown-content";
import { MetricCard } from "@/components/ui/metric-card";
import { PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import {
  archiveChatConversation,
  createChatConversation,
  deleteChatAttachment,
  downloadChatMessageExport,
  getChatConversation,
  getChatTelemetry,
  listChatConversations,
  sendChatMessageStream,
  uploadChatAttachment,
} from "@/lib/api/chat";
import { ApiError } from "@/lib/api/client";
import { aiProviderErrorMessage } from "@/lib/ai-provider-errors";
import { getProject } from "@/lib/api/projects";
import { secureUploadError } from "@/lib/file-upload-errors";
import { formatRelativeDate } from "@/lib/formatters";
import type {
  ChatAnswerMode,
  ChatResponseDepth,
  ChatAttachment,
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

const CHAT_ALLOWED_EXTENSIONS = new Set(["pdf", "docx", "xlsx", "txt"]);
const CHAT_MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024;
const CHAT_MAX_FILES_PER_MESSAGE = 5;
const CHAT_MAX_FILES_PER_CONVERSATION = 20;

function chatAttachmentError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return error instanceof Error ? error.message : "Le fichier n’a pas pu être ajouté.";
  }
  const messages: Record<string, string> = {
    FILE_TOO_LARGE: "Le fichier dépasse la limite de 10 Mo du Chat IA.",
    UNSUPPORTED_FILE_TYPE: "Format refusé. Utilisez PDF, DOCX, XLSX ou TXT.",
    FILE_SIGNATURE_MISMATCH: "L’extension du fichier ne correspond pas à son contenu réel.",
    INVALID_OFFICE_ARCHIVE: "Le document Office est invalide ou endommagé.",
    UNSAFE_ACTIVE_CONTENT: "Le fichier contient du contenu actif dangereux et a été refusé.",
    UNSAFE_EMBEDDED_FILE: "Le fichier contient un programme ou script intégré et a été refusé.",
    MALWARE_DETECTED: "Le fichier a été identifié comme malveillant et n’a pas été conservé.",
    SECURITY_SCANNER_UNAVAILABLE: "Le scanner obligatoire est indisponible. Le fichier n’a pas été accepté.",
    CHAT_ATTACHMENT_LIMIT_EXCEEDED: "La conversation a atteint sa limite de fichiers.",
    CHAT_ATTACHMENT_INVALID:
      "Un ou plusieurs fichiers sélectionnés ne sont plus disponibles ou pas encore prêts.",
    CHAT_ATTACHMENT_PROCESSING_FAILED: "Le fichier n’a pas pu être lu en toute sécurité.",
    CHAT_ATTACHMENT_IN_USE: "Ce fichier est déjà lié à un message et doit rester dans l’historique d’audit.",
    CHAT_QUOTA_EXCEEDED:
      "Quota Chat atteint pour cette période. Réessayez après le délai indiqué ou contactez un administrateur.",
  };
  const attachmentMessage = messages[error.code];
  if (attachmentMessage) return attachmentMessage;
  if (error.code.includes("_PROVIDER_")) {
    return aiProviderErrorMessage(error, "La requête Chat n’a pas pu être traitée.");
  }
  return secureUploadError(error, "La requête Chat n’a pas pu être traitée.");
}

function sourceLocation(citation: ChatCitation): string {
  if (citation.page_number !== null && citation.page_number !== undefined) {
    return `Page ${citation.page_number}`;
  }
  if (citation.sheet_name) return `Feuille ${citation.sheet_name}`;
  if (citation.section_title) return citation.section_title;
  return `Chunk ${citation.chunk_index + 1}`;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function AssistantMessageCard({
  message,
  projectId,
}: {
  message: ChatMessage;
  projectId: string;
}) {
  const { showToast } = useToast();
  const router = useRouter();
  const [expanded, setExpanded] = useState(message.content.length <= 2200);
  const retrievalMetadata = message.retrieval_metadata ?? {};
  const documentsCovered = stringList(retrievalMetadata.documents_covered);
  const yearsCovered = stringList(retrievalMetadata.years_covered);
  const analysisQueries = Array.isArray(retrievalMetadata.analysis_queries)
    ? retrievalMetadata.analysis_queries.length
    : 0;
  const coverageGaps = stringList(retrievalMetadata.coverage_gaps);
  const retrievalEvidenceCount = Number(retrievalMetadata.retrieval_evidence_count ?? 0);
  const deterministicFallback =
    retrievalMetadata.grounding_failure_reason === "deterministic_grounded_fallback";
  const selectedEvidenceCount = Number(retrievalMetadata.selected_evidence_count ?? 0);
  const responseDepth = String(retrievalMetadata.response_depth ?? "standard");
  const providerCalls = Number(message.usage_metadata?.provider_call_count ?? 0);
  const latencyMs = Number(message.usage_metadata?.latency_ms ?? 0);
  const responsePath = String(message.usage_metadata?.response_path ?? "provider");
  const deterministicFinance = responsePath === "deterministic_financial_timeline";
  const compactContent = useMemo(() => {
    if (message.content.length <= 2200) return message.content;
    const sectionBreak = message.content.indexOf("\n## ", 300);
    const limit = sectionBreak > 300 ? sectionBreak : 1400;
    return `${message.content.slice(0, limit).trim()}\n\n…`;
  }, [message.content]);

  function showCitation(rank: number) {
    const element = document.getElementById(`citation-${message.id}-${rank}`);
    if (element instanceof HTMLDetailsElement) element.open = true;
    element?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function exportAnswer(format: "docx" | "pdf") {
    try {
      await downloadChatMessageExport(projectId, message.id, format);
      showToast({ title: `Export ${format.toUpperCase()} prêt`, variant: "success" });
    } catch (error) {
      showToast({
        title: "Export impossible",
        description: error instanceof Error ? error.message : "Une erreur est survenue.",
        variant: "error",
      });
    }
  }

  function createAgentMission() {
    const sources = message.citations
      .slice(0, 8)
      .map((citation) => `${citation.filename} — ${sourceLocation(citation)}`)
      .join(" ; ");
    const objective = [
      "Valide et approfondis l’analyse issue du Chat IA ci-dessous.",
      "Transforme-la en constats vérifiables et en actions pilotables.",
      "Pour chaque constat, indique l’écart, la cause probable, l’impact, la priorité, le responsable recommandé, l’échéance et la preuve de clôture.",
      "N’exécute aucune modification automatique.",
      "",
      `Analyse initiale : ${message.content.slice(0, 1100)}`,
      `Sources prioritaires : ${sources}`,
    ].join("\n");
    window.sessionStorage.setItem(`aqc_agent_mission_${projectId}`, objective.slice(0, 4000));
    router.push(`/projects/${projectId}/agents#agent-mission`);
  }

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
              {message.usage_metadata?.cache_hit === true ? <Badge tone="blue">Cache de réponse</Badge> : null}
              {message.usage_metadata?.citation_repaired === true ? <Badge tone="green">Citations vérifiées</Badge> : null}
              {message.usage_metadata?.fallback_used === true ? <Badge tone="neutral">Fallback LLM</Badge> : null}
              {deterministicFallback ? <Badge tone="blue">Synthèse de preuves</Badge> : null}
              {deterministicFinance ? <Badge tone="green">Données financières vérifiées</Badge> : null}
            </div>
            <div className="flex flex-wrap items-center gap-1">
              <Button variant="ghost" size="sm" onClick={() => void copyAnswer()}>
                <Icon name="copy" size={14} /> Copier
              </Button>
              <Button variant="ghost" size="sm" onClick={() => void exportAnswer("docx")}>
                <Icon name="download" size={14} /> Word
              </Button>
              <Button variant="ghost" size="sm" onClick={() => void exportAnswer("pdf")}>
                <Icon name="download" size={14} /> PDF
              </Button>
              <Button variant="outline" size="sm" onClick={createAgentMission}>
                <Icon name="sparkles" size={14} /> Créer une mission
              </Button>
            </div>
          </div>
          <MarkdownContent
            content={expanded ? message.content : compactContent}
            className="text-foreground"
            onCitationClick={showCitation}
          />
          {message.content.length > 2200 ? (
            <Button
              variant="ghost"
              size="sm"
              className="mt-3"
              onClick={() => setExpanded((current) => !current)}
            >
              <Icon name="chevron-down" size={14} className={expanded ? "rotate-180" : ""} />
              {expanded ? "Réduire l’analyse" : "Afficher l’analyse complète"}
            </Button>
          ) : null}

          {retrievalMetadata.professional_retrieval === true ? (
            <div className="mt-4 flex flex-wrap gap-2 rounded-xl border border-primary/10 bg-primary-subtle/40 p-3 text-[11px] text-muted-foreground">
              <span className="font-semibold text-foreground">Couverture de preuve</span>
              <span>{documentsCovered.length} document(s)</span>
              {retrievalEvidenceCount > 0 ? <span>{retrievalEvidenceCount} preuve(s) retenue(s)</span> : null}
              {yearsCovered.length > 0 ? <span>Périodes : {yearsCovered.join(" · ")}</span> : null}
              {analysisQueries > 0 ? <span>{analysisQueries} axe(s) analysé(s)</span> : null}
              {coverageGaps.length > 0 ? (
                <span className="text-warning-strong">
                  Sans preuve : {coverageGaps.join(" · ")}
                </span>
              ) : null}
            </div>
          ) : null}

          <div className="mt-4 grid gap-2 rounded-xl border border-border bg-muted/35 p-3 text-[10px] text-muted-foreground sm:grid-cols-4">
            <span><b className="text-foreground">Profil</b><br />{responseDepth}</span>
            <span><b className="text-foreground">Preuves</b><br />{selectedEvidenceCount || message.citations.length} sélectionnée(s)</span>
            <span><b className="text-foreground">Appels IA</b><br />{providerCalls}</span>
            <span><b className="text-foreground">Génération</b><br />{deterministicFinance ? "instantanée" : latencyMs ? `${Math.round(latencyMs / 100) / 10} s` : "—"}</span>
          </div>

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
                    id={`citation-${message.id}-${citation.source_rank}`}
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
        <MessageAttachmentList attachments={message.attachments} />
        <p className="whitespace-pre-wrap">{message.content}</p>
        <p className="mt-1.5 text-right text-[9px] text-slate-400">{formatRelativeDate(message.created_at)}</p>
      </div>
    </article>
  );
}

function PendingUserMessageCard({
  content,
  attachments,
}: {
  content: string;
  attachments: ChatAttachment[];
}) {
  return (
    <article className="flex justify-end" aria-label="Votre question en cours d’envoi">
      <div className="max-w-[88%] rounded-2xl rounded-tr-md bg-sidebar px-4 py-3 text-sm leading-6 text-white shadow-sm opacity-80 sm:max-w-[76%]">
        <MessageAttachmentList attachments={attachments} />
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
  const fileInputRef = useRef<HTMLInputElement | null>(null);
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
  const [pendingAttachments, setPendingAttachments] = useState<ChatAttachment[]>([]);
  const [selectedAttachmentIds, setSelectedAttachmentIds] = useState<string[]>([]);
  const [uploadingFiles, setUploadingFiles] = useState<string[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [mode, setMode] = useState<RetrievalMode>("hybrid");
  const [answerMode, setAnswerMode] = useState<ChatAnswerMode>("analysis");
  const [responseDepth, setResponseDepth] = useState<ChatResponseDepth>("standard");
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
        setSelectedAttachmentIds([]);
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
  const selectedAttachments = useMemo(
    () =>
      (activeConversation?.attachments ?? []).filter((attachment) =>
        selectedAttachmentIds.includes(attachment.id),
      ),
    [activeConversation?.attachments, selectedAttachmentIds],
  );
  const canSend = Boolean(
    project &&
      project.status !== "archived" &&
      (question.trim().length >= 2 || selectedAttachments.length > 0) &&
      !sending &&
      !creating &&
      !archiving &&
      uploadingFiles.length === 0,
  );
  const providerLabel = activeConversation
    ? `${activeConversation.provider} · ${activeConversation.model}`
    : "Fournisseur configuré côté backend";

  async function createConversation(): Promise<ChatConversationDetail> {
    setCreating(true);
    try {
      const response = await createChatConversation(projectId);
      const newConversation = response.data;
      const detail: ChatConversationDetail = {
        ...newConversation,
        messages: [],
        attachments: [],
      };
      setConversations((current) => [newConversation, ...current]);
      setActiveConversation(detail);
      setSelectedAttachmentIds([]);
      return detail;
    } finally {
      setCreating(false);
    }
  }

  async function startNewConversation() {
    try {
      await createConversation();
      setQuestion("");
      setSelectedAttachmentIds([]);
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
    const attachmentsForMessage = selectedAttachments;
    if (
      (cleaned.length < 2 && attachmentsForMessage.length === 0) ||
      sending ||
      project?.status === "archived"
    ) return;
    const displayQuestion =
      cleaned || "Analyser les fichiers joints et identifier les points importants.";
    setSending(true);
    setPendingQuestion(displayQuestion);
    setPendingAttachments(attachmentsForMessage);
    setQuestion("");
    try {
      let conversation = activeConversation;
      if (!conversation) {
        const created = await createConversation();
        conversation = created;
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
          attachment_ids: attachmentsForMessage.map((attachment) => attachment.id),
          mode,
          answer_mode: answerMode,
          response_depth: responseDepth,
          top_k: responseDepth === "fast" ? 6 : responseDepth === "deep" ? 14 : 8,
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
        attachments: current?.attachments ?? conversation.attachments,
      }));
      setSelectedAttachmentIds([]);
      setConversations((current) => [
        updated,
        ...current.filter((item) => item.id !== updated.id),
      ]);
    } catch (unknownError) {
      if (cleaned) setQuestion(cleaned);
      if (unknownError instanceof DOMException && unknownError.name === "AbortError") {
        showToast({ title: "Affichage du flux arrêté", variant: "info" });
      } else {
        showToast({
          title: "Réponse impossible",
          description: chatAttachmentError(unknownError),
          variant: "error",
        });
      }
    } finally {
      streamControllerRef.current = null;
      setPendingQuestion(null);
      setPendingAttachments([]);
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

  function toggleAttachment(attachmentId: string) {
    setSelectedAttachmentIds((current) => {
      if (current.includes(attachmentId)) {
        return current.filter((value) => value !== attachmentId);
      }
      if (current.length >= CHAT_MAX_FILES_PER_MESSAGE) {
        showToast({
          title: "Limite atteinte",
          description: `Sélectionnez au maximum ${CHAT_MAX_FILES_PER_MESSAGE} fichiers par message.`,
          variant: "info",
        });
        return current;
      }
      return [...current, attachmentId];
    });
  }

  async function addFiles(files: File[]) {
    if (
      files.length === 0 ||
      project?.status === "archived" ||
      sending ||
      creating ||
      uploadingFiles.length > 0
    ) return;
    const validFiles: File[] = [];
    for (const file of files) {
      const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
      if (!CHAT_ALLOWED_EXTENSIONS.has(extension)) {
        showToast({
          title: `Format refusé : ${file.name}`,
          description: "Formats autorisés : PDF, DOCX, XLSX et TXT.",
          variant: "error",
        });
        continue;
      }
      if (file.size <= 0 || file.size > CHAT_MAX_FILE_SIZE_BYTES) {
        showToast({
          title: `Fichier refusé : ${file.name}`,
          description: "Le fichier doit être non vide et ne pas dépasser 10 Mo.",
          variant: "error",
        });
        continue;
      }
      validFiles.push(file);
    }
    if (validFiles.length === 0) return;

    let conversation = activeConversation;
    try {
      if (!conversation) conversation = await createConversation();
      const knownAttachmentIds = new Set(
        conversation.attachments.map((attachment) => attachment.id),
      );
      for (const file of validFiles) {
        if (knownAttachmentIds.size >= CHAT_MAX_FILES_PER_CONVERSATION) {
          showToast({
            title: "Espace fichiers complet",
            description: `Une conversation accepte au maximum ${CHAT_MAX_FILES_PER_CONVERSATION} fichiers.`,
            variant: "error",
          });
          break;
        }
        setUploadingFiles((current) => [...current, file.name]);
        try {
          const response = await uploadChatAttachment(projectId, conversation.id, file);
          const attachment = response.data;
          setActiveConversation((current) => {
            if (!current || current.id !== conversation?.id) return current;
            const exists = current.attachments.some((item) => item.id === attachment.id);
            return {
              ...current,
              attachments: exists
                ? current.attachments.map((item) =>
                    item.id === attachment.id ? attachment : item,
                  )
                : [...current.attachments, attachment],
            };
          });
          setSelectedAttachmentIds((current) =>
            current.includes(attachment.id) || current.length >= CHAT_MAX_FILES_PER_MESSAGE
              ? current
              : [...current, attachment.id],
          );
          knownAttachmentIds.add(attachment.id);
          showToast({
            title: "Fichier prêt pour le Chat IA",
            description: `${attachment.filename} a été vérifié, lu et indexé.`,
            variant: attachment.security_status === "safe" ? "success" : "info",
          });
        } catch (unknownError) {
          showToast({
            title: `Import refusé : ${file.name}`,
            description: chatAttachmentError(unknownError),
            variant: "error",
          });
        } finally {
          setUploadingFiles((current) => {
            const index = current.indexOf(file.name);
            return index < 0
              ? current
              : [...current.slice(0, index), ...current.slice(index + 1)];
          });
        }
      }
    } catch (unknownError) {
      showToast({
        title: "Ajout impossible",
        description: chatAttachmentError(unknownError),
        variant: "error",
      });
    }
  }

  function handleFileInput(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    void addFiles(files);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    void addFiles(Array.from(event.dataTransfer.files));
  }

  async function removeAttachment(attachment: ChatAttachment) {
    if (!activeConversation || sending) return;
    try {
      await deleteChatAttachment(projectId, activeConversation.id, attachment.id);
      setActiveConversation((current) =>
        current
          ? {
              ...current,
              attachments: current.attachments.filter((item) => item.id !== attachment.id),
            }
          : current,
      );
      setSelectedAttachmentIds((current) =>
        current.filter((value) => value !== attachment.id),
      );
      showToast({ title: "Fichier retiré de la conversation", variant: "success" });
    } catch (unknownError) {
      showToast({
        title: "Suppression impossible",
        description: chatAttachmentError(unknownError),
        variant: "error",
      });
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
      setSelectedAttachmentIds([]);
      setArchiveOpen(false);
      if (remaining[0]) await loadConversation(remaining[0].id);
      showToast({ title: "Conversation archivée", variant: "success" });
    } catch (unknownError) {
      showToast({
        title: "Suppression impossible",
        description: unknownError instanceof Error ? unknownError.message : "Une erreur est survenue.",
        variant: "error",
      });
    } finally {
      setArchiving(false);
    }
  }

  const messages = useMemo(
    () => activeConversation?.messages ?? [],
    [activeConversation?.messages],
  );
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
          <MetricCard label="Cache de réponses" value={`${Math.round(telemetry.cache_hit_rate_pct)}%`} icon="database" tone={telemetry.cache_hits ? "green" : "neutral"} description={`${telemetry.cache_hits} réponse(s) similaire(s) réutilisée(s)`} />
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
                aria-label="Supprimer la conversation"
                title="Supprimer la conversation"
              >
                <Icon name="trash" size={16} />
              </Button>
            </div>
          </div>

          {(activeConversation?.attachments.length ?? 0) > 0 || uploadingFiles.length > 0 ? (
            <section className="border-b border-border bg-muted/[0.22] px-4 py-3 sm:px-5" aria-label="Fichiers de la conversation">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-[11px] font-semibold text-foreground">Espace fichiers de la conversation</p>
                  <p className="mt-0.5 text-[9px] text-muted-foreground">
                    Sélectionnez jusqu’à {CHAT_MAX_FILES_PER_MESSAGE} fichiers à joindre au prochain message.
                  </p>
                </div>
                <Badge tone="green" dot>Vérification avant acceptation</Badge>
              </div>
              <div className="flex gap-2 overflow-x-auto pb-1">
                {(activeConversation?.attachments ?? []).map((attachment) => (
                  <div key={attachment.id} className="w-64 shrink-0">
                    <ChatAttachmentChip
                      attachment={attachment}
                      selected={selectedAttachmentIds.includes(attachment.id)}
                      disabled={sending || uploadingFiles.length > 0}
                      onSelect={() => toggleAttachment(attachment.id)}
                      onRemove={() => void removeAttachment(attachment)}
                      compact
                    />
                  </div>
                ))}
                {uploadingFiles.map((filename, index) => (
                  <div
                    key={`${filename}-${index}`}
                    className="flex w-64 shrink-0 items-center gap-2 rounded-xl border border-primary/20 bg-primary-subtle px-3 py-2"
                    aria-live="polite"
                  >
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-surface text-primary">
                      <Icon name="shield" size={15} />
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-[11px] font-semibold text-foreground">{filename}</span>
                      <span className="mt-0.5 flex items-center gap-1.5 text-[9px] text-muted-foreground">
                        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-primary" />
                        Quarantaine, lecture et contrôle…
                      </span>
                    </span>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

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
                  Les réponses sont construites à partir des chunks actifs du projet et des fichiers que vous joignez à cette conversation. Chaque fichier est contrôlé et lu côté serveur avant d’être accepté.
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
                    <AssistantMessageCard key={message.id} message={message} projectId={projectId} />
                  ),
                )}
                {pendingQuestion ? (
                  <PendingUserMessageCard content={pendingQuestion} attachments={pendingAttachments} />
                ) : null}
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
            <div
              className={`relative mx-auto max-w-4xl rounded-2xl border bg-surface p-2 shadow-card transition focus-within:border-primary/30 focus-within:ring-4 focus-within:ring-primary/[0.06] ${
                dragActive ? "border-primary bg-primary-subtle/30 ring-4 ring-primary/[0.08]" : "border-border"
              }`}
              onDragEnter={(event) => {
                event.preventDefault();
                if (
                  project.status !== "archived" &&
                  !sending &&
                  !creating &&
                  uploadingFiles.length === 0
                ) setDragActive(true);
              }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={(event) => {
                event.preventDefault();
                if (event.currentTarget === event.target) setDragActive(false);
              }}
              onDrop={handleDrop}
            >
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".pdf,.docx,.xlsx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/plain"
                className="sr-only"
                onChange={handleFileInput}
                disabled={
                  project.status === "archived" ||
                  sending ||
                  creating ||
                  uploadingFiles.length > 0
                }
                aria-label="Ajouter des fichiers vérifiés à la conversation"
              />

              {selectedAttachments.length > 0 ? (
                <div className="mb-2 border-b border-border px-1 pb-2">
                  <p className="mb-2 text-[9px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                    Fichiers joints au prochain message
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {selectedAttachments.map((attachment) => (
                      <div key={attachment.id} className="w-full sm:w-64">
                        <ChatAttachmentChip
                          attachment={attachment}
                          selected
                          disabled={sending}
                          onSelect={() => toggleAttachment(attachment.id)}
                          compact
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {dragActive ? (
                <div className="pointer-events-none absolute inset-2 z-10 grid place-items-center rounded-xl border-2 border-dashed border-primary bg-surface/95 text-center">
                  <div>
                    <Icon name="shield" size={24} className="mx-auto text-primary" />
                    <p className="mt-2 text-sm font-semibold text-foreground">Déposez les fichiers pour les vérifier</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">Ils seront lus en quarantaine avant leur acceptation.</p>
                  </div>
                </div>
              ) : null}

              <Textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={handleQuestionKeyDown}
                placeholder={
                  selectedAttachments.length > 0
                    ? "Posez une question sur les fichiers joints, ou envoyez-les directement…"
                    : "Posez une question précise sur les documents du projet…"
                }
                className="min-h-20 resize-none border-0 px-2 py-2 shadow-none hover:border-0 focus:border-0 focus:ring-0"
                maxLength={4000}
                disabled={project.status === "archived" || sending || uploadingFiles.length > 0}
                aria-label="Question à Quality Copilot"
              />
              <div className="flex flex-col gap-2 border-t border-border px-1 pt-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={
                      project.status === "archived" ||
                      sending ||
                      creating ||
                      uploadingFiles.length > 0
                    }
                    aria-label="Ajouter un fichier à la conversation"
                    title="Ajouter un fichier vérifié"
                  >
                    <Icon name="paperclip" size={16} />
                  </Button>
                  <Select
                    value={answerMode}
                    onChange={(event) => setAnswerMode(event.target.value as ChatAnswerMode)}
                    className="h-8 w-auto min-w-40 rounded-lg py-0 text-xs"
                    aria-label="Type de réponse"
                    disabled={sending || uploadingFiles.length > 0}
                  >
                    <option value="direct">Réponse directe</option>
                    <option value="analysis">Analyse structurée</option>
                    <option value="comparison">Comparaison temporelle</option>
                    <option value="decision">Décisions et plan d’action</option>
                  </Select>
                  <Select
                    value={responseDepth}
                    onChange={(event) => setResponseDepth(event.target.value as ChatResponseDepth)}
                    className="h-8 w-auto min-w-32 rounded-lg py-0 text-xs"
                    aria-label="Profondeur de réponse"
                    disabled={sending || uploadingFiles.length > 0}
                  >
                    <option value="fast">Rapide</option>
                    <option value="standard">Standard</option>
                    <option value="deep">Approfondie</option>
                  </Select>
                  <Select
                    value={mode}
                    onChange={(event) => setMode(event.target.value as RetrievalMode)}
                    className="h-8 w-auto min-w-32 rounded-lg py-0 text-xs"
                    aria-label="Mode de recherche"
                    disabled={sending || uploadingFiles.length > 0}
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
                      disabled={sending || uploadingFiles.length > 0}
                      className="h-3.5 w-3.5 rounded border-border text-primary focus:ring-primary/30"
                    />
                    Reranking
                  </label>
                </div>
                <div className="flex items-center justify-between gap-3 sm:justify-end">
                  <span className="text-[10px] text-muted-foreground">
                    {uploadingFiles.length > 0
                      ? `Contrôle de ${uploadingFiles.length} fichier(s)…`
                      : "Entrée pour envoyer · Maj+Entrée pour une ligne"}
                  </span>
                  <Button onClick={() => void submitQuestion()} loading={sending} disabled={!canSend}>
                    <Icon name="send" size={15} /> Envoyer
                  </Button>
                </div>
              </div>
            </div>
            <p className="mx-auto mt-2 max-w-4xl text-center text-[10px] leading-4 text-muted-foreground">
              PDF, DOCX, XLSX ou TXT · 10 Mo max. Chaque fichier passe en quarantaine, puis sa signature, sa structure, son contenu actif et sa lisibilité sont contrôlés avant stockage.
            </p>
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={archiveOpen}
        onClose={() => setArchiveOpen(false)}
        onConfirm={archiveActiveConversation}
        title="Supprimer cette conversation ?"
        description="Elle disparaîtra de la liste active, mais restera conservée dans la base pour l’audit."
        confirmLabel="Supprimer"
        loading={archiving}
        details={<p>Les messages et leurs citations seront conservés. Aucune nouvelle question ne pourra être ajoutée.</p>}
      />
    </div>
  );
}
