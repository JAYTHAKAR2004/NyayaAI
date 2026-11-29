import {
  CaseInformation,
  ConstitutionAnswer,
  ConversationSummary,
  LegalAssessment,
  LegalCase,
  LegalDocument,
} from "@/types";

/**
 * Demonstration data ONLY.
 * Kept strictly separate from backend API services.
 * Does NOT fabricate real legal advice, statutory sections, or OCR completion.
 */

export const DEMO_CASES: LegalCase[] = [
  {
    id: "demo-case-001",
    title: "Residential Security Deposit Non-Refund",
    category: "Property & Tenancy",
    createdAt: "2026-11-20",
    updatedAt: "2026-11-27",
    status: "Information Required",
    summary:
      "Demonstration sample: Tenant vacated leased residential premises after notice period; landlord has not refunded the refundable security deposit.",
    location: "Pune, Maharashtra",
    incidentDate: "2026-10-31",
    partiesInvolved: ["Tenant (Complainant)", "Property Owner / Landlord"],
    extractedFacts: [
      "11-month leave and license agreement executed (demo sample)",
      "Written vacation notice provided 30 days in advance",
      "Keys handed over with signed handover acknowledgment",
    ],
    missingInformation: [
      "Copy of registered/stamped rental agreement",
      "Bank transfer receipt of original security deposit",
      "Written communication or follow-up messages with landlord",
    ],
    evidenceCount: 2,
    conversationId: "demo-conv-001",
    isDemoData: true,
  },
  {
    id: "demo-case-002",
    title: "Unauthorized UPI & Online Payment Fraud",
    category: "Cybercrime & Financial",
    createdAt: "2026-11-18",
    updatedAt: "2026-11-26",
    status: "Active",
    summary:
      "Demonstration sample: User reported fraudulent online debit transactions following a spoofed customer support call.",
    location: "Bengaluru, Karnataka",
    incidentDate: "2026-11-17",
    partiesInvolved: ["Account Holder (Complainant)", "Unknown Fraudster"],
    extractedFacts: [
      "Multiple unauthorized UPI debits reported within 20 minutes",
      "Bank helpline notified on the same day",
    ],
    missingInformation: [
      "Official bank transaction reference numbers (UTR)",
      "Acknowledgement number from National Cyber Crime Portal (if filed)",
    ],
    evidenceCount: 3,
    conversationId: "demo-conv-002",
    isDemoData: true,
  },
  {
    id: "demo-case-003",
    title: "Defective Appliance & Warranty Service Refusal",
    category: "Consumer Protection",
    createdAt: "2026-11-12",
    updatedAt: "2026-11-24",
    status: "Draft Generated",
    summary:
      "Demonstration sample: Newly purchased home appliance stopped functioning within warranty; service center declined repair without valid cause.",
    location: "Ahmedabad, Gujarat",
    incidentDate: "2026-11-05",
    partiesInvolved: ["Consumer (Complainant)", "Retailer & Authorized Service Center"],
    extractedFacts: [
      "Tax invoice available with 12-month manufacturer warranty",
      "Three service tickets logged without resolution",
    ],
    missingInformation: ["Formal escalation email to manufacturer grievance officer"],
    evidenceCount: 2,
    conversationId: "demo-conv-003",
    isDemoData: true,
  },
  {
    id: "demo-case-004",
    title: "Ancestral Agricultural Plot Boundary Dispute",
    category: "Land & Property",
    createdAt: "2026-11-02",
    updatedAt: "2026-11-19",
    status: "Analysis Pending",
    summary:
      "Demonstration sample: Disagreement with neighboring plot owner regarding boundary demarcation on family agricultural land.",
    location: "Jaipur, Rajasthan",
    incidentDate: "2026-10-15",
    partiesInvolved: ["Co-owners (Family)", "Adjacent Plot Holder"],
    extractedFacts: [
      "Revenue record extract available with family",
      "Informal village-level discussion did not resolve demarcation",
    ],
    missingInformation: [
      "Certified copy of latest land survey map",
      "Date of previous official measurement (if any)",
    ],
    evidenceCount: 1,
    isDemoData: true,
  },
  {
    id: "demo-case-005",
    title: "Unpaid Freelance Consulting Invoice",
    category: "Contract & Civil",
    createdAt: "2026-10-10",
    updatedAt: "2026-10-28",
    status: "Archived",
    summary:
      "Demonstration sample: Client delayed payment beyond agreed 30-day invoice cycle after final project deliverables were accepted.",
    location: "Mumbai, Maharashtra",
    incidentDate: "2026-09-25",
    partiesInvolved: ["Independent Consultant", "Client Company"],
    extractedFacts: [
      "Signed service agreement with milestone schedule",
      "Email confirmation of deliverable acceptance",
    ],
    missingInformation: [],
    evidenceCount: 4,
    isDemoData: true,
  },
];

