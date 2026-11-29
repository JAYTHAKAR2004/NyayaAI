import { apiClient } from "./api";
import {
  ApiResult,
  ChatMessageItem,
  ConstitutionAnswer,
  ConversationSummary,
} from "@/types";

export interface AskConstitutionPayload {
  conversationId?: string;
  question: string;
  language?: "en" | "hi" | "gu";
}

export interface AskConstitutionResponse {
  conversationId: string;
  message: ChatMessageItem;
  answer: ConstitutionAnswer;
}

export const constitutionService = {
  askQuestion: (
    payload: AskConstitutionPayload
  ): Promise<ApiResult<AskConstitutionResponse>> =>
    apiClient.post<AskConstitutionResponse>("/constitution/ask", payload),

  searchArticles: (
    query: string
  ): Promise<ApiResult<{ articleNumber: string; title: string }[]>> =>
    apiClient.get(
      `/constitution/search?q=${encodeURIComponent(query)}`
    ),

  listConversations: (): Promise<ApiResult<ConversationSummary[]>> =>
    apiClient.get<ConversationSummary[]>("/constitution/conversations"),
};

