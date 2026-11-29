import { apiClient } from "./api";
import {
  ApiResult,
  CaseInformation,
  ChatMessageItem,
  ConversationSummary,
  LegalAssessment,
} from "@/types";

export interface SendComplaintMessagePayload {
  conversationId?: string;
  message: string;
  language?: "en" | "hi" | "gu";
  attachmentIds?: string[];
}

export interface SendComplaintMessageResponse {
  conversationId: string;
  message: ChatMessageItem;
  caseInformation?: CaseInformation;
  assessment?: LegalAssessment;
  isEmergency?: boolean;
}

export const complaintService = {
  sendMessage: (
    payload: SendComplaintMessagePayload
  ): Promise<ApiResult<SendComplaintMessageResponse>> =>
    apiClient.post<SendComplaintMessageResponse>("/complaints/chat", payload),

  listConversations: (): Promise<ApiResult<ConversationSummary[]>> =>
    apiClient.get<ConversationSummary[]>("/complaints/conversations"),

  getConversation: (
    conversationId: string
  ): Promise<
    ApiResult<{
      messages: ChatMessageItem[];
      caseInformation?: CaseInformation;
    }>
  > => apiClient.get(`/complaints/conversations/${conversationId}`),

  generateDraft: (
    caseId: string
  ): Promise<ApiResult<LegalAssessment["complaintDraft"]>> =>
    apiClient.post(`/complaints/cases/${caseId}/draft`),
};

