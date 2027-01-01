// Exact TypeScript mirror of backend M2-08 schemas (`POST /api/v1/retrieval/answer`
// and `GET /api/v1/retrieval/health`). Do not invent unbacked fields.

export type LegalAnswerLanguage = "en" | "hi" | "gu" | "auto";
export type LegalAnswerDocumentType = "constitution" | "bns" | "ipc" | "statute";
export type GroundedAnswerStatus =
  | "grounded"
  | "abstained"
  | "validation_failed"
  | "provider_error";

export interface LegalAnswerFilters {
  document_type?: LegalAnswerDocumentType;
  act_name?: string;
  part_number?: string;
  chapter_number?: string;
  article_number?: string;
  section_number?: string;
  language?: "en" | "hi" | "gu";
}

export interface LegalAnswerRequestDto {
  question: string;
  language?: LegalAnswerLanguage;
  top_k?: number;
  filters?: LegalAnswerFilters;
  include_related_frameworks?: boolean;
  conversation_id?: string | null;
  create_conversation?: boolean;
  client_message_id?: string | null;
}

export interface VerifiedSourceBlockDto {
  chunk_id: string;
  document_id: string;
  corpus: string;
  act_name: string;
  provision_type: string;
  provision_number: string;
  clause_or_subsection: string | null;
  part: string | null;
  chapter: string | null;
  effective_from: string | null;
  commencement_status: string | null;
  not_in_force: boolean;
  source_authority: string | null;
  source_reference: string | null;
  source_sha256: string | null;
  citation_label: string;
  verbatim_text: string;
  verified: boolean;
  injection_warning: boolean;
}

export interface GroundedClaimDto {
  statement: string;
  cited_chunk_ids: string[];
  cited_provisions: string[];
  not_in_force: boolean;
}

export interface CitationValidationResultDto {
  is_valid: boolean;
  accepted_chunk_ids: string[];
  rejected_citations: Array<Record<string, string>>;
  warnings: string[];
}

export interface GroundedAnswerResponseDto {
  query_id: string;
  conversation_id?: string | null;
  question: string;
  resolved_query?: string | null;
  detected_language?: string | null;
  evidence_quality?: string | null;
  status: GroundedAnswerStatus;
  abstained: boolean;
  abstention_reason: string | null;
  law_framework: string;
  retrieval_mode: string;
  verbatim_sources: VerifiedSourceBlockDto[];
  explanation: string;
  claims: GroundedClaimDto[];
  verified_citations: VerifiedSourceBlockDto[];
  citation_validation: CitationValidationResultDto;
  legal_status_warnings: string[];
  temporal_warnings: string[];
  missing_source_warnings: string[];
  prompt_injection_warnings: string[];
  disclaimer: string;
}

export interface VectorCoverageSnapshotDto {
  enabled: boolean;
  collection_name: string | null;
  indexed_chunks: number | null;
  total_corpus_chunks: number | null;
  is_partial: boolean | null;
  coverage_ratio: number | null;
  note?: string;
}

export interface RetrievalHealthResponseDto {
  status: "healthy" | "degraded";
  constitution_bm25_loaded: boolean;
  bns_bm25_loaded: boolean;
  vector_enabled: boolean;
  vector_collection: string | null;
  constitution_vector_enabled?: boolean;
  constitution_vector_collection?: string | null;
  bns_vector_enabled?: boolean;
  bns_vector_collection?: string | null;
  vector_coverage?: Record<string, VectorCoverageSnapshotDto | null>;
  rrf_constant: number;
  reranker: string;
  index_versions: Record<string, string | null>;
  metrics: Record<string, unknown>;
}

export interface VerifiedSourceBlock {
  chunkId: string;
  documentId: string;
  corpus: string;
  actName: string;
  provisionType: string;
  provisionNumber: string;
  clauseOrSubsection: string | null;
  part: string | null;
  chapter: string | null;
  effectiveFrom: string | null;
  commencementStatus: string | null;
  notInForce: boolean;
  sourceAuthority: string | null;
  sourceReference: string | null;
  sourceSha256: string | null;
  citationLabel: string;
  verbatimText: string;
  verified: boolean;
  injectionWarning: boolean;
}

export interface GroundedClaim {
  statement: string;
  citedChunkIds: string[];
  citedProvisions: string[];
  notInForce: boolean;
}

export interface CitationValidationResult {
  isValid: boolean;
  acceptedChunkIds: string[];
  rejectedCitations: Array<Record<string, string>>;
  warnings: string[];
}

export interface GroundedAnswerResult {
  queryId: string;
  conversationId: string | null;
  question: string;
  resolvedQuery: string | null;
  detectedLanguage: string | null;
  evidenceQuality: string | null;
  status: GroundedAnswerStatus;
  abstained: boolean;
  abstentionReason: string | null;
  lawFramework: string;
  retrievalMode: string;
  verbatimSources: VerifiedSourceBlock[];
  explanation: string;
  claims: GroundedClaim[];
  verifiedCitations: VerifiedSourceBlock[];
  citationValidation: CitationValidationResult;
  legalStatusWarnings: string[];
  temporalWarnings: string[];
  missingSourceWarnings: string[];
  promptInjectionWarnings: string[];
  disclaimer: string;
}

export interface RetrievalHealthStatus {
  status: "healthy" | "degraded";
  constitutionBm25Loaded: boolean;
  bnsBm25Loaded: boolean;
  vectorEnabled: boolean;
  constitutionVectorEnabled: boolean;
  bnsVectorEnabled: boolean;
  vectorCoverage: Record<string, VectorCoverageSnapshotDto | null>;
  indexVersions: Record<string, string | null>;
}

export interface UnifiedConversationSummaryDto {
  id: string;
  module: string;
  title: string;
  language: string;
  linked_complaint_id: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface UnifiedConversationListResponseDto {
  items: UnifiedConversationSummaryDto[];
  total: number;
  limit: number;
  offset: number;
}

export interface PersistedMessageDto {
  id: string;
  role: string;
  content: string;
  stage: string | null;
  is_emergency: boolean;
  metadata_json: Record<string, unknown> | null;
  citations: Array<Record<string, unknown>>;
  created_at: string;
}

export interface UnifiedConversationDetailDto extends UnifiedConversationSummaryDto {
  messages: PersistedMessageDto[];
}

export interface UnifiedConversationSummary {
  id: string;
  module: string;
  title: string;
  language: string;
  linkedComplaintId: string | null;
  messageCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface LegalAssistantMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  result?: GroundedAnswerResult;
}

export interface SourceRegistryItemDto {
  source_id: string;
  source_name: string;
  issuing_authority: string;
  official_source_url: string;
  local_filename: string | null;
  sha256_checksum: string | null;
  retrieval_timestamp: string | null;
  publication_date: string | null;
  commencement_date: string | null;
  effective_date: string | null;
  amendment_version: string;
  language: string;
  jurisdiction: string;
  legal_status: string;
  supersedes_version: string | null;
  source_format: string | null;
  provenance_status: string;
  legal_review_status: string;
}

export interface SourceProvisionItemDto {
  chunk_id: string;
  source_id: string;
  corpus: string;
  provision_type: string;
  provision_number: string;
  title: string;
  part?: string | null;
  chapter?: string | null;
  effective_from: string | null;
  legal_status: string;
  is_synthetic?: boolean;
  excerpt: string;
}