export const DEMO_CONVERSATIONS: ConversationSummary[] = [
  {
    id: "demo-conv-001",
    title: "Security deposit not returned after lease end",
    module: "complaint",
    updatedAt: "2 hours ago",
    preview: "Clarifying rental agreement registration and handover proof...",
    messageCount: 6,
    linkedCaseId: "demo-case-001",
    isDemoData: true,
  },
  {
    id: "demo-conv-002",
    title: "Reporting unauthorized UPI transfer fraud",
    module: "complaint",
    updatedAt: "Yesterday",
    preview: "Organizing transaction timeline and cybercrime portal checklist...",
    messageCount: 9,
    linkedCaseId: "demo-case-002",
    isDemoData: true,
  },
  {
    id: "demo-conv-003",
    title: "Article 21 — Right to Life and Personal Liberty",
    module: "constitution",
    updatedAt: "2 days ago",
    preview: "Exploring constitutional text and judicial interpretation scope...",
    messageCount: 4,
    isDemoData: true,
  },
  {
    id: "demo-conv-004",
    title: "Fundamental Rights vs Directive Principles (DPSP)",
    module: "constitution",
    updatedAt: "4 days ago",
    preview: "Comparing Part III enforceability with Part IV governance principles...",
    messageCount: 5,
    isDemoData: true,
  },
];

export const DEMO_DOCUMENTS: LegalDocument[] = [
  {
    id: "demo-doc-001",
    name: "Leave_and_License_Agreement_Sample.pdf",
    fileType: "application/pdf",
    sizeBytes: 1482900,
    uploadedAt: "2026-11-21",
    status: "Uploaded (Awaiting Backend OCR)",
    linkedCaseTitle: "Residential Security Deposit Non-Refund",
    isDemoData: true,
  },
  {
    id: "demo-doc-002",
    name: "Bank_Statement_Extract_Nov2026.pdf",
    fileType: "application/pdf",
    sizeBytes: 642100,
    uploadedAt: "2026-11-19",
    status: "Queued for Processing",
    linkedCaseTitle: "Unauthorized UPI & Online Payment Fraud",
    isDemoData: true,
  },
  {
    id: "demo-doc-003",
    name: "Appliance_Tax_Invoice_Warranty.jpg",
    fileType: "image/jpeg",
    sizeBytes: 412800,
    uploadedAt: "2026-11-14",
    status: "Uploaded (Awaiting Backend OCR)",
    linkedCaseTitle: "Defective Appliance & Warranty Service Refusal",
    isDemoData: true,
  },
];

export const DEMO_CASE_INFORMATION: CaseInformation = {
  caseCategory: "Property & Tenancy (Demo Sample)",
  incidentDate: "2026-10-31 (Demo)",
  location: "Pune, Maharashtra (Demo)",
  partiesInvolved: ["Tenant (User)", "Property Owner / Landlord"],
  extractedFacts: [
    "Residential lease concluded after notice period (sample entry)",
    "Refundable security deposit remains unpaid beyond agreed handover",
  ],
  missingInformation: [
    "Copy of signed rental/leave-and-license agreement",
    "Proof of original deposit payment (UTR / bank receipt)",
    "Written demand or follow-up correspondence",
  ],
  evidenceUploaded: ["Leave_and_License_Agreement_Sample.pdf (Pending OCR)"],
  analysisStatus: "Information Required",
  stage: "information_collection",
  isDemoData: true,
};

