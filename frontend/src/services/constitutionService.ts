import { apiClient } from "./api";
import {
  type ConstitutionAskResponseDto,
  type ConstitutionConversationDetailDto,
  type ConstitutionSearchResponseDto,
  type ConversationSummaryDto,
  formatTimestampLabel,
  mapConstitutionAskResponse,
  mapConstitutionSearchResponse,
  mapConversationMessage,
  mapConversationSummary,
} from "./mappers";
import type {
  ApiResult,
  ChatMessageItem,
  ConstitutionAnswer,
  ConstitutionSearchHit,
  ConversationSummary,
  SupportedLanguage,
} from "@/types";

export interface AskConstitutionPayload {
  conversationId?: string;
  question: string;
  language?: SupportedLanguage;
}

export interface AskConstitutionResponse {
  conversationId: string;
  message: ChatMessageItem;
  answer: ConstitutionAnswer;
}

export interface ConstitutionConversationDetail {
  id: string;
  title: string;
  language: SupportedLanguage;
  createdAt: string;
  updatedAt: string;
  messages: ChatMessageItem[];
}

export const constitutionService = {
  async askQuestion(
    payload: AskConstitutionPayload
  ): Promise<ApiResult<AskConstitutionResponse>> {
    const cleanQuestion = payload.question.trim();
    if (cleanQuestion.length < 2 || cleanQuestion.length > 4000) {
      return {
        ok: false,
        error: {
          status: 422,
          message:
            cleanQuestion.length < 2
              ? "Question must be at least 2 characters."
              : "Question must not exceed 4,000 characters.",
          isNetworkError: false,
          endpoint: "/constitution/ask",
        },
      };
    }

    const body = {
      question: cleanQuestion,
      language: payload.language ?? "en",
      ...(payload.conversationId ? { conversation_id: payload.conversationId } : {}),
    };
    const res = await apiClient.post<ConstitutionAskResponseDto>(
      "/constitution/ask",
      body
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapConstitutionAskResponse(res.data) };
  },

  async searchArticles(
    query: string,
    limit = 10
  ): Promise<ApiResult<ConstitutionSearchHit[]>> {
    const cleanQuery = query.trim();
    if (!cleanQuery) {
      return { ok: true, data: [] };
    }
    if (cleanQuery.length > 200) {
      return {
        ok: false,
        error: {
          status: 422,
          message: "Article search query must not exceed 200 characters.",
          isNetworkError: false,
          endpoint: "/constitution/search",
        },
      };
    }

    const safeLimit = Math.max(1, Math.min(25, Math.trunc(limit)));
    const res = await apiClient.get<ConstitutionSearchResponseDto>(
      `/constitution/search?q=${encodeURIComponent(cleanQuery)}&limit=${safeLimit}`
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapConstitutionSearchResponse(res.data) };
  },

  async listConversations(): Promise<ApiResult<ConversationSummary[]>> {
    const res = await apiClient.get<ConversationSummaryDto[]>(
      "/constitution/conversations"
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: res.data.map(mapConversationSummary) };
  },

  async getConversation(
    conversationId: string
  ): Promise<ApiResult<ConstitutionConversationDetail>> {
    const res = await apiClient.get<ConstitutionConversationDetailDto>(
      `/constitution/conversations/${conversationId}`
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return {
      ok: true,
      data: {
        id: res.data.id,
        title: res.data.title,
        language: (res.data.language || "en") as SupportedLanguage,
        createdAt: formatTimestampLabel(res.data.created_at),
        updatedAt: formatTimestampLabel(res.data.updated_at),
        messages: (res.data.messages ?? []).map(mapConversationMessage),
      },
    };
  },
};
