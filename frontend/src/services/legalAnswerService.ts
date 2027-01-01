import { apiClient } from "./api";
import type { ApiErrorResponse, ApiResult } from "@/types";
import type {
  GroundedAnswerResponseDto,
  GroundedAnswerResult,
  LegalAnswerDocumentType,
  LegalAnswerFilters,
  LegalAnswerLanguage,
  LegalAnswerRequestDto,
  RetrievalHealthResponseDto,
  RetrievalHealthStatus,
  SourceProvisionItemDto,
  SourceRegistryItemDto,
  UnifiedConversationDetailDto,
  UnifiedConversationListResponseDto,
  UnifiedConversationSummary,
  UnifiedConversationSummaryDto,
  VerifiedSourceBlock,
  VerifiedSourceBlockDto,
} from "@/types/legalAnswer";

export const LEGAL_ANSWER_MAX_CHARS = 1000;
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface AskLegalAnswerPayload {
  question: string;
  language?: LegalAnswerLanguage;
  topK?: number;
  documentType?: LegalAnswerDocumentType | "all";
  filters?: LegalAnswerFilters;
  includeRelatedFrameworks?: boolean;
  conversationId?: string | null;
  createConversation?: boolean;
  clientMessageId?: string | null;
}

function mapSourceBlock(dto: VerifiedSourceBlockDto): VerifiedSourceBlock {
  return {
    chunkId: dto.chunk_id,
    documentId: dto.document_id,
    corpus: dto.corpus,
    actName: dto.act_name,
    provisionType: dto.provision_type,
    provisionNumber: dto.provision_number,
    clauseOrSubsection: dto.clause_or_subsection ?? null,
    part: dto.part ?? null,
    chapter: dto.chapter ?? null,
    effectiveFrom: dto.effective_from ?? null,
    commencementStatus: dto.commencement_status ?? null,
    notInForce: Boolean(dto.not_in_force),
    sourceAuthority: dto.source_authority ?? null,
    sourceReference: dto.source_reference ?? null,
    sourceSha256: dto.source_sha256 ?? null,
    citationLabel: dto.citation_label,
    verbatimText: dto.verbatim_text,
    verified: Boolean(dto.verified),
    injectionWarning: Boolean(dto.injection_warning),
  };
}

export function mapGroundedAnswerResponse(
  dto: GroundedAnswerResponseDto
): GroundedAnswerResult {
  return {
    queryId: dto.query_id,
    conversationId: dto.conversation_id ?? null,
    question: dto.question,
    resolvedQuery: dto.resolved_query ?? null,
    detectedLanguage: dto.detected_language ?? null,
    evidenceQuality: dto.evidence_quality ?? null,
    status: dto.status,
    abstained: Boolean(dto.abstained),
    abstentionReason: dto.abstention_reason ?? null,
    lawFramework: dto.law_framework,
    retrievalMode: dto.retrieval_mode,
    verbatimSources: (dto.verbatim_sources ?? []).map(mapSourceBlock),
    explanation: dto.explanation,
    claims: (dto.claims ?? []).map((claim) => ({
      statement: claim.statement,
      citedChunkIds: [...(claim.cited_chunk_ids ?? [])],
      citedProvisions: [...(claim.cited_provisions ?? [])],
      notInForce: Boolean(claim.not_in_force),
    })),
    verifiedCitations: (dto.verified_citations ?? []).map(mapSourceBlock),
    citationValidation: {
      isValid: Boolean(dto.citation_validation?.is_valid),
      acceptedChunkIds: [...(dto.citation_validation?.accepted_chunk_ids ?? [])],
      rejectedCitations: [...(dto.citation_validation?.rejected_citations ?? [])],
      warnings: [...(dto.citation_validation?.warnings ?? [])],
    },
    legalStatusWarnings: [...(dto.legal_status_warnings ?? [])],
    temporalWarnings: [...(dto.temporal_warnings ?? [])],
    missingSourceWarnings: [...(dto.missing_source_warnings ?? [])],
    promptInjectionWarnings: [...(dto.prompt_injection_warnings ?? [])],
    disclaimer: dto.disclaimer,
  };
}

export function mapRetrievalHealthResponse(
  dto: RetrievalHealthResponseDto
): RetrievalHealthStatus {
  return {
    status: dto.status,
    constitutionBm25Loaded: Boolean(dto.constitution_bm25_loaded),
    bnsBm25Loaded: Boolean(dto.bns_bm25_loaded),
    vectorEnabled: Boolean(dto.vector_enabled),
    constitutionVectorEnabled: Boolean(dto.constitution_vector_enabled),
    bnsVectorEnabled: Boolean(dto.bns_vector_enabled),
    vectorCoverage: dto.vector_coverage ?? {},
    indexVersions: dto.index_versions ?? {},
  };
}

