import { apiClient } from "./api";
import {
  type BNSRAGResponseDto,
  type BNSSearchResponseDto,
  type BNSSectionDetailResponseDto,
  mapBNSAskResponse,
  mapBNSSearchResponse,
  mapBNSSectionDetailResponse,
} from "./mappers";
import type {
  ApiResult,
  BNSAnswerResult,
  BNSSearchResult,
  BNSSectionDetail,
  SupportedLanguage,
} from "@/types";

export interface AskBNSPayload {
  question: string;
  topK?: number;
  language?: SupportedLanguage;
}

export const bnsService = {
  async askQuestion(
    payload: AskBNSPayload
  ): Promise<ApiResult<BNSAnswerResult>> {
    const cleanQuestion = payload.question.trim();
    if (cleanQuestion.length < 2 || cleanQuestion.length > 4000) {
      return {
        ok: false,
        error: {
          status: 422,
          message:
            cleanQuestion.length < 2
              ? "Question must contain at least 2 non-whitespace characters."
              : "Question must not exceed 4,000 characters.",
          isNetworkError: false,
          endpoint: "/bns/ask",
        },
      };
    }

    const rawTopK = payload.topK ?? 5;
    if (!Number.isInteger(rawTopK) || rawTopK < 1 || rawTopK > 20) {
      return {
        ok: false,
        error: {
          status: 422,
          message: "top_k must be a whole number between 1 and 20.",
          isNetworkError: false,
          endpoint: "/bns/ask",
        },
      };
    }

    const res = await apiClient.post<BNSRAGResponseDto>("/bns/ask", {
      question: cleanQuestion,
      top_k: rawTopK,
      language: payload.language ?? "en",
    });
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapBNSAskResponse(res.data) };
  },

  async searchProvisions(
    query: string,
    limit = 10
  ): Promise<ApiResult<BNSSearchResult>> {
    const cleanQuery = query.trim();
    if (!cleanQuery) {
      return {
        ok: false,
        error: {
          status: 422,
          message: "Search query must contain at least one non-whitespace character.",
          isNetworkError: false,
          endpoint: "/bns/search",
        },
      };
    }
    if (cleanQuery.length > 300) {
      return {
        ok: false,
        error: {
          status: 422,
          message: "BNS search query must not exceed 300 characters.",
          isNetworkError: false,
          endpoint: "/bns/search",
        },
      };
    }

    const safeLimit = Math.max(1, Math.min(25, Math.trunc(limit)));
    const res = await apiClient.get<BNSSearchResponseDto>(
      `/bns/search?q=${encodeURIComponent(cleanQuery)}&limit=${safeLimit}`
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapBNSSearchResponse(res.data) };
  },

  async getSectionDetail(
    sectionNumber: string
  ): Promise<ApiResult<BNSSectionDetail>> {
    const cleaned = sectionNumber.trim();
    if (!/^\d{1,3}$/.test(cleaned)) {
      return {
        ok: false,
        error: {
          status: 422,
          message: "Enter a numeric BNS section number (1 to 358).",
          isNetworkError: false,
          endpoint: `/bns/sections/${cleaned || "invalid"}`,
        },
      };
    }

    const normalized = String(Number(cleaned));
    const res = await apiClient.get<BNSSectionDetailResponseDto>(
      `/bns/sections/${encodeURIComponent(normalized)}`
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapBNSSectionDetailResponse(res.data) };
  },
};
