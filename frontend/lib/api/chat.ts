import {
  API_BASE_URL,
  ApiError,
  apiRequest,
  apiVoid,
  queryString,
  type ResponseEnvelope,
} from "@/lib/api/client";
import { getAccessToken } from "@/lib/auth/token-storage";
import type {
  ChatAttachment,
  ChatConversation,
  ChatConversationDetail,
  ChatMessageInput,
  ChatMessagePairResponse,
  ChatStreamCallbacks,
  LLMChatTelemetry,
} from "@/types/domain";

export function listChatConversations(
  projectId: string,
  params: { page?: number; pageSize?: number; includeArchived?: boolean } = {},
): Promise<ResponseEnvelope<ChatConversation[]>> {
  return apiRequest<ChatConversation[]>(
    `/projects/${projectId}/chat/conversations${queryString({
      page: params.page ?? 1,
      page_size: params.pageSize ?? 50,
      include_archived: params.includeArchived ?? false,
    })}`,
  );
}

export function createChatConversation(
  projectId: string,
  title?: string,
): Promise<ResponseEnvelope<ChatConversation>> {
  return apiRequest<ChatConversation>(`/projects/${projectId}/chat/conversations`, {
    method: "POST",
    body: JSON.stringify(title ? { title } : {}),
  });
}

export function getChatConversation(
  projectId: string,
  conversationId: string,
): Promise<ResponseEnvelope<ChatConversationDetail>> {
  return apiRequest<ChatConversationDetail>(
    `/projects/${projectId}/chat/conversations/${conversationId}`,
  );
}

export function sendChatMessage(
  projectId: string,
  conversationId: string,
  input: ChatMessageInput,
): Promise<ResponseEnvelope<ChatMessagePairResponse>> {
  return apiRequest<ChatMessagePairResponse>(
    `/projects/${projectId}/chat/conversations/${conversationId}/messages`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export async function sendChatMessageStream(
  projectId: string,
  conversationId: string,
  input: ChatMessageInput,
  callbacks: ChatStreamCallbacks = {},
  signal?: AbortSignal,
): Promise<ChatMessagePairResponse> {
  const token = getAccessToken();
  let response: Response;
  try {
    response = await fetch(
      `${API_BASE_URL}/projects/${projectId}/chat/conversations/${conversationId}/messages/stream`,
      {
        method: "POST",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(input),
        cache: "no-store",
        signal,
      },
    );
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("Impossible de joindre l’API FastAPI.", 0, "NETWORK_ERROR");
  }

  if (!response.ok) {
    let message = "La requête de chat n’a pas pu être traitée.";
    let code = "CHAT_STREAM_FAILED";
    try {
      const body = (await response.json()) as {
        error?: { message?: string; code?: string };
      };
      message = body.error?.message ?? message;
      code = body.error?.code ?? code;
    } catch {
      // Keep the safe fallback message.
    }
    throw new ApiError(message, response.status, code);
  }

  if (!response.body) {
    throw new ApiError("Le flux de réponse est indisponible.", 502, "CHAT_STREAM_EMPTY");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let complete: ChatMessagePairResponse | null = null;

  function processFrame(frame: string) {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of frame.split(/\r?\n/)) {
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (dataLines.length === 0) return;
    const payload = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;

    if (eventName === "status") {
      const stage = payload.stage;
      const message = payload.message;
      if (
        (stage === "retrieval" || stage === "generation") &&
        typeof message === "string"
      ) {
        callbacks.onStatus?.(stage, message);
      }
      return;
    }
    if (eventName === "delta") {
      if (typeof payload.text === "string") callbacks.onDelta?.(payload.text);
      return;
    }
    if (eventName === "error") {
      const code =
        typeof payload.code === "string" ? payload.code : "CHAT_STREAM_FAILED";
      const rateLimited = new Set([
        "CHAT_QUOTA_EXCEEDED",
        "LLM_PROVIDER_RATE_LIMITED",
        "EMBEDDING_PROVIDER_RATE_LIMITED",
        "RERANKER_PROVIDER_RATE_LIMITED",
      ]).has(code);
      const unavailable = new Set([
        "LLM_PROVIDER_NOT_CONFIGURED",
        "LLM_PROVIDER_AUTHENTICATION_FAILED",
        "LLM_PROVIDER_UNAVAILABLE",
        "EMBEDDING_PROVIDER_NOT_CONFIGURED",
        "EMBEDDING_PROVIDER_AUTHENTICATION_FAILED",
        "EMBEDDING_PROVIDER_UNAVAILABLE",
        "RERANKER_PROVIDER_NOT_CONFIGURED",
        "RERANKER_PROVIDER_AUTHENTICATION_FAILED",
        "RERANKER_PROVIDER_UNAVAILABLE",
      ]).has(code);
      const status = rateLimited ? 429 : unavailable ? 503 : 502;
      throw new ApiError(
        typeof payload.message === "string"
          ? payload.message
          : "Le flux de chat a échoué.",
        status,
        code,
        payload,
      );
    }
    if (eventName === "complete") {
      complete = payload as unknown as ChatMessagePairResponse;
    }
  }

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const frames = buffer.split(/\r?\n\r?\n/);
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      if (frame.trim()) processFrame(frame);
    }
    if (done) break;
  }
  if (buffer.trim()) processFrame(buffer);

  if (!complete) {
    throw new ApiError(
      "Le flux s’est terminé sans réponse complète.",
      502,
      "CHAT_STREAM_INCOMPLETE",
    );
  }
  return complete;
}

export function getChatTelemetry(
  projectId: string,
  days = 7,
): Promise<ResponseEnvelope<LLMChatTelemetry>> {
  return apiRequest<LLMChatTelemetry>(
    `/projects/${projectId}/chat/telemetry${queryString({ days })}`,
  );
}

export function archiveChatConversation(
  projectId: string,
  conversationId: string,
): Promise<void> {
  return apiVoid(`/projects/${projectId}/chat/conversations/${conversationId}`, {
    method: "DELETE",
  });
}


export function listChatAttachments(
  projectId: string,
  conversationId: string,
): Promise<ResponseEnvelope<ChatAttachment[]>> {
  return apiRequest<ChatAttachment[]>(
    `/projects/${projectId}/chat/conversations/${conversationId}/attachments`,
  );
}

export function uploadChatAttachment(
  projectId: string,
  conversationId: string,
  file: File,
): Promise<ResponseEnvelope<ChatAttachment>> {
  const body = new FormData();
  body.append("file", file);
  return apiRequest<ChatAttachment>(
    `/projects/${projectId}/chat/conversations/${conversationId}/attachments`,
    { method: "POST", body },
  );
}

export function deleteChatAttachment(
  projectId: string,
  conversationId: string,
  attachmentId: string,
): Promise<void> {
  return apiVoid(
    `/projects/${projectId}/chat/conversations/${conversationId}/attachments/${attachmentId}`,
    { method: "DELETE" },
  );
}

export async function downloadChatMessageExport(
  projectId: string,
  messageId: string,
  format: "docx" | "pdf",
): Promise<void> {
  const token = getAccessToken();
  const response = await fetch(
    `${API_BASE_URL}/projects/${projectId}/chat/messages/${messageId}/export?format=${format}`,
    {
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new ApiError("L’export de la réponse a échoué.", response.status, "CHAT_EXPORT_FAILED");
  }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1] ?? `analyse-chat.${format}`;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