export const DEMO_LEGAL_ASSESSMENT_TEMPLATE: LegalAssessment = {
  complaintSummary:
    "Demonstration preview of how NyayaAI structures a preliminary assessment once the FastAPI backend and verified Indian legal corpus are connected. No live legal analysis has been performed in this offline preview.",
  provisions: [
    {
      id: "demo-prov-1",
      actName: "Applicable Indian Statute (Retrieved by Backend RAG)",
      provisionLabel: "Statutory Provision Placeholder — Backend Required",
      summary:
        "When connected to the FastAPI backend, NyayaAI retrieves verified sections from the indexed Indian legal corpus (e.g., BNS/IPC, BNSS/CrPC, or relevant civil/consumer statutes) and validates citations before display.",
      applicabilityNote:
        "Element-by-element applicability mapping will populate here after fact extraction and temporal rules screening complete on the server.",
      ipcBnsMappingNote:
        "IPC ↔ BNS statutory correspondence is computed by the backend temporal & mapping engine based on incident date.",
      source: {
        id: "demo-src-1",
        title: "Official Statutory Source Link (Populated by Backend Citation Verifier)",
        authority: "India Code / Official Gazette (Pending Backend)",
        isDemoPlaceholder: true,
      },
      isDemoPlaceholder: true,
    },
  ],
  applicabilityExplanation:
    "This section displays the backend's structured reasoning explaining why each retrieved provision may be relevant to your stated facts, along with confidence boundaries and limitations.",
  missingInformation: [
    "Exact date of incident / cause of action (required for limitation & IPC/BNS applicability)",
    "Documentary proof of transaction or agreement",
    "Details of prior written notices or complaints filed",
  ],
  evidenceChecklist: [
    {
      id: "ev-1",
      label: "Primary Agreement or Transaction Record",
      description: "Signed contract, invoice, receipt, or official communication establishing the relationship.",
      collected: false,
      priority: "High",
    },
    {
      id: "ev-2",
      label: "Chronological Communication Log",
      description: "Emails, messages, or written notices exchanged between parties with visible dates.",
      collected: false,
      priority: "High",
    },
    {
      id: "ev-3",
      label: "Identity & Proof of Loss / Harm",
      description: "Bank statements, photographs, or acknowledgment slips supporting the claimed grievance.",
      collected: false,
      priority: "Medium",
    },
  ],
  recommendedNextSteps: [
    "Organize all supporting documents in chronological order before consulting an advocate.",
    "Preserve digital communications (emails, messages, receipts) without alteration.",
    "Consult a qualified advocate enrolled with a State Bar Council for case-specific legal advice.",
  ],
  legalSources: [
    {
      id: "src-placeholder-1",
      title: "Verified Statutory & Case-Law Citations",
      authority: "Populated automatically when FastAPI RAG & Citation Verification service is connected",
      isDemoPlaceholder: true,
    },
  ],
  complaintDraft: {
    title: "Structured Complaint Draft (Template Preview)",
    recipientPlaceholder: "[Appropriate Authority / Forum — To be verified with a qualified advocate]",
    body: "Subject: [Summary of Grievance — Generated by Backend]\n\n1. Details of Complainant: [Name, Address, Contact]\n2. Details of Opposite Party: [Name, Address]\n3. Statement of Facts: [Chronological facts extracted during intake]\n4. Supporting Documents Enclosed: [Evidence checklist items]\n5. Relief / Action Requested: [Preliminary request for review]\n\nNote: This is a structural preview only. Always review any draft with a qualified advocate before submission.",
    requiresAdvocateReview: true,
  },
  isDemoPreview: true,
};

export const DEMO_CONSTITUTION_PREVIEW: ConstitutionAnswer = {
  articleNumber: "Article [Demo Preview]",
  articleTitle: "Structured Constitutional Explanation Preview",
  originalText:
    "[Demonstration Placeholder] When connected to the NyayaAI FastAPI backend, the exact, verbatim text of the requested Article from the Constitution of India will be retrieved from the verified constitutional corpus and displayed here, strictly separated from commentary.",
  simpleExplanation:
    "This section presents a clear, accessible explanation in plain language so citizens, students, and researchers can understand the scope, purpose, and practical meaning of the constitutional provision.",
  relatedArticles: [
    { articleNumber: "Related Article 1", title: "Linked via backend constitutional graph" },
    { articleNumber: "Related Article 2", title: "Cross-referenced by Constitution Q&A workflow" },
  ],
  judicialInterpretations: [
    {
      caseName: "Landmark Supreme Court Interpretation (Pending Backend Retrieval)",
      summary:
        "Verified judicial interpretations and constitutional bench principles will be retrieved and citation-checked by the backend RAG service.",
      note: "Judicial interpretations are always visually separated from the original constitutional text.",
    },
  ],
  sources: [
    {
      id: "const-src-demo",
      title: "Constitution of India — Official Legislative Department Corpus",
      authority: "Ministry of Law and Justice, Government of India (Pending Backend Connection)",
      isDemoPlaceholder: true,
    },
  ],
  isDemoPreview: true,
};

export const COMPLAINT_SUGGESTED_PROMPTS = [
  "I have a land or property dispute.",
  "Someone has cheated me financially.",
  "I want to understand my legal rights.",
  "I want to report cybercrime.",
  "I am facing harassment or threats.",
];

export const CONSTITUTION_SUGGESTED_QUESTIONS = [
  "Explain Article 14.",
  "What is Article 21?",
  "What are Fundamental Rights?",
  "Explain Article 32.",
  "What is the difference between Fundamental Rights and DPSP?",
];

export const EMERGENCY_KEYWORDS = [
  "suicide",
  "kill me",
  "attacking me",
  "immediate danger",
  "physical violence right now",
  "domestic violence right now",
  "being threatened right now",
  "weapon",
  "kidnap",
  "assault right now",
  "emergency",
  "help me now",
  "life threat",
];

