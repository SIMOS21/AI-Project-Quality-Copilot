import { apiRequest, apiVoid, queryString, type ResponseEnvelope } from "@/lib/api/client";
import type {
  ChatConversation,
  ChatConversationDetail,
  ChatMessageInput,
  ChatMessagePairResponse,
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

export function archiveChatConversation(
  projectId: string,
  conversationId: string,
): Promise<void> {
  return apiVoid(`/projects/${projectId}/chat/conversations/${conversationId}`, {
    method: "DELETE",
  });
}
