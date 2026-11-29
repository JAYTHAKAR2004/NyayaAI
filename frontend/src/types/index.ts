export type CaseStatus =
  | "Active"
  | "Information Required"
  | "Analysis Pending"
  | "Draft Generated"
  | "Archived";

export type ConversationStage =
  | "initial_complaint"
  | "clarification"
  | "information_collection"
  | "preliminary_assessment"
  | "legal_guidance"
  | "complaint_draft";

export type SupportedLanguage = "en" | "hi" | "gu";

export type DocumentProcessingStatus =
  | "Uploaded (Awaiting Backend OCR)"
  | "Queued for Processing"
  | "Processing Failed (Backend Offline)"
  | "Processed";

export interface LegalSourceReference {
  id: string;
  title: string;
  authority: string;
  sectionOrArticle?: string;
  url?: string;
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
  provisions: LegalProvision[];
  applicabilityExplanation: string;
  missingInformation: string[];
  evidenceChecklist: EvidenceItem[];
  recommendedNextSteps: string[];
  legalSources: LegalSourceReference[];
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
  assessment?: LegalAssessment;
  constitutionAnswer?: ConstitutionAnswer;
}

export interface ConstitutionAnswer {
  articleNumber: string;
  articleTitle: string;
  originalText: string;
  simpleExplanation: string;
  relatedArticles: {
    articleNumber: string;
    title: string;
  }[];
  judicialInterpretations: {
    caseName: string;
    summary: string;
    note?: string;
  }[];
  sources: LegalSourceReference[];
  isDemoPreview?: boolean;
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
  module: "complaint" | "constitution";
  updatedAt: string;
  preview: string;
  messageCount: number;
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
}

export interface ApiResult<T> {
  ok: boolean;
  data?: T;
  error?: ApiErrorResponse;
}

