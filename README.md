# NyayaAI — AI-Powered Indian Legal Assistance Platform

> **Making Indian legal information more accessible, understandable and traceable.**

NyayaAI is an AI-powered Indian Legal Intelligence Platform designed to help citizens, students, and researchers organize legal facts, explore potentially applicable Indian statutory provisions, and study the Constitution of India through citation-grounded Retrieval-Augmented Generation (RAG).

### Problem Statement & Objectives

Navigating Indian law is challenging for non-lawyers due to statutory complexity, fragmented official sources, and major legislative transitions such as the enactment of the Bharatiya Nyaya Sanhita (BNS), 2023 alongside the historical Indian Penal Code (IPC), 1860. NyayaAI addresses this gap with the following objectives:

- **Structured Legal Intake:** Help users articulate legal grievances in natural language and organize case facts systematically.
- **Constitutional Literacy:** Provide an accessible, Article-by-Article study companion grounded in the official text of the Constitution of India.
- **Traceability via RAG:** Combine hybrid lexical and semantic retrieval with citation verification so legal responses remain grounded in official Indian legal sources rather than unverified LLM outputs.
- **Preliminary Preparation:** Assist users in preparing evidence checklists and preliminary complaint drafts for review with a qualified advocate.

> **Important Scope Notice:** NyayaAI is designed to assist users in understanding legal information and preparing preliminary complaint drafts. **It is not a law firm and does not replace a qualified advocate.**

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features & Implementation Status](#key-features--implementation-status)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [AI and RAG Pipeline](#ai-and-rag-pipeline)
- [Legal Knowledge Base & Official Data Sources](#legal-knowledge-base--official-data-sources)
- [Project Directory Structure](#project-directory-structure)
- [Installation & Setup Instructions (Windows PowerShell)](#installation--setup-instructions-windows-powershell)
- [Environment Configuration](#environment-configuration)
- [API Documentation (Proposed)](#api-documentation-proposed)
- [Database Design](#database-design)
- [Safety, Security & Privacy](#safety-security--privacy)
- [Legal Limitations & Disclaimer](#legal-limitations--disclaimer)
- [Testing & Evaluation Plan](#testing--evaluation-plan)
- [Development Roadmap](#development-roadmap)
- [Future Enhancements](#future-enhancements)
- [Academic Project Information](#academic-project-information)
- [Contribution Guidelines](#contribution-guidelines)
- [License](#license)

---

## Project Overview

NyayaAI is structured around two clearly separated AI modules. Currently, the **Next.js frontend user interfaces and API service abstractions** for both modules are implemented, while the **FastAPI backend workflows, RAG services, and databases** are scaffolded and planned for upcoming phases.

### Module 1: AI Legal Complaint Assistant

The AI Legal Complaint Assistant guides users through a multi-stage legal understanding workflow (planned backend orchestration; UI workspace implemented at [`frontend/src/app/complaint/page.tsx`](frontend/src/app/complaint/page.tsx)):

1. User describes a legal problem in natural language.
2. System checks for emergencies and out-of-scope requests via rule-based routing.
3. System extracts relevant facts from the user's narrative.
4. System identifies missing information required for legal screening.
5. System asks structured follow-up questions (bounded to avoid endless loops).
6. System classifies potential legal tracks (multi-label):
   - **Criminal**
   - **Civil**
   - **Revenue**
7. System identifies the relevant jurisdiction and incident date.
8. System checks the applicability of relevant legislation using a temporal rules engine.
9. System retrieves relevant statutory provisions and judgments from verified sources.
10. System evaluates statutory ingredients against available facts.
11. System validates legal citations against the indexed corpus.
12. System provides preliminary guidance, an evidence checklist, and a structured complaint draft for user and advocate review.

**Fact Integrity Requirement:** The platform is designed to explicitly distinguish between:
- **User-reported facts**
- **AI-extracted facts**
- **Inferences**
- **Unknown / missing information**
- **Available evidence**

The system must never fabricate facts, witnesses, dates, documents, or statutory provisions.

### Module 2: Indian Constitution AI Tutor

The Indian Constitution AI Tutor provides a dedicated constitutional study interface (UI workspace implemented at [`frontend/src/app/constitution/page.tsx`](frontend/src/app/constitution/page.tsx); backend RAG pipeline planned):

- Constitutional question answering grounded in official constitutional text.
- Article-based retrieval and topic lookup.
- Verbatim **Original Constitutional Text** displayed separately from commentary.
- Plain-language explanations for citizens, students, and researchers.
- Cross-referenced **Related Articles** and provisions.
- Visually separated **Relevant Judicial Interpretations**.
- Verifiable legal references and source citations.

---

## Key Features & Implementation Status

Status reflects the actual inspected codebase as of the current repository state.

### Legal Complaint Assistance

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Natural-language complaint intake UI | **Implemented** | Frontend workspace (`/complaint`) with suggested prompts and attachments UI |
| Client-side emergency keyword guardrail (India 112) | **Implemented** | Prominent emergency banner with 112 / 100 / 1091 numbers |
| Case analysis side panel & 6-stage progress tracker | **Implemented** | UI component with clearly labelled demonstration state |
| 8-section structured legal assessment viewer | **Implemented** | UI layout & interactive evidence checklist ready for backend payloads |
| Structured fact extraction & follow-up orchestration | **Planned** | Backend workflow (`backend/app/workflows/complaint/`) not yet implemented |
| Multi-label legal classification (Criminal / Civil / Revenue) | **Planned** | Backend service planned |
| Date-aware legislation selection (IPC / BNS temporal engine) | **Planned** | Backend service planned |
| Legal provision retrieval & statutory applicability assessment | **Planned** | Requires RAG pipeline & verified legal corpus |
| Citation verification & complaint draft generation | **Planned** | Backend validation & draft service planned |

### Constitutional Learning

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Constitution AI chat & Article lookup UI | **Implemented** | Dedicated frontend workspace (`/constitution`) |
| 7-section structured Article answer viewer | **Implemented** | Separates Original Constitutional Text from Judicial Interpretations |
| Article-based retrieval & grounded Q&A | **Planned** | Backend workflow (`backend/app/workflows/constitution/`) not yet implemented |
| Related provisions & judicial interpretation retrieval | **Planned** | Requires indexed constitutional & case-law corpus |
| Source-grounded citation verification | **Planned** | Backend citation verifier planned |

### Platform Capabilities

| Feature | Status | Notes |
| :--- | :--- | :--- |
| Responsive LegalTech UI (Landing, Dashboard, Cases, Documents, History, Settings) | **Implemented** | Next.js 16 App Router + Tailwind CSS v4 + Lucide icons |
| Centralized frontend API service layer (`frontend/src/services/`) | **Implemented** | Fetch-based client configured via `NEXT_PUBLIC_API_URL` with offline handling |
| Case management & detail views (`/cases`, `/cases/[id]`) | **In Progress** | Frontend CRUD UI & filtering implemented with demo data; backend persistence planned |
| Document Center drag-and-drop UI (`/documents`) | **In Progress** | Frontend upload UI, privacy notice & honest OCR status implemented; backend OCR planned |
| User authentication (JWT / RBAC) | **Planned** | Login UI scaffolded (`/login`); FastAPI auth endpoints not yet implemented |
| Conversation history persistence | **Planned** | History UI implemented (`/history`); PostgreSQL persistence planned |
| Audit logging & encrypted private storage | **Planned** | Backend infrastructure planned |

---

## System Architecture

> **Note:** The architecture below represents the **intended full-stack system architecture (v1.1)**. Currently, the Presentation Layer (`frontend/`) is implemented, while the Backend, AI Orchestration, RAG, Data, and Infrastructure layers are scaffolded for upcoming development phases.

### Visual Architecture Diagram (v1.1)

![NyayaAI System Architecture v1.1](./NyayaAI%20System%20Architecture%20v1.1.png)

### Architectural Layers

1. **Presentation Layer (`frontend/`):** Next.js (App Router), React, TypeScript, and Tailwind CSS providing dual chat workspaces (Complaint Assistant and Constitution Q&A), case dashboard, document upload center, and privacy controls.
2. **Backend Layer (`backend/`):** Python and FastAPI exposing versioned REST APIs (`/api/v1`) with JWT/RBAC authentication, Pydantic request validation, intent routing, rate limiting, and audit logging.
3. **AI Orchestration Layer (`backend/app/workflows/`):** Multi-stage workflows separating Emergency Handling, Complaint Intelligence, Constitution Q&A, and Out-of-Scope redirection, supported by shared guardrails and validation services.
4. **Legal Intelligence & RAG Layer (`backend/app/rag/`, `ml/`):** Query preprocessing, BGE multilingual embeddings, ChromaDB vector search, BM25 lexical search, Reciprocal Rank Fusion (RRF), optional cross-encoder reranking, grounded context construction, Google Gemini LLM generation (via a provider-independent interface), applicability validation, and citation verification.
5. **Data Layer:** PostgreSQL for relational application data, ChromaDB for vector embeddings, BM25 lexical index, official versioned legal corpus, and encrypted private file storage for user-uploaded documents.
6. **Infrastructure Layer (`infrastructure/`):** Docker, Docker Compose, and Nginx reverse proxy for containerization and traffic routing.

### Mermaid System Architecture Diagram (Intended)

```mermaid
flowchart TB
    subgraph Users["Users"]
        U1["Citizens / Students / Researchers"]
    end

    subgraph Presentation["1. Presentation Layer — Next.js (Implemented)"]
        FE_C["Complaint Assistant UI"]
        FE_K["Constitution AI UI"]
        FE_D["Dashboard, Cases & Documents UI"]
    end

    subgraph Infra["6. Infrastructure Layer (Planned)"]
        NGX["Nginx Reverse Proxy / Docker"]
    end

    subgraph Backend["2. Backend Layer — FastAPI (Planned)"]
        AUTH["Auth (JWT/RBAC) & Pydantic Validation"]
        ROUTER["Intent & Safety Router"]
        AUDIT["Rate Limiting & Audit Logging"]
    end

    subgraph Orchestration["3. AI Orchestration Layer (Planned)"]
        EMERG["Emergency Route (Rule-Based: 112 / 100 / 1091)"]
        COMP["Complaint Intelligence Workflow"]
        CONST["Constitution Q&A Workflow"]
        OOS["Out-of-Scope Polite Redirect"]
    end

    subgraph RAG["4. Legal Intelligence & RAG Layer (Planned)"]
        EMB["BGE Multilingual Embeddings"]
        HYB["Hybrid Retrieval: ChromaDB + BM25 + RRF"]
        RRK["Optional Cross-Encoder Reranking"]
        LLM["Google Gemini LLM (Provider-Independent Interface)"]
        VER["Applicability, Temporal Rules & Citation Verification"]
    end

    subgraph Data["5. Data Layer (Planned)"]
        PG[("PostgreSQL\nUsers, Cases, Chats, Audits")]
        CHROMA[("ChromaDB\nLegal Vector Embeddings")]
        BM25[("BM25 Index\nLexical Search")]
        FS[("Private Encrypted Storage\nUser Documents & OCR")]
    end

    U1 --> Presentation
    Presentation --> NGX --> AUTH --> ROUTER
    AUTH --> AUDIT
    ROUTER --> EMERG
    ROUTER --> COMP
    ROUTER --> CONST
    ROUTER --> OOS

    COMP --> RAG
    CONST --> RAG

    EMB --> HYB --> RRK --> LLM --> VER
    HYB <--> CHROMA
    HYB <--> BM25
    Backend <--> PG
    Backend <--> FS
```

---

## Technology Stack

| Layer | Technology | Purpose | Repository Status |
| :--- | :--- | :--- | :--- |
| Frontend | Next.js (`16.4.6`) | Web application (App Router + Turbopack) | Installed & Implemented |
| UI Library | React (`19.3.0`) & Lucide React | Component architecture and icons | Installed & Implemented |
| Language | TypeScript (`^5`) | Type-safe frontend development | Installed & Implemented |
| Styling | Tailwind CSS (`4.3.3`) | Responsive LegalTech UI styling | Installed & Implemented |
| Backend | FastAPI | Versioned REST API (`/api/v1`) | Planned (scaffolded) |
| Backend language | Python | AI orchestration and backend logic | Planned (scaffolded) |
| Relational database | PostgreSQL | Users, cases, chats, drafts, and audit logs | Planned |
| Vector database | ChromaDB | Semantic retrieval over legal corpus | Planned |
| Embeddings | BGE multilingual | Multilingual semantic text embeddings | Planned |
| Keyword retrieval | BM25 | Exact statutory section & lexical search | Planned |
| Retrieval fusion | Reciprocal Rank Fusion (RRF) | Combining semantic and lexical rankings | Planned |
| LLM | Google Gemini | Context-grounded language generation | Planned |
| Document processing | PyMuPDF | PDF text extraction | Planned |
| OCR | OCR technology (e.g., Tesseract / PaddleOCR) | Scanned legal document text extraction | Planned |
| Containerization | Docker & Docker Compose | Service packaging and local orchestration | Planned (scaffolded) |
| Reverse proxy | Nginx | Traffic routing and TLS termination | Planned (scaffolded) |

**Orchestration & Extensibility Notes:**
- **LangChain** may be used for RAG and LLM orchestration, with **LangGraph** as an optional future tool for stateful multi-step agent workflows.
- **ChromaDB** is the selected vector database for semantic search.
- **Google Gemini** will be integrated behind a provider-independent LLM interface so the underlying model provider can be swapped without rewriting core workflows.

---

## AI and RAG Pipeline

The planned Retrieval-Augmented Generation (RAG) pipeline grounds legal responses in verified Indian legal texts:

1. User submits a legal query (complaint detail or constitutional question).
2. Query preprocessing and normalization (including language detection and PII masking).
3. Generate semantic embeddings using **BGE multilingual** embeddings.
4. Perform semantic vector retrieval using **ChromaDB**.
5. Perform lexical keyword retrieval using **BM25** (preserving exact Article and Section references).
6. Combine semantic and lexical rankings using **Reciprocal Rank Fusion (RRF)**.
7. Optionally rerank top candidate passages using a **cross-encoder**.
8. Construct a structured context block containing verbatim legal provisions and source metadata.
9. Pass the grounded context to the **Google Gemini** model through a provider-independent interface.
10. Generate a structured answer strictly from retrieved information.
11. Run **citation and article verification** against the indexed corpus (with bounded repair or fallback if verification fails).
12. Return the grounded answer with traceable references and disclaimers.

> **Anti-Hallucination Principle:** The LLM must **not** independently invent legal provisions, statutory section numbers, case names, or citations. Unverified references must be rejected or flagged before reaching the user.

### Mermaid RAG Pipeline Diagram (Planned)

```mermaid
flowchart LR
    Q["1. User Legal Query"] --> PRE["2. Preprocessing,\nLanguage & PII Masking"]
    PRE --> EMB["3. BGE Multilingual\nEmbeddings"]
    PRE --> BM25["5. BM25 Lexical\nRetrieval"]
    EMB --> CHROMA["4. ChromaDB Semantic\nRetrieval"]
    CHROMA --> RRF["6. Reciprocal Rank\nFusion (RRF)"]
    BM25 --> RRF
    RRF --> RERANK["7. Optional Cross-Encoder\nReranking"]
    RERANK --> CTX["8. Context Assembly\n(Verbatim Text + Metadata)"]
    CTX --> LLM["9-10. Gemini LLM\n(Grounded Generation)"]
    LLM --> VER["11. Citation & Provision\nVerification"]
    VER --> OUT["12. Traceable Response\nwith Source Links"]
```

---

## Legal Knowledge Base & Official Data Sources

### Intended Official Sources

| Official Source | URL | Purpose |
| :--- | :--- | :--- |
| India Code | https://www.indiacode.nic.in/ | Authoritative repository of Central and State Acts of India |
| Legislative Department, Ministry of Law and Justice | https://legislative.gov.in/ | Official text of the Constitution of India and legislative updates |
| e-Gazette of India | https://egazette.gov.in/ | Official commencement notifications, amendments, and statutory rules |
| Supreme Court of India | https://www.sci.gov.in/ | Verified Supreme Court judgments and constitutional bench decisions |
| Official High Court Websites | Respective State High Court portals | Verified jurisdiction-specific High Court judgments |

### Intended Legal Corpus

- Constitution of India
- Indian Penal Code (IPC), 1860
- Bharatiya Nyaya Sanhita (BNS), 2023
- Code of Criminal Procedure (CrPC), 1973
- Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023
- Indian Evidence Act, 1872
- Bharatiya Sakshya Adhiniyam (BSA), 2023
- Other relevant Central and State legislation
- Verified Supreme Court and High Court judgments

### Legal Document Ingestion Workflow (Planned)

```text
Official Sources -> Document Extraction -> Text Cleaning -> Section/Chapter Structuring -> Metadata Extraction -> Version Validation -> Chunking -> Embedding Generation -> ChromaDB Indexing -> BM25 Indexing
```

### Mandatory Legal Metadata

Every ingested statutory or constitutional unit must preserve:
- Act name
- Section or Article number
- Original legal text
- Source URL
- Publication information
- Effective date
- Amendment information
- Version information
- Last verification date

### Temporal Legal Accuracy (IPC vs. BNS)

**Temporal legal accuracy is mandatory.** The Indian Penal Code, 1860 (IPC) and the Bharatiya Nyaya Sanhita, 2023 (BNS) must **not** be treated as interchangeable. The BNS came into force on **1 July 2024**, subject to applicable transitional and savings provisions. Historical incidents, continuing offences, and earlier proceedings may still require reference to the IPC and corresponding prior procedural/evidence statutes. Section correspondences and commencement rules must always be verified against official gazette and legislative records rather than assumed or invented.

---

## Project Directory Structure

The tree below reflects the **actual inspected directory structure** of this repository:

```text
NyayaAI/
├── README.md                                  # Project documentation
├── NyayaAI System Architecture v1.1.png       # System architecture diagram
│
├── frontend/                                  # Next.js 16 + TypeScript + Tailwind CSS (Implemented)
│   ├── public/                                # Static SVG assets
│   ├── src/
│   │   ├── app/                               # App Router pages
│   │   │   ├── page.tsx                       # Landing page (/)
│   │   │   ├── dashboard/page.tsx             # Overview dashboard (/dashboard)
│   │   │   ├── complaint/page.tsx             # Module 1: Complaint Assistant (/complaint)
│   │   │   ├── constitution/page.tsx          # Module 2: Constitution AI (/constitution)
│   │   │   ├── cases/
│   │   │   │   ├── page.tsx                   # Case management (/cases)
│   │   │   │   └── [id]/page.tsx              # Case details (/cases/[id])
│   │   │   ├── documents/page.tsx             # Document Center (/documents)
│   │   │   ├── history/page.tsx               # Chat History (/history)
│   │   │   ├── settings/page.tsx              # Settings (/settings)
│   │   │   ├── login/page.tsx                 # Login screen (/login)
│   │   │   ├── layout.tsx                     # Root layout
│   │   │   └── globals.css                    # Design tokens & global styles
│   │   ├── components/                        # Modular React components
│   │   │   ├── chat/                          # ChatInput, ChatMessage, SuggestedPrompt
│   │   │   ├── common/                        # DisclaimerBanner, BackendStatusBanner, ConfirmationModal, EmptyState, LoadingIndicator, StatusBadge
│   │   │   ├── complaint/                     # CaseInformationPanel, LegalAssessmentView, LegalProvisionCard, CitationCard, EvidenceChecklist, EmergencyGuidanceBanner
│   │   │   ├── constitution/                  # ConstitutionAnswerCard
│   │   │   ├── dashboard/                     # DashboardCard
│   │   │   ├── documents/                     # DocumentUpload
│   │   │   ├── layout/                        # AppShell, Footer
│   │   │   └── navigation/                    # Navbar, Sidebar
│   │   ├── data/                              # Isolated demonstration data (demoData.ts)
│   │   ├── services/                          # Centralized API client & module services
│   │   └── types/                             # Shared TypeScript interfaces
│   ├── .gitignore
│   ├── eslint.config.mjs
│   ├── next.config.ts
│   ├── package.json
│   └── tsconfig.json
│
├── backend/                                   # FastAPI backend (Scaffolded — implementation planned)
│   ├── app/
│   │   ├── api/v1/                            # Planned REST API routers
│   │   ├── core/                              # Planned config, security, logging
│   │   ├── db/                                # Planned database sessions & migrations
│   │   ├── models/                            # Planned ORM models
│   │   ├── rag/                               # Planned retrieval & verification modules
│   │   ├── schemas/                           # Planned Pydantic schemas
│   │   ├── services/                          # Planned business services
│   │   ├── workflows/
│   │   │   ├── complaint/                     # Planned Complaint Intelligence workflow
│   │   │   └── constitution/                  # Planned Constitution Q&A workflow
│   │   └── main.py                            # Placeholder (currently empty)
│   ├── tests/                                 # Planned backend tests
│   ├── .env.example                           # Placeholder (currently empty)
│   └── requirements.txt                       # Placeholder (currently empty)
│
├── datasets/                                  # Planned legal corpus storage (scaffolded)
│   ├── raw/
│   ├── processed/
│   └── metadata/
│
├── scripts/
│   └── ingestion/                             # Planned ingestion scripts (scaffolded)
│
├── ml/                                        # Planned ML & evaluation experiments (scaffolded)
│   ├── embeddings/
│   ├── retrieval/
│   └── evaluation/
│
├── infrastructure/                            # Planned container & proxy configs (scaffolded)
│   ├── docker/
│   └── nginx/
│
├── documentation/                             # Additional technical docs (scaffolded)
│   ├── api/
│   ├── architecture/
│   └── datasets/
│
└── tests/                                     # Planned end-to-end tests (scaffolded)
```

---

## Installation & Setup Instructions (Windows PowerShell)

All commands below use **Windows PowerShell** syntax.

### Prerequisites

- **Node.js** (v20+ recommended) and **npm**
- **Python** (3.11+ recommended, for upcoming backend development)
- **Git**
- **PostgreSQL** (required once backend persistence is implemented)
- **Docker Desktop** (optional, for planned containerized deployment)

### 1. Clone the Repository

```powershell
git clone https://github.com/JAYTHAKAR2004/NyayaAI.git
```

### 2. Open the Project Directory

```powershell
Set-Location NyayaAI
```

### 3. Install Frontend Dependencies

```powershell
Set-Location frontend
npm install
```

### 4. Configure Frontend Environment Variables (Optional)

By default, the frontend API client targets `http://localhost:8000/api/v1`. To override it locally, create `frontend\.env.local` (do not commit this file):

```powershell
Set-Content -Path .env.local -Value "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1"
```

### 5. Start the Frontend Development Server

```powershell
npm run dev
```

Open `http://localhost:3000` in your browser. To build and run the production bundle instead:

```powershell
npm run build
npm run start
```

### 6. Backend Setup (Not Yet Configured)

`backend\requirements.txt`, `backend\app\main.py`, and `backend\.env.example` are currently empty placeholders. Once FastAPI dependencies and application code are added in Phase 1/2, typical PowerShell setup will follow:

```powershell
# From the repository root (once backend/requirements.txt and backend/app/main.py are populated)
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 7. Checking Application Health

- **Frontend:** Visit `http://localhost:3000` (landing page) and `http://localhost:3000/dashboard` (workspace dashboard).
- **Backend (Planned):** Once FastAPI is initialized, verify `GET http://localhost:8000/api/v1/health` and interactive Swagger UI at `http://localhost:8000/docs`.

---

## Environment Configuration

`backend\.env.example` is currently an empty placeholder. No real `.env` files should ever be committed to Git (secrets, API keys, and database credentials must remain local).

**Verified Frontend Variable (in [`frontend/src/services/api.ts`](frontend/src/services/api.ts)):**

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

**Illustrative Planned Backend Variables (to be finalized when FastAPI is implemented):**

```env
DATABASE_URL=
GEMINI_API_KEY=
CHROMA_PERSIST_DIRECTORY=
SECRET_KEY=
ENVIRONMENT=development
```

---

## API Documentation (Proposed)

> **Status:** All backend endpoints listed below are **Proposed / Planned**. The FastAPI backend (`backend/app/main.py`) has not yet been implemented. Once initialized, OpenAPI / Swagger UI documentation will be available at `http://localhost:8000/docs`.

### Authentication (Planned)
- `POST /api/v1/auth/register` — Register a new user account.
- `POST /api/v1/auth/login` — Authenticate and issue JWT tokens.
- `GET /api/v1/auth/me` — Retrieve authenticated user profile.

### Complaint Assistant (Planned)
- `POST /api/v1/complaints` — Create a new complaint case.
- `GET /api/v1/complaints` — List user complaint cases.
- `GET /api/v1/complaints/{case_id}` — Retrieve case details and extracted facts.
- `POST /api/v1/complaints/{case_id}/chat` — Send a complaint message and receive follow-ups or assessment.
- `GET /api/v1/complaints/{case_id}/history` — Retrieve conversation messages for a case.
- `POST /api/v1/complaints/{case_id}/analyze` — Trigger structured legal analysis and provision screening.
- `POST /api/v1/complaints/{case_id}/draft` — Generate a preliminary complaint draft for review.

### Constitution Tutor (Planned)
- `POST /api/v1/constitution/chat` — Ask a constitutional question and receive a citation-grounded answer.
- `GET /api/v1/constitution/articles/{number}` — Retrieve a specific Constitutional Article and metadata.
- `GET /api/v1/constitution/history` — Retrieve past constitutional study conversations.

### Documents (Planned)
- `POST /api/v1/documents/upload` — Upload a user document to encrypted private storage.
- `GET /api/v1/documents/{document_id}` — Retrieve document metadata and OCR processing status.
- `POST /api/v1/documents/{document_id}/analyze` — Run OCR extraction and structured fact review.

### System (Planned)
- `GET /api/v1/health` — Service liveness check.
- `GET /api/v1/ready` — Dependency readiness check (PostgreSQL, ChromaDB).

*(Note: Frontend service stubs in [`frontend/src/services/`](frontend/src/services/) will be aligned with the final FastAPI route paths during backend integration.)*

---

## Database Design

Both databases are **planned** for the backend implementation phase:

### PostgreSQL (Primary Application Database)
Stores structured relational application data:
- Users and role/authentication metadata
- Conversations and chat messages
- Legal cases and case statuses
- Structured case facts (separated into reported facts, inferences, unknowns)
- Uploaded document metadata and processing statuses
- Preliminary legal assessments and complaint drafts
- Verified citation references
- Audit logs (queries, model/prompt versions, corpus versions)

### ChromaDB (Vector Database for Semantic Search)
Stores indexed public legal corpus embeddings:
- Legal text chunk embeddings (BGE multilingual)
- Act, Section, and Article metadata
- Version, effective date, and official source references

> **Data Isolation Rule:** Confidential user-uploaded documents must **never** be indexed into the shared public legal corpus in ChromaDB. User files belong strictly in private encrypted storage scoped to the owning user.

---

## Safety, Security & Privacy

NyayaAI's architecture enforces the following security and safety principles:

- **Emergency Detection (Rule-Based):** Urgent life or physical safety threats are detected via deterministic rule-based checks independent of the LLM. For emergencies in India, the platform immediately surfaces **112** (alongside 100 and 1091) without delaying the user through intake questionnaires.
- **Authentication & Case Ownership:** Planned JWT/RBAC authentication with strict server-side case and document ownership validation.
- **Sensitive Information & Privacy:** Planned PII masking prior to LLM calls, explicit user consent notices for document uploads, and user-initiated deletion of cases, documents, and accounts.
- **Secure Handling of Untrusted Files:** Uploaded PDFs and images are treated as untrusted inputs, validated for type/size, stored privately, and never reported as OCR-complete until the backend confirms processing.
- **Environment & Secret Hygiene:** All API keys and database credentials are managed via untracked environment variables.
- **Auditability & Citation Guardrails:** Planned audit logging of queries, sources, prompt versions, and mandatory citation verification before presenting statutory references.

---

## Legal Limitations & Disclaimer

NyayaAI is an AI-powered legal information and assistance platform intended to improve access to Indian legal information. **It is not a law firm and does not replace professional legal advice from a qualified advocate.**

Legal provisions, citations, and preliminary assessments are provided for informational purposes only and must be independently verified. Complaint drafts should be reviewed by the user and, where appropriate, a qualified legal professional enrolled with a State Bar Council before submission.

The system does not determine guilt, guarantee legal outcomes, or replace courts, police, government authorities, or advocates. Indian legal provisions may change through legislative amendments, judicial decisions, and government notifications; the platform is designed to surface source and version metadata so users can verify currency against official records.

---

## Testing & Evaluation Plan

Planned testing and ML evaluation categories (no benchmark scores are reported prior to implementation):

### Software & Security Testing
- Frontend component and responsive UI testing
- FastAPI endpoint and Pydantic contract testing
- PostgreSQL and ChromaDB integration testing
- Authentication, RBAC, and ownership authorization testing
- End-to-end workflow testing
- Security, PII masking, and file-upload validation testing

### AI, Retrieval & Legal Accuracy Evaluation
- Legal document extraction and section-parsing validation
- Retrieval relevance evaluation: **Precision@K**, **Recall@K**, **Mean Reciprocal Rank (MRR)**, **nDCG@K**
- Embedding quality evaluation
- Citation accuracy evaluation: **Citation Precision** and **Citation Coverage**
- Temporal legislation applicability testing (e.g., pre- and post-1 July 2024 IPC/BNS scenarios)
- LLM hallucination and grounding evaluation
- Multi-label complaint classification evaluation: **Precision**, **Recall**, and **F1-score**
- End-to-end response latency benchmarking

---

## Development Roadmap

### Phase 1 — Project Foundation
- [x] Project directory structure
- [x] Frontend implementation (Next.js 16, TypeScript, Tailwind CSS, all core pages & reusable components)
- [ ] FastAPI foundation (`backend/app/main.py`, config, health endpoints)
- [ ] Frontend-backend integration
- [ ] PostgreSQL setup

### Phase 2 — Backend and Core Platform
- [ ] Authentication (JWT & RBAC)
- [ ] User and case management APIs
- [ ] Conversation history persistence
- [ ] Document management & encrypted storage

### Phase 3 — Legal Knowledge Base
- [ ] Official legal source collection
- [ ] PDF and HTML extraction
- [ ] Legal text cleaning
- [ ] Section and Article structuring
- [ ] Legal metadata and versioning
- [ ] BGE multilingual embeddings
- [ ] ChromaDB indexing
- [ ] BM25 indexing
- [ ] Hybrid retrieval and RRF

### Phase 4 — Complaint Assistant
- [ ] Complaint intake API
- [ ] Structured fact extraction
- [ ] Follow-up question workflow
- [ ] Legal track classification (Criminal / Civil / Revenue)
- [ ] Temporal legislation engine (IPC / BNS awareness)
- [ ] Legal provision retrieval
- [ ] Statutory ingredient assessment
- [ ] Citation validation
- [ ] Complaint draft generation

### Phase 5 — Constitution Tutor
- [ ] Constitution of India corpus ingestion
- [ ] Article retrieval
- [ ] Grounded question answering
- [ ] Judicial interpretation retrieval
- [ ] Citation verification

### Phase 6 — Quality and Deployment
- [ ] Integration testing
- [ ] Security testing
- [ ] Retrieval evaluation
- [ ] LLM evaluation
- [ ] Docker configuration
- [ ] Nginx configuration
- [ ] Deployment
- [x] Initial technical documentation (`README.md`)

---

## Future Enhancements

The following capabilities are planned for future iterations beyond the core platform scope:

- Full multilingual Indian language support (English, Hindi, Gujarati, and additional regional languages)
- OCR pipeline for scanned legal notices, FIRs, and handwritten/printed documents
- Improved multi-document legal understanding and cross-referencing
- Cross-encoder reranking optimization for high-precision retrieval
- Advanced legal reasoning evaluation harnesses
- Expanded coverage of State legislation
- Broader High Court judgment coverage
- Enhanced explainability of statutory applicability decisions
- Advocate-oriented workflow and case-brief export features

---

## Academic Project Information

- **Project Type:** M.Tech Data Science Project
- **Project Name:** NyayaAI
- **Domain:** Artificial Intelligence, Natural Language Processing, Retrieval-Augmented Generation, and LegalTech

---

## Contribution Guidelines

1. Fork the repository.
2. Create a feature branch (`git checkout -b feature/your-feature-name`).
3. Implement your changes following TypeScript/ESLint standards (frontend) and PEP 8/type-hinting standards (backend).
4. Run relevant checks and tests (e.g., `npx tsc --noEmit`, `npm run lint`, and `npm run build` in `frontend/`).
5. Update documentation if routes, environment variables, or architecture change.
6. Never commit API keys, secrets, `.env` files, or confidential legal documents.
7. Submit a pull request with a clear summary of your changes.

---

## License

License: Not yet specified. All rights and licensing terms are to be determined.