/**
 * Only returns true when the backend explicitly confirmed grounded status AND
 * passed post-generation citation validation with at least one verified citation.
 */
export function isAnswerLegallyVerified(result: GroundedAnswerResult): boolean {
  return (
    result.status === "grounded" &&
    !result.abstained &&
    result.citationValidation.isValid &&
    result.verifiedCitations.length > 0
  );
}

/**
 * Convert HTTP errors into safe, user-friendly messages without exposing raw
 * provider exceptions, Redis internals, or stack traces.
 */
export function formatLegalAnswerError(error: ApiErrorResponse | undefined): string {
  if (!error) {
    return "Unable to reach the legal assistant right now. Please try again.";
  }
  switch (error.status) {
    case 400:
      return error.message || "Your question could not be processed. Please review and try again.";
    case 401:
      return "Your session has expired. Please sign in again to continue.";
    case 403:
      return "You do not have permission to access this resource or conversation.";
    case 404:
      return "The requested conversation could not be found.";
    case 422:
      return "Please enter a valid legal question (1–1,000 characters) with supported filters.";
    case 429: {
      const retry = error.retryAfter?.trim();
      if (retry && /^\d+$/.test(retry)) {
        return `Too many requests. Please wait ${retry} seconds before asking another question.`;
      }
      return "Too many requests right now. Please wait a moment and try again.";
    }
    case 503:
      return "The legal answering service is temporarily unavailable. Please try again shortly.";
    case 500:
      return "An unexpected error occurred while processing your question. Please try again.";
    case 0:
      return "Unable to connect to the NyayaAI backend. Please verify the server is running.";
    default:
      return "Unable to complete your request. Please try again.";
  }
}

export function buildLegalAnswerRequest(
  payload: AskLegalAnswerPayload
): { body?: LegalAnswerRequestDto; error?: ApiErrorResponse } {
  const cleanQuestion = payload.question.trim();
  if (!cleanQuestion) {
    return {
      error: {
        status: 422,
        message: "Please enter a legal question.",
        isNetworkError: false,
        endpoint: "/retrieval/answer",
      },
    };
  }
  if (cleanQuestion.length > LEGAL_ANSWER_MAX_CHARS) {
    return {
      error: {
        status: 422,
        message: `Question must not exceed ${LEGAL_ANSWER_MAX_CHARS} characters.`,
        isNetworkError: false,
        endpoint: "/retrieval/answer",
      },
    };
  }

  const topK = payload.topK ?? 5;
  if (!Number.isInteger(topK) || topK < 1 || topK > 25) {
    return {
      error: {
        status: 422,
        message: "top_k must be an integer between 1 and 25.",
        isNetworkError: false,
        endpoint: "/retrieval/answer",
      },
    };
  }

  const conversationId = payload.conversationId?.trim() || null;
  if (conversationId && !UUID_RE.test(conversationId)) {
    return {
      error: {
        status: 422,
        message: "conversation_id must be a valid UUID.",
        isNetworkError: false,
        endpoint: "/retrieval/answer",
      },
    };
  }

  const mergedFilters: LegalAnswerFilters = {
    ...(payload.filters ?? {}),
  };
  if (payload.documentType && payload.documentType !== "all") {
    mergedFilters.document_type = payload.documentType;
  }

  const body: LegalAnswerRequestDto = {
    question: cleanQuestion,
    language: payload.language ?? "auto",
    top_k: topK,
    ...(Object.keys(mergedFilters).length > 0 ? { filters: mergedFilters } : {}),
    include_related_frameworks: Boolean(payload.includeRelatedFrameworks),
    ...(conversationId ? { conversation_id: conversationId } : {}),
    ...(payload.createConversation ? { create_conversation: true } : {}),
    ...(payload.clientMessageId ? { client_message_id: payload.clientMessageId } : {}),
  };

  return { body };
}

