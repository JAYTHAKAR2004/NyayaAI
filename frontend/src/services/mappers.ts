import type {
  AuthUser,
  AuthUserApiDto,
  BNSAnswerResult,
  BNSCitation,
  BNSCommencementStatus,
  BNSRetrievalMetadata,
  BNSSearchResult,
  BNSSectionDetail,
  BNSStructuredExplanation,
  BNSSubsectionCommencementInfo,
  CaseInformation,
  CaseStatus,
  ChatMessageItem,
  CitationDto,
  ConstitutionAnswer,
  ConstitutionSearchHit,
  ConversationStage,
  ConversationSummary,
  LegalAssessment,
  LegalCase,
  LegalProvision,
  LegalSourceReference,
  StructuredCitation,
  SupportedLanguage,
  VerbatimExcerpt,
} from "@/types";

export interface VerbatimExcerptDto {
  source_id: string;
  source?: string | null;
  article_number?: string | null;
  article_title?: string | null;
  unit_type?: string | null;
  part_number?: string | null;
  part_title?: string | null;
  pdf_start_page?: number | null;
  pdf_end_page?: number | null;
  printed_page_range?: string | null;
  is_synthetic?: boolean;
  text: string;
}

export interface RelevantArticleDto {
  article_number?: string | null;
  article_title?: string | null;
  unit_type?: string | null;
  part_number?: string | null;
  schedule_number?: string | null;
  appendix_number?: string | null;
  provision_status?: string | null;
  is_synthetic?: boolean;
}

export interface ConstitutionProtectionPointDto {
  title: string;
  description: string;
}

export interface ConstitutionEducationalDto {
  heading: string;
  introduction: string;
  protections?: ConstitutionProtectionPointDto[];
  clarification_heading?: string | null;
  clarification_text?: string | null;
  key_takeaway?: string | null;
  legal_context_note?: string | null;
}

export interface ConstitutionAnswerDto {
  text: string;
  has_sufficient_context: boolean;
  verbatim_excerpts?: VerbatimExcerptDto[];
  educational?: ConstitutionEducationalDto | null;
  disclaimer: string;
}

export interface ConstitutionMessageDto {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  stage?: string | null;
  is_emergency?: boolean;
  created_at: string;
  citations?: CitationDto[];
  answer?: ConstitutionAnswerDto | null;
  relevant_articles?: RelevantArticleDto[];
  source_metadata?: Record<string, unknown>;
  limitations?: string[];
}

export interface ConstitutionAskResponseDto {
  conversation_id: string;
  message: ConstitutionMessageDto;
  answer: ConstitutionAnswerDto;
  citations: CitationDto[];
  relevant_articles: RelevantArticleDto[];
  source_metadata: Record<string, unknown>;
  limitations: string[];
}

export interface ConstitutionSearchResponseDto {
  query: string;
  total_results: number;
  results: {
    source_id: string;
    article_number?: string | null;
    article_title?: string | null;
    unit_type?: string | null;
    part_number?: string | null;
    schedule_number?: string | null;
    appendix_number?: string | null;
    excerpt: string;
    page_metadata: {
      source?: string;
      pdf_start_page?: number | null;
      pdf_end_page?: number | null;
      printed_page_range?: string | null;
    };
    retrieval_score?: number | null;
    match_type: string;
    is_synthetic: boolean;
  }[];
}

