export type BackendCaseStatus = "draft" | "submitted" | "under_review" | "resolved";

export type CaseStatus =
  | "Active"
  | "Information Required"
  | "Analysis Pending"
  | "Draft Generated"
  | "Emergency Flagged"
  | "Archived"
  | BackendCaseStatus;

export type ConversationStage =
  | "initial_complaint"
  | "clarification"
  | "information_collection"
  | "preliminary_assessment"
  | "legal_guidance"
  | "complaint_draft"
  | "emergency_triage"
  | "constitution_question"
  | "constitution_answer";

export type SupportedLanguage = "en" | "hi" | "gu";

export type DocumentProcessingStatus =
  | "Uploaded (Awaiting Backend OCR)"
  | "Queued for Processing"
  | "Processing Failed (Backend Offline)"
  | "Processed";

export interface AuthUser {
  id: string;
  fullName: string;
  email: string;
  role: string;
  isActive: boolean;
  createdAt: string;
}

export interface AuthUserApiDto {
  id: string;
  full_name: string;
  email: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponseDto {
  access_token: string;
  token_type: string;
}

export interface CitationDto {
  source_id: string;
  source: string;
  unit_type?: string | null;
  article_number?: string | null;
  article_title?: string | null;
  part_number?: string | null;
  part_title?: string | null;
  schedule_number?: string | null;
  appendix_number?: string | null;
  clause_paths?: string[];
  pdf_start_page?: number | null;
  pdf_end_page?: number | null;
  printed_page_range?: string | null;
  provision_status?: string | null;
  is_synthetic?: boolean;
  retrieval_channels?: string[];
  bm25_rank?: number | null;
  bm25_score?: number | null;
  vector_rank?: number | null;
  vector_score?: number | null;
  rrf_score?: number | null;
  excerpt?: string;
}

export interface StructuredCitation {
  sourceId: string;
  source: string;
  unitType?: string | null;
  articleNumber?: string | null;
  articleTitle?: string | null;
  partNumber?: string | null;
  partTitle?: string | null;
  scheduleNumber?: string | null;
  appendixNumber?: string | null;
  clausePaths: string[];
  pdfStartPage?: number | null;
  pdfEndPage?: number | null;
  printedPageRange?: string | null;
  provisionStatus?: string | null;
  isSynthetic: boolean;
  retrievalChannels: string[];
  bm25Rank?: number | null;
  bm25Score?: number | null;
  vectorRank?: number | null;
  vectorScore?: number | null;
  rrfScore?: number | null;
  excerpt: string;
}

export interface LegalSourceReference {
  id: string;
  title: string;
  authority: string;
  sectionOrArticle?: string;
  url?: string;
  excerpt?: string;
  pageLabel?: string;
  isSynthetic?: boolean;
  isDemoPlaceholder?: boolean;
}

export interface LegalProvision {
  id: string;
  actName: string;
  provisionLabel: string;
  summary: string;
  applicabilityNote: string;
  ipcBnsMappingNote?: string;
  source?: LegalSourceReference;
  isDemoPlaceholder?: boolean;
}

export interface EvidenceItem {
  id: string;
  label: string;
  description: string;
  collected: boolean;
  priority: "High" | "Medium" | "Recommended";
}

export interface LegalAssessment {
  complaintSummary: string;
  hasSufficientContext?: boolean;
  provisions: LegalProvision[];
  applicabilityExplanation: string;
  missingInformation: string[];
  evidenceChecklist: EvidenceItem[];
  recommendedNextSteps: string[];
  legalSources: LegalSourceReference[];
  ipcBnsTemporalNote?: string;
  limitations?: string[];
  disclaimer?: string;
  complaintDraft?: {
    title: string;
    recipientPlaceholder: string;
    body: string;
    requiresAdvocateReview: boolean;
  };
  isDemoPreview?: boolean;
}

export interface CaseInformation {
  caseCategory: string;
  incidentDate: string;
  location: string;
  partiesInvolved: string[];
  extractedFacts: string[];
  missingInformation: string[];
  evidenceUploaded: string[];
  analysisStatus: CaseStatus;
  stage: ConversationStage;
  temporalStatuteGuidance?: string;
  isDemoData?: boolean;
}

export interface ChatMessageItem {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp: string;
  stage?: ConversationStage;
  isEmergency?: boolean;
  isDemo?: boolean;
  isError?: boolean;
  citations?: StructuredCitation[];
  limitations?: string[];
  assessment?: LegalAssessment;
  constitutionAnswer?: ConstitutionAnswer;
}

export interface VerbatimExcerpt {
  sourceId: string;
  source?: string | null;
  articleNumber?: string | null;
  articleTitle?: string | null;
  unitType?: string | null;
  partNumber?: string | null;
  partTitle?: string | null;
  pdfStartPage?: number | null;
  pdfEndPage?: number | null;
  printedPageRange?: string | null;
  isSynthetic: boolean;
  text: string;
}

export interface ConstitutionProtectionPoint {
  title: string;
  description: string;
}

export interface ConstitutionEducationalAnswer {
  heading: string;
  introduction: string;
  protections: ConstitutionProtectionPoint[];
  clarificationHeading?: string | null;
  clarificationText?: string | null;
  keyTakeaway?: string | null;
  legalContextNote?: string | null;
}

export interface ConstitutionAnswer {
  articleNumber: string;
  articleTitle: string;
  partLabel?: string;
  originalText: string;
  simpleExplanation: string;
  hasSufficientContext?: boolean;
  verbatimExcerpts?: VerbatimExcerpt[];
  educational?: ConstitutionEducationalAnswer | null;
  relatedArticles: {
    articleNumber: string;
    title: string;
    partNumber?: string | null;
    unitType?: string | null;
  }[];
  judicialInterpretations: {
    caseName: string;
    summary: string;
    note?: string;
  }[];
  sources: LegalSourceReference[];
  sourceMetadata?: Record<string, unknown>;
  limitations?: string[];
  disclaimer?: string;
  isDemoPreview?: boolean;
}

export interface ConstitutionSearchHit {
  sourceId: string;
  articleNumber?: string | null;
  articleTitle?: string | null;
  unitType?: string | null;
  partNumber?: string | null;
  scheduleNumber?: string | null;
  appendixNumber?: string | null;
  excerpt: string;
  pageMetadata: {
    source?: string;
    pdfStartPage?: number | null;
    pdfEndPage?: number | null;
    printedPageRange?: string | null;
  };
  retrievalScore?: number | null;
  matchType: string;
  isSynthetic: boolean;
}

export interface LegalCase {
  id: string;
  title: string;
  category: string;
  createdAt: string;
  updatedAt: string;
  status: CaseStatus;
  summary: string;
  location: string;
  incidentDate: string;
  partiesInvolved: string[];
  extractedFacts: string[];
  missingInformation: string[];
  evidenceCount: number;
  conversationId?: string;
  isDemoData?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  module: "complaint" | "constitution" | "assistant";
  language?: SupportedLanguage;
  updatedAt: string;
  createdAt?: string;
  preview: string;
  messageCount?: number;
  linkedCaseId?: string;
  isDemoData?: boolean;
}

export interface LegalDocument {
  id: string;
  name: string;
  fileType: string;
  sizeBytes: number;
  uploadedAt: string;
  status: DocumentProcessingStatus;
  linkedCaseTitle?: string;
  isDemoData?: boolean;
}

export interface ApiErrorResponse {
  status: number;
  message: string;
  isNetworkError: boolean;
  endpoint: string;
  retryAfter?: string;
  correlationId?: string;
}

export interface ApiResult<T> {
  ok: boolean;
  data?: T;
  error?: ApiErrorResponse;
}

export type BNSCommencementStatus = "in_force" | "not_in_force" | "status_unverified";

export interface BNSCitation {
  actName: string;
  actNumber: string;
  chapterNumber: string;
  chapterTitle: string;
  sectionNumber: string;
  subsectionNumber: string | null;
  clauseNumber: string | null;
  sectionTitle: string | null;
  sourcePage: number;
  sourcePageStart: number;
  sourcePageEnd: number;
  sourceFile: string;
  chunkId: string;
  chunkIndex: number;
  chunkType: string;
  gazetteIdentifier: string;
  sourceSha256: string;
  commencementStatus: BNSCommencementStatus;
  commencementNote: string | null;
  excludedSubsections: string[];
  excerpt: string;
  statutoryText?: string | null;
  score: number;
  rank: number;
}

export interface BNSRetrievalMetadata {
  retrievalMethod: string;
  corpusChunkCount: number;
  returnedChunkCount: number;
  relevanceScore: number;
  abstentionReason: string | null;
  llmProvider: string | null;
  llmModel: string | null;
  corpusIsolatedFromConstitution: boolean;
}

export interface BNSSubsectionExplanation {
  label: string;
  summary: string;
  ingredients: string[];
}

export interface BNSStructuredExplanation {
  quickAnswer?: string | null;
  statutoryTextSummary: string;
  plainExplanation: string;
  subsectionBreakdown: BNSSubsectionExplanation[];
  commencementNotice: string | null;
  keyPoints: string[];
  limitations: string | null;
}

export interface BNSAnswerResult {
  question: string;
  answer: string;
  hasSufficientContext: boolean;
  primarySection: string | null;
  relatedSections: string[];
  citations: BNSCitation[];
  commencementStatus: BNSCommencementStatus;
  legalDisclaimer: string;
  retrievalMetadata: BNSRetrievalMetadata;
  warnings: string[];
  language: SupportedLanguage;
  structuredExplanation: BNSStructuredExplanation | null;
}

export interface BNSSearchResult {
  query: string;
  totalResults: number;
  hasSufficientContext: boolean;
  primarySection: string | null;
  relatedSections: string[];
  commencementStatus: BNSCommencementStatus;
  retrievalMethod: string;
  relevanceScore: number;
  results: BNSCitation[];
  warnings: string[];
  abstentionReason: string | null;
}

export interface BNSSubsectionCommencementInfo {
  subsection: string;
  commencementStatus: BNSCommencementStatus;
  effectiveDate: string | null;
  notification: string | null;
  note: string;
}

export interface BNSSectionDetail {
  actName: string;
  actNumber: string;
  chapterNumber: string;
  chapterTitle: string;
  sectionNumber: string;
  sectionTitle: string | null;
  sourceFile: string;
  sourcePageStart: number;
  sourcePageEnd: number;
  gazetteIdentifier: string;
  sourceSha256: string;
  commencementStatus: BNSCommencementStatus;
  subsectionCommencement: BNSSubsectionCommencementInfo[];
  content: string;
  chunks: BNSCitation[];
  warnings: string[];
}
