import { apiClient } from "./api";
import {
  type ComplaintChatResponseDto,
  type ComplaintConversationDetailDto,
  type ConversationSummaryDto,
  mapCaseInformation,
  mapComplaintChatResponse,
  mapConversationMessage,
  mapConversationSummary,
} from "./mappers";
import type {
  ApiResult,
  CaseInformation,
  ChatMessageItem,
  ConversationSummary,
  LegalAssessment,
  StructuredCitation,
  SupportedLanguage,
} from "@/types";

export interface SendComplaintMessagePayload {
  conversationId?: string;
  message: string;
  language?: SupportedLanguage;
  attachmentIds?: string[];
}

export interface SendComplaintMessageResponse {
  conversationId: string;
  message: ChatMessageItem;
  caseInformation: CaseInformation;
  assessment: LegalAssessment;
  citations: StructuredCitation[];
  limitations: string[];
  isEmergency: boolean;
}

export interface ComplaintConversationDetail {
  id: string;
  title: string;
  language: SupportedLanguage;
  caseInformation?: CaseInformation;
  messages: ChatMessageItem[];
}

export const complaintService = {
  async sendMessage(
    payload: SendComplaintMessagePayload
  ): Promise<ApiResult<SendComplaintMessageResponse>> {
    const body = {
      message: payload.message,
      language: payload.language ?? "en",
      ...(payload.conversationId ? { conversation_id: payload.conversationId } : {}),
      ...(payload.attachmentIds && payload.attachmentIds.length > 0
        ? { attachment_ids: payload.attachmentIds }
        : {}),
    };
    const res = await apiClient.post<ComplaintChatResponseDto>(
      "/complaints/chat",
      body
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapComplaintChatResponse(res.data) };
  },

  async listConversations(): Promise<ApiResult<ConversationSummary[]>> {
    const res = await apiClient.get<ConversationSummaryDto[]>(
      "/complaints/conversations"
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: res.data.map(mapConversationSummary) };
  },

  async getConversation(
    conversationId: string
  ): Promise<ApiResult<ComplaintConversationDetail>> {
    const res = await apiClient.get<ComplaintConversationDetailDto>(
      `/complaints/conversations/${conversationId}`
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
        caseInformation: res.data.case_information
          ? mapCaseInformation(res.data.case_information)
          : undefined,
        messages: (res.data.messages ?? []).map(mapConversationMessage),
      },
    };
  },
};