export interface ConversationSummaryDto {
  id: string;
  title: string;
  module: "complaint" | "constitution";
  language: string;
  linked_complaint_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConstitutionConversationDetailDto {
  id: string;
  title: string;
  module: "constitution";
  language: string;
  created_at: string;
  updated_at: string;
  messages: ConstitutionMessageDto[];
}

export interface CaseInformationDto {
  case_category: string;
  incident_date?: string | null;
  location?: string | null;
  parties_involved?: string[];
  extracted_facts?: string[];
  missing_information?: string[];
  evidence_uploaded?: string[];
  analysis_status: string;
  stage: string;
  temporal_statute_guidance?: string;
}

export interface ComplaintProvisionDto {
  law_name: string;
  provision_number: string;
  title: string;
  source: string;
  applicability_note: string;
  temporal_note?: string | null;
}

export interface LegalAssessmentDto {
  complaint_summary: string;
  has_sufficient_context: boolean;
  provisions?: ComplaintProvisionDto[];
  applicability_explanation: string;
  missing_information?: string[];
  recommended_next_steps?: string[];
  ipc_bns_temporal_note?: string;
  limitations?: string[];
  disclaimer: string;
}

export interface ComplaintChatResponseDto {
  conversation_id: string;
  message: ConstitutionMessageDto;
  case_information: CaseInformationDto;
  legal_assessment: LegalAssessmentDto;
  citations: CitationDto[];
  limitations: string[];
  is_emergency: boolean;
}

export interface ComplaintConversationDetailDto {
  id: string;
  title: string;
  module: "complaint";
  language: string;
  linked_complaint_id?: string | null;
  case_information?: CaseInformationDto | null;
  created_at: string;
  updated_at: string;
  messages: ConstitutionMessageDto[];
}

export interface ComplaintCrudDto {
  id: string;
  title: string;
  description: string;
  category: string;
  location?: string | null;
  incident_date?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export function formatTimestampLabel(isoString?: string | null): string {
  if (!isoString) return "";
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return String(isoString);
  return dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function mapAuthUser(dto: AuthUserApiDto): AuthUser {
  return {
    id: dto.id,
    fullName: dto.full_name,
    email: dto.email,
    role: dto.role,
    isActive: dto.is_active,
    createdAt: dto.created_at,
  };
}

export function mapCitation(dto: CitationDto): StructuredCitation {
  return {
    sourceId: dto.source_id,
    source: dto.source,
    unitType: dto.unit_type ?? null,
    articleNumber: dto.article_number ?? null,
    articleTitle: dto.article_title ?? null,
    partNumber: dto.part_number ?? null,
    partTitle: dto.part_title ?? null,
    scheduleNumber: dto.schedule_number ?? null,
    appendixNumber: dto.appendix_number ?? null,
    clausePaths: dto.clause_paths ?? [],
    pdfStartPage: dto.pdf_start_page ?? null,
    pdfEndPage: dto.pdf_end_page ?? null,
    printedPageRange: dto.printed_page_range ?? null,
    provisionStatus: dto.provision_status ?? null,
    isSynthetic: Boolean(dto.is_synthetic),
    retrievalChannels: dto.retrieval_channels ?? [],
    bm25Rank: dto.bm25_rank ?? null,
    bm25Score: dto.bm25_score ?? null,
    vectorRank: dto.vector_rank ?? null,
    vectorScore: dto.vector_score ?? null,
    rrfScore: dto.rrf_score ?? null,
    excerpt: dto.excerpt ?? "",
  };
}

export function formatSourcePageDisplay(c: {
  pdfStartPage?: number | null;
  pdfEndPage?: number | null;
  printedPageRange?: string | null;
}): string | undefined {
  const parts: string[] = [];
  if (typeof c.pdfStartPage === "number" && c.pdfStartPage > 0) {
    parts.push(
      typeof c.pdfEndPage === "number" && c.pdfEndPage > c.pdfStartPage
        ? `PDF pages ${c.pdfStartPage}-${c.pdfEndPage}`
        : `PDF page ${c.pdfStartPage}`
    );
  }
  const printed = c.printedPageRange?.trim();
  if (printed) {
    parts.push(
      /[-–,]/.test(printed) ? `Printed pages ${printed}` : `Printed page ${printed}`
    );
  }
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

function formatArticleLabel(raw: string): string {
  const trimmed = raw.trim();
  return /^article\b/i.test(trimmed) ? trimmed : `Article ${trimmed}`;
}

export function citationToSourceReference(
  cit: StructuredCitation
): LegalSourceReference {
  const unitLabel = cit.articleNumber
    ? `${formatArticleLabel(cit.articleNumber)}${cit.articleTitle ? ` — ${cit.articleTitle}` : ""}`
    : cit.scheduleNumber
      ? /^schedule\b/i.test(cit.scheduleNumber)
        ? cit.scheduleNumber
        : `Schedule ${cit.scheduleNumber}`
      : cit.appendixNumber
        ? /^appendix\b/i.test(cit.appendixNumber)
          ? cit.appendixNumber
          : `Appendix ${cit.appendixNumber}`
        : cit.unitType || "Constitution of India";

  const pageLabel = formatSourcePageDisplay(cit);
  return {
    id: cit.sourceId,
    title: unitLabel,
    authority: `${cit.source}${pageLabel ? ` (${pageLabel})` : ""}`,
    sectionOrArticle: cit.articleNumber
      ? `Article ${cit.articleNumber}${cit.partNumber ? ` · Part ${cit.partNumber}` : ""}`
      : cit.sourceId,
    excerpt: cit.excerpt,
    pageLabel,
    isSynthetic: cit.isSynthetic,
  };
}

function formatPartLabel(
  partNumber?: string | null,
  partTitle?: string | null
): string | undefined {
  const num = partNumber?.trim();
  const title = partTitle?.trim();
  if (!num && !title) return undefined;
  const partPrefix = num
    ? /^part\b/i.test(num)
      ? num
      : `Part ${num}`
    : undefined;
  if (partPrefix && title) {
    return `${partPrefix} — ${title}`;
  }
  return partPrefix || title || undefined;
}

function buildConstitutionAnswer(params: {
  answerDto: ConstitutionAnswerDto;
  citations: StructuredCitation[];
  relevantArticlesDto?: RelevantArticleDto[];
  sourceMetadata?: Record<string, unknown>;
  limitations?: string[];
}): ConstitutionAnswer {
  const { answerDto, citations, relevantArticlesDto, sourceMetadata, limitations } =
    params;

  const excerpts: VerbatimExcerpt[] = (answerDto.verbatim_excerpts ?? []).map(
    (ex) => ({
      sourceId: ex.source_id,
      source: ex.source ?? null,
      articleNumber: ex.article_number ?? null,
      articleTitle: ex.article_title ?? null,
      unitType: ex.unit_type ?? null,
      partNumber: ex.part_number ?? null,
      partTitle: ex.part_title ?? null,
      pdfStartPage: ex.pdf_start_page ?? null,
      pdfEndPage: ex.pdf_end_page ?? null,
      printedPageRange: ex.printed_page_range ?? null,
      isSynthetic: Boolean(ex.is_synthetic),
      text: ex.text,
    })
  );

  const primaryArticle = relevantArticlesDto?.[0];
  const primaryCit = citations[0];
  const primaryExcerpt = excerpts[0];
  const partLabel = formatPartLabel(
    primaryArticle?.part_number ?? primaryCit?.partNumber ?? primaryExcerpt?.partNumber,
    primaryCit?.partTitle ?? primaryExcerpt?.partTitle
  );
  const articleNumber = primaryArticle?.article_number
    ? formatArticleLabel(primaryArticle.article_number)
    : primaryArticle?.schedule_number
      ? /^schedule\b/i.test(primaryArticle.schedule_number)
        ? primaryArticle.schedule_number
        : `Schedule ${primaryArticle.schedule_number}`
      : primaryArticle?.appendix_number
        ? /^appendix\b/i.test(primaryArticle.appendix_number)
          ? primaryArticle.appendix_number
          : `Appendix ${primaryArticle.appendix_number}`
        : primaryCit?.articleNumber
          ? formatArticleLabel(primaryCit.articleNumber)
          : answerDto.has_sufficient_context
            ? "Constitution Reference"
            : "Insufficient Context";

  const articleTitle =
    primaryArticle?.article_title ||
    primaryCit?.articleTitle ||
    (answerDto.has_sufficient_context
      ? "Constitutional Context Retrieved"
      : "No Matching Constitutional Provision Found");

  const originalText =
    excerpts.length > 0
      ? excerpts
          .map((ex) => {
            const label = ex.articleNumber
              ? `${formatArticleLabel(ex.articleNumber)}${ex.articleTitle ? ` (${ex.articleTitle})` : ""}`
              : ex.sourceId;
            const page = formatSourcePageDisplay(ex);
            return `[${label}${page ? ` · ${page}` : ""}]\n${ex.text}`;
          })
          .join("\n\n---\n\n")
      : "No verbatim constitutional provisions were matched in the indexed corpus for this query.";

  const edu = answerDto.educational;
  const educational =
    edu && edu.heading && edu.introduction
      ? {
          heading: edu.heading,
          introduction: edu.introduction,
          protections: (edu.protections ?? []).map((item) => ({
            title: item.title,
            description: item.description,
          })),
          clarificationHeading: edu.clarification_heading ?? null,
          clarificationText: edu.clarification_text ?? null,
          keyTakeaway: edu.key_takeaway ?? null,
          legalContextNote: edu.legal_context_note ?? null,
        }
      : null;

  return {
    articleNumber,
    articleTitle,
    partLabel,
    originalText,
    simpleExplanation: answerDto.text,
    hasSufficientContext: answerDto.has_sufficient_context,
    verbatimExcerpts: excerpts,
    educational,
    relatedArticles: (relevantArticlesDto ?? []).map((rel) => ({
      articleNumber: rel.article_number
        ? formatArticleLabel(rel.article_number)
        : rel.schedule_number
          ? /^schedule\b/i.test(rel.schedule_number)
            ? rel.schedule_number
            : `Schedule ${rel.schedule_number}`
          : rel.appendix_number
            ? /^appendix\b/i.test(rel.appendix_number)
              ? rel.appendix_number
              : `Appendix ${rel.appendix_number}`
            : "Reference",
      title: rel.article_title || rel.unit_type || "Constitutional Provision",
      partNumber: rel.part_number ?? null,
      unitType: rel.unit_type ?? null,
    })),
    judicialInterpretations: [],
    sources: citations.map(citationToSourceReference),
    sourceMetadata: sourceMetadata ?? {},
    limitations: limitations ?? [],
    disclaimer: answerDto.disclaimer,
  };
}

export function mapConstitutionAskResponse(dto: ConstitutionAskResponseDto): {
  conversationId: string;
  message: ChatMessageItem;
  answer: ConstitutionAnswer;
} {
  const citations = (dto.citations ?? []).map(mapCitation);
  const answer = buildConstitutionAnswer({
    answerDto: dto.answer,
    citations,
    relevantArticlesDto: dto.relevant_articles,
    sourceMetadata: dto.source_metadata,
    limitations: dto.limitations,
  });

  const message: ChatMessageItem = {
    id: dto.message.id,
    role: dto.message.role,
    content: dto.message.content,
    timestamp: formatTimestampLabel(dto.message.created_at),
    stage: (dto.message.stage as ConversationStage | undefined) ?? "constitution_answer",
    isEmergency: Boolean(dto.message.is_emergency),
    citations,
    limitations: dto.limitations ?? [],
    constitutionAnswer: answer,
  };

  return {
    conversationId: dto.conversation_id,
    message,
    answer,
  };
}

export function mapConstitutionSearchResponse(
  dto: ConstitutionSearchResponseDto
): ConstitutionSearchHit[] {
  return (dto.results ?? []).map((item) => ({
    sourceId: item.source_id,
    articleNumber: item.article_number ?? null,
    articleTitle: item.article_title ?? null,
    unitType: item.unit_type ?? null,
    partNumber: item.part_number ?? null,
    scheduleNumber: item.schedule_number ?? null,
    appendixNumber: item.appendix_number ?? null,
    excerpt: item.excerpt,
    pageMetadata: {
      source: item.page_metadata?.source,
      pdfStartPage: item.page_metadata?.pdf_start_page ?? null,
      pdfEndPage: item.page_metadata?.pdf_end_page ?? null,
      printedPageRange: item.page_metadata?.printed_page_range ?? null,
    },
    retrievalScore: item.retrieval_score ?? null,
    matchType: item.match_type,
    isSynthetic: item.is_synthetic,
  }));
}

export function mapCaseInformation(dto: CaseInformationDto): CaseInformation {
  return {
    caseCategory: dto.case_category || "General Legal Inquiry",
    incidentDate: dto.incident_date || "Not provided",
    location: dto.location || "Not provided",
    partiesInvolved: dto.parties_involved ?? [],
    extractedFacts: dto.extracted_facts ?? [],
    missingInformation: dto.missing_information ?? [],
    evidenceUploaded: dto.evidence_uploaded ?? [],
    analysisStatus: (dto.analysis_status as CaseStatus) || "Information Required",
    stage: (dto.stage as ConversationStage) || "initial_complaint",
    temporalStatuteGuidance: dto.temporal_statute_guidance,
  };
}

export function mapLegalAssessment(
  dto: LegalAssessmentDto,
  citations: StructuredCitation[]
): LegalAssessment {
  const provisions: LegalProvision[] = (dto.provisions ?? []).map((prov, idx) => ({
    id: `${prov.law_name}-${prov.provision_number}-${idx}`,
    actName: prov.law_name,
    provisionLabel: prov.provision_number,
    summary: prov.title,
    applicabilityNote: prov.applicability_note,
    ipcBnsMappingNote: prov.temporal_note ?? undefined,
  }));

  return {
    complaintSummary: dto.complaint_summary,
    hasSufficientContext: dto.has_sufficient_context,
    provisions,
    applicabilityExplanation: dto.applicability_explanation,
    missingInformation: dto.missing_information ?? [],
    evidenceChecklist: [],
    recommendedNextSteps: dto.recommended_next_steps ?? [],
    legalSources: citations.map(citationToSourceReference),
    ipcBnsTemporalNote: dto.ipc_bns_temporal_note,
    limitations: dto.limitations ?? [],
    disclaimer: dto.disclaimer,
  };
}

export function mapComplaintChatResponse(dto: ComplaintChatResponseDto): {
  conversationId: string;
  message: ChatMessageItem;
  caseInformation: CaseInformation;
  assessment: LegalAssessment;
  citations: StructuredCitation[];
  limitations: string[];
  isEmergency: boolean;
} {
  const citations = (dto.citations ?? []).map(mapCitation);
  const caseInformation = mapCaseInformation(dto.case_information);
  const assessment = mapLegalAssessment(dto.legal_assessment, citations);

  const message: ChatMessageItem = {
    id: dto.message.id,
    role: dto.message.role,
    content: dto.message.content,
    timestamp: formatTimestampLabel(dto.message.created_at),
    stage: (dto.message.stage as ConversationStage | undefined) ?? caseInformation.stage,
    isEmergency: Boolean(dto.is_emergency || dto.message.is_emergency),
    citations,
    limitations: dto.limitations ?? [],
    assessment,
  };

  return {
    conversationId: dto.conversation_id,
    message,
    caseInformation,
    assessment,
    citations,
    limitations: dto.limitations ?? [],
    isEmergency: Boolean(dto.is_emergency),
  };
}

export function mapConversationMessage(
  msg: ConstitutionMessageDto
): ChatMessageItem {
  const citations = (msg.citations ?? []).map(mapCitation);
  const constitutionAnswer = msg.answer
    ? buildConstitutionAnswer({
        answerDto: msg.answer,
        citations,
        relevantArticlesDto: msg.relevant_articles,
        sourceMetadata: msg.source_metadata,
        limitations: msg.limitations,
      })
    : undefined;

  return {
    id: msg.id,
    role: msg.role,
    content: msg.content,
    timestamp: formatTimestampLabel(msg.created_at),
    stage: (msg.stage as ConversationStage | undefined) ?? undefined,
    isEmergency: Boolean(msg.is_emergency),
    citations,
    limitations: msg.limitations ?? [],
    ...(constitutionAnswer ? { constitutionAnswer } : {}),
  };
}

export function mapConversationSummary(
  dto: ConversationSummaryDto
): ConversationSummary {
  const lang = (dto.language || "en") as SupportedLanguage;
  return {
    id: dto.id,
    title: dto.title,
    module: dto.module,
    language: lang,
    updatedAt: formatTimestampLabel(dto.updated_at),
    createdAt: dto.created_at,
    preview: `${dto.module === "constitution" ? "Constitution AI" : "Complaint Assistant"} session (${lang.toUpperCase()})`,
    linkedCaseId: dto.linked_complaint_id ?? undefined,
  };
}

export function mapComplaintCrudToLegalCase(dto: ComplaintCrudDto): LegalCase {
  return {
    id: dto.id,
    title: dto.title,
    category: dto.category,
    createdAt: formatTimestampLabel(dto.created_at),
    updatedAt: formatTimestampLabel(dto.updated_at),
    status: (dto.status as CaseStatus) || "draft",
    summary: dto.description,
    location: dto.location || "Not specified",
    incidentDate: dto.incident_date
      ? formatTimestampLabel(dto.incident_date)
      : "Not specified",
    partiesInvolved: [],
    extractedFacts: [],
    missingInformation: [],
    evidenceCount: 0,
  };
}

export interface BNSCitationDto {
  act_name: string;
  act_number: string;
  chapter_number: string;
  chapter_title: string;
  section_number: string;
  subsection_number?: string | null;
  clause_number?: string | null;
  section_title?: string | null;
  source_page: number;
  source_page_start: number;
  source_page_end: number;
  source_file: string;
  chunk_id: string;
  chunk_index: number;
  chunk_type: string;
  gazette_identifier: string;
  source_sha256: string;
  commencement_status: BNSCommencementStatus;
  commencement_note?: string | null;
  excluded_subsections?: string[];
  excerpt: string;
  statutory_text?: string | null;
  score: number;
  rank: number;
}

export interface BNSRetrievalMetadataDto {
  retrieval_method?: string;
  corpus_chunk_count?: number;
  returned_chunk_count?: number;
  relevance_score?: number;
  abstention_reason?: string | null;
  llm_provider?: string | null;
  llm_model?: string | null;
  corpus_isolated_from_constitution?: boolean;
}

export interface BNSSubsectionExplanationDto {
  label: string;
  summary: string;
  ingredients?: string[];
}

export interface BNSStructuredExplanationDto {
  quick_answer?: string | null;
  statutory_text_summary: string;
  plain_explanation: string;
  subsection_breakdown?: BNSSubsectionExplanationDto[];
  commencement_notice?: string | null;
  key_points?: string[];
  limitations?: string | null;
}

export interface BNSRAGResponseDto {
  question: string;
  answer: string;
  has_sufficient_context: boolean;
  primary_section?: string | null;
  related_sections?: string[];
  citations?: BNSCitationDto[];
  commencement_status: BNSCommencementStatus;
  legal_disclaimer: string;
  retrieval_metadata?: BNSRetrievalMetadataDto;
  warnings?: string[];
  language?: string;
  structured_explanation?: BNSStructuredExplanationDto | null;
}

export interface BNSSearchResponseDto {
  query: string;
  total_results: number;
  has_sufficient_context: boolean;
  primary_section?: string | null;
  related_sections?: string[];
  commencement_status: BNSCommencementStatus;
  retrieval_method: string;
  relevance_score: number;
  results?: BNSCitationDto[];
  warnings?: string[];
  abstention_reason?: string | null;
}

export interface BNSSubsectionCommencementInfoDto {
  subsection: string;
  commencement_status: BNSCommencementStatus;
  effective_date?: string | null;
  notification?: string | null;
  note: string;
}

export interface BNSSectionDetailResponseDto {
  act_name: string;
  act_number: string;
  chapter_number: string;
  chapter_title: string;
  section_number: string;
  section_title?: string | null;
  source_file: string;
  source_page_start: number;
  source_page_end: number;
  gazette_identifier: string;
  source_sha256: string;
  commencement_status: BNSCommencementStatus;
  subsection_commencement?: BNSSubsectionCommencementInfoDto[];
  content: string;
  chunks?: BNSCitationDto[];
  warnings?: string[];
}

export function formatBNSPageRange(startPage: number, endPage: number): string {
  if (!Number.isFinite(startPage) || startPage <= 0) return "PDF page unknown";
  if (Number.isFinite(endPage) && endPage > startPage) {
    return `PDF pages ${startPage}–${endPage}`;
  }
  return `PDF page ${startPage}`;
}

export function getBNSCommencementLabel(
  status: BNSCommencementStatus,
  compact = false
): string {
  if (status === "in_force") {
    return compact ? "In Force" : "In Force (w.e.f. 1 July 2024)";
  }
  if (status === "not_in_force") {
    return compact ? "NOT IN FORCE" : "NOT IN FORCE (S.O. 850(E) Excluded)";
  }
  return compact ? "Status Unverified" : "Commencement Status Unverified";
}

export function formatBNSCitationHeading(cit: BNSCitation): string {
  const sub = cit.subsectionNumber ? `(${cit.subsectionNumber})` : "";
  const cls = cit.clauseNumber ? `(${cit.clauseNumber})` : "";
  const title = cit.sectionTitle ? ` — ${cit.sectionTitle}` : "";
  return `${cit.actName} (${cit.actNumber}) · Section ${cit.sectionNumber}${sub}${cls}${title}`;
}

export function formatBNSCitationCopyText(cit: BNSCitation): string {
  const heading = formatBNSCitationHeading(cit);
  const pages = formatBNSPageRange(cit.sourcePageStart, cit.sourcePageEnd);
  const status = getBNSCommencementLabel(cit.commencementStatus, false);
  return `${heading} | Chapter ${cit.chapterNumber} (${cit.chapterTitle}) | ${pages} | Gazette: ${cit.gazetteIdentifier} | Chunk: ${cit.chunkId} | Status: ${status}`;
}

export function partitionBNSCitations(
  citations: BNSCitation[],
  primarySection: string | null
): { primary: BNSCitation[]; related: BNSCitation[] } {
  if (citations.length === 0) {
    return { primary: [], related: [] };
  }
  const normalizedPrimary = primarySection?.trim();
  if (normalizedPrimary) {
    const primary = citations.filter((c) => c.sectionNumber.trim() === normalizedPrimary);
    if (primary.length > 0) {
      const primaryIds = new Set(primary.map((c) => c.chunkId));
      const related = citations.filter((c) => !primaryIds.has(c.chunkId));
      return { primary, related };
    }
  }
  return { primary: [citations[0]], related: citations.slice(1) };
}

export function mapBNSCitation(dto: BNSCitationDto): BNSCitation {
  return {
    actName: dto.act_name,
    actNumber: dto.act_number,
    chapterNumber: dto.chapter_number,
    chapterTitle: dto.chapter_title,
    sectionNumber: dto.section_number,
    subsectionNumber: dto.subsection_number ?? null,
    clauseNumber: dto.clause_number ?? null,
    sectionTitle: dto.section_title ?? null,
    sourcePage: dto.source_page,
    sourcePageStart: dto.source_page_start,
    sourcePageEnd: dto.source_page_end,
    sourceFile: dto.source_file,
    chunkId: dto.chunk_id,
    chunkIndex: dto.chunk_index,
    chunkType: dto.chunk_type,
    gazetteIdentifier: dto.gazette_identifier,
    sourceSha256: dto.source_sha256,
    commencementStatus: dto.commencement_status,
    commencementNote: dto.commencement_note ?? null,
    excludedSubsections: dto.excluded_subsections ?? [],
    excerpt: dto.excerpt,
    statutoryText: dto.statutory_text ?? null,
    score: dto.score,
    rank: dto.rank,
  };
}

export function mapBNSAskResponse(dto: BNSRAGResponseDto): BNSAnswerResult {
  const meta = dto.retrieval_metadata ?? {};
  const retrievalMetadata: BNSRetrievalMetadata = {
    retrievalMethod: meta.retrieval_method ?? "bns_offline_bm25",
    corpusChunkCount: meta.corpus_chunk_count ?? 0,
    returnedChunkCount: meta.returned_chunk_count ?? (dto.citations?.length ?? 0),
    relevanceScore: meta.relevance_score ?? 0,
    abstentionReason: meta.abstention_reason ?? null,
    llmProvider: meta.llm_provider ?? null,
    llmModel: meta.llm_model ?? null,
    corpusIsolatedFromConstitution: meta.corpus_isolated_from_constitution ?? true,
  };

  const structuredExplanation: BNSStructuredExplanation | null =
    dto.structured_explanation
      ? {
          quickAnswer: dto.structured_explanation.quick_answer ?? null,
          statutoryTextSummary: dto.structured_explanation.statutory_text_summary,
          plainExplanation: dto.structured_explanation.plain_explanation,
          subsectionBreakdown: (dto.structured_explanation.subsection_breakdown ?? []).map(
            (sub) => ({
              label: sub.label,
              summary: sub.summary,
              ingredients: sub.ingredients ?? [],
            })
          ),
          commencementNotice: dto.structured_explanation.commencement_notice ?? null,
          keyPoints: dto.structured_explanation.key_points ?? [],
          limitations: dto.structured_explanation.limitations ?? null,
        }
      : null;

  return {
    question: dto.question,
    answer: dto.answer,
    hasSufficientContext: Boolean(dto.has_sufficient_context),
    primarySection: dto.primary_section ?? null,
    relatedSections: dto.related_sections ?? [],
    citations: (dto.citations ?? []).map(mapBNSCitation),
    commencementStatus: dto.commencement_status,
    legalDisclaimer: dto.legal_disclaimer,
    retrievalMetadata,
    warnings: dto.warnings ?? [],
    language: (dto.language || "en") as SupportedLanguage,
    structuredExplanation,
  };
}

export function mapBNSSearchResponse(dto: BNSSearchResponseDto): BNSSearchResult {
  return {
    query: dto.query,
    totalResults: dto.total_results,
    hasSufficientContext: Boolean(dto.has_sufficient_context),
    primarySection: dto.primary_section ?? null,
    relatedSections: dto.related_sections ?? [],
    commencementStatus: dto.commencement_status,
    retrievalMethod: dto.retrieval_method,
    relevanceScore: dto.relevance_score,
    results: (dto.results ?? []).map(mapBNSCitation),
    warnings: dto.warnings ?? [],
    abstentionReason: dto.abstention_reason ?? null,
  };
}

export function mapBNSSectionDetailResponse(
  dto: BNSSectionDetailResponseDto
): BNSSectionDetail {
  const subsectionCommencement: BNSSubsectionCommencementInfo[] = (
    dto.subsection_commencement ?? []
  ).map((item) => ({
    subsection: item.subsection,
    commencementStatus: item.commencement_status,
    effectiveDate: item.effective_date ?? null,
    notification: item.notification ?? null,
    note: item.note,
  }));

  return {
    actName: dto.act_name,
    actNumber: dto.act_number,
    chapterNumber: dto.chapter_number,
    chapterTitle: dto.chapter_title,
    sectionNumber: dto.section_number,
    sectionTitle: dto.section_title ?? null,
    sourceFile: dto.source_file,
    sourcePageStart: dto.source_page_start,
    sourcePageEnd: dto.source_page_end,
    gazetteIdentifier: dto.gazette_identifier,
    sourceSha256: dto.source_sha256,
    commencementStatus: dto.commencement_status,
    subsectionCommencement,
    content: dto.content,
    chunks: (dto.chunks ?? []).map(mapBNSCitation),
    warnings: dto.warnings ?? [],
  };
}