export const legalAnswerService = {
  async askQuestion(
    payload: AskLegalAnswerPayload
  ): Promise<ApiResult<GroundedAnswerResult>> {
    const built = buildLegalAnswerRequest(payload);
    if (built.error || !built.body) {
      return { ok: false, error: built.error };
    }

    const res = await apiClient.post<GroundedAnswerResponseDto>(
      "/retrieval/answer",
      built.body
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapGroundedAnswerResponse(res.data) };
  },

  async getHealth(): Promise<ApiResult<RetrievalHealthStatus>> {
    const res = await apiClient.get<RetrievalHealthResponseDto>(
      "/retrieval/health",
      { timeoutMs: 5000, skipUnauthorizedEvent: true }
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapRetrievalHealthResponse(res.data) };
  },

  async listConversations(
    moduleFilter?: "assistant" | "constitution" | "complaint",
    limit = 50,
    offset = 0
  ): Promise<ApiResult<{ items: UnifiedConversationSummary[]; total: number }>> {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (moduleFilter) qs.set("module", moduleFilter);
    const res = await apiClient.get<UnifiedConversationListResponseDto>(
      `/conversations?${qs.toString()}`
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return {
      ok: true,
      data: {
        items: res.data.items.map(mapConversationSummary),
        total: res.data.total,
      },
    };
  },

  async createConversation(payload: {
    title: string;
    module?: "assistant" | "constitution" | "complaint";
    language?: "en" | "hi" | "gu";
  }): Promise<ApiResult<UnifiedConversationSummary>> {
    const res = await apiClient.post<UnifiedConversationSummaryDto>("/conversations", {
      title: payload.title.trim(),
      module: payload.module ?? "assistant",
      language: payload.language ?? "en",
    });
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapConversationSummary(res.data) };
  },

  async getConversation(
    conversationId: string
  ): Promise<ApiResult<UnifiedConversationDetailDto>> {
    return apiClient.get<UnifiedConversationDetailDto>(`/conversations/${conversationId}`);
  },

  async renameConversation(
    conversationId: string,
    title: string
  ): Promise<ApiResult<UnifiedConversationSummary>> {
    const res = await apiClient.patch<UnifiedConversationSummaryDto>(
      `/conversations/${conversationId}`,
      { title: title.trim() }
    );
    if (!res.ok || !res.data) {
      return { ok: false, error: res.error };
    }
    return { ok: true, data: mapConversationSummary(res.data) };
  },

  async deleteConversation(conversationId: string): Promise<ApiResult<void>> {
    return apiClient.delete<void>(`/conversations/${conversationId}`);
  },

  async getRelatedProvisions(
    chunkId: string,
    topK = 5
  ): Promise<
    ApiResult<{
      source_chunk_id: string;
      corpus: string;
      related: Array<{
        chunk_id: string;
        corpus: string;
        provision_type: string;
        provision_number: string;
        title: string;
        part?: string | null;
        chapter?: string | null;
        commencement_status?: string | null;
        relationship_basis: string;
      }>;
    }>
  > {
    const qs = new URLSearchParams({ chunk_id: chunkId, top_k: String(topK) });
    return apiClient.get(`/retrieval/related-provisions?${qs.toString()}`);
  },

  async listSources(): Promise<ApiResult<{ sources: SourceRegistryItemDto[]; total: number }>> {
    return apiClient.get("/sources");
  },

  async getSourceDetail(sourceId: string): Promise<ApiResult<SourceRegistryItemDto>> {
    return apiClient.get(`/sources/${encodeURIComponent(sourceId)}`);
  },

  async listSourceProvisions(
    sourceId: string,
    params?: { q?: string; limit?: number; offset?: number }
  ): Promise<
    ApiResult<{
      source_id: string;
      total: number;
      limit: number;
      offset: number;
      items: SourceProvisionItemDto[];
    }>
  > {
    const qs = new URLSearchParams();
    if (params?.q?.trim()) qs.set("q", params.q.trim());
    qs.set("limit", String(params?.limit ?? 20));
    qs.set("offset", String(params?.offset ?? 0));
    return apiClient.get(`/sources/${encodeURIComponent(sourceId)}/provisions?${qs.toString()}`);
  },

  async getCitationDetail(citationId: string): Promise<ApiResult<Record<string, unknown>>> {
    return apiClient.get(`/citations/${encodeURIComponent(citationId)}`);
  },
};

function mapConversationSummary(
  dto: UnifiedConversationSummaryDto
): UnifiedConversationSummary {
  return {
    id: dto.id,
    module: dto.module,
    title: dto.title,
    language: dto.language,
    linkedComplaintId: dto.linked_complaint_id,
    messageCount: dto.message_count,
    createdAt: dto.created_at,
    updatedAt: dto.updated_at,
  };
}
