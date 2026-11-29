# Feature Catalogue

| Metadata | Value |
| :--- | :--- |
| **Document Name** | FEATURE.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Living Catalogue (Separates Implemented vs. Planned Features) |

---

## 1. Status Legend

- **Implemented and verified:** Code exists in the repository and has been verified (build/typecheck/inspection).
- **In Progress:** Frontend UI is implemented and verified, while backend API/database/AI logic is planned.
- **Planned:** Designed in architecture and documentation; not yet implemented in code.

---

## 2. Implemented & In-Progress Features

### `FEAT-001` — Public LegalTech Landing Page
- **Module:** Core Platform (`/`)
- **Description:** Trust-focused homepage introducing NyayaAI's dual modules, 3-step workflow, legal disclaimer, and India emergency numbers (`112`, `100`, `1091`).
- **User Benefit:** Immediately clarifies platform capabilities, scope boundaries, and non-advocate positioning.
- **Functional Requirements:** Sticky responsive Navbar, Hero CTAs to `/complaint` and `/constitution`, 4 Feature cards, 3-step How It Works, Trust & Disclaimer section, Footer.
- **Dependencies:** `Navbar.tsx`, `Footer.tsx`, `DisclaimerBanner.tsx`.
- **Implementation Status:** **Implemented and verified** (`frontend/src/app/page.tsx`).
- **Acceptance Criteria:** Renders responsively across viewports; all navigation links resolve to valid routes; passes `next build`.

### `FEAT-002` — Workspace Dashboard & Module Launcher
- **Module:** Core Platform (`/dashboard`)
- **Description:** Central workspace showing KPI summary cards (Total Cases, Active Cases, Saved Documents, Conversations), distinct quick-launch cards for Module 1 and Module 2, recent cases, filterable recent conversations, and live backend health check.
- **User Benefit:** Single entry point to resume legal matters or constitutional study while clearly distinguishing demonstration data from live backend state.
- **Functional Requirements:** Summary cards, conversation module filter (`All`, `Complaint`, `Constitution`), `Retry Connection` check calling `GET /api/v1/health`.
- **Dependencies:** `AppShell.tsx`, `DashboardCard.tsx`, `BackendStatusBanner.tsx`, `api.ts`.
- **Implementation Status:** **In Progress** (Frontend UI implemented with demo data; live dashboard metrics from PostgreSQL planned).
- **Acceptance Criteria:** Health check reflects real FastAPI availability; demo data is visibly badged.

### `FEAT-003` — AI Legal Complaint Assistant Workspace
- **Module:** Module A — Complaint Assistant (`/complaint`)
- **Description:** Full interactive chat workspace with history/saved cases rail, suggested prompts, multiline input with file attachment and voice placeholder, collapsible right `CaseInformationPanel` (6-stage progress tracker), 8-section `LegalAssessmentView` preview, and interactive `EvidenceChecklist`.
- **User Benefit:** Guides citizens through organizing facts, tracking evidence, and inspecting structured legal assessments.
- **Functional Requirements:** Calls `complaintService.sendMessage()`, handles offline errors honestly without fabricating legal advice, supports demo assessment UI preview.
- **Dependencies:** `ChatInput.tsx`, `ChatMessage.tsx`, `CaseInformationPanel.tsx`, `LegalAssessmentView.tsx`, `complaintService.ts`.
- **Implementation Status:** **In Progress** (Frontend UI implemented; backend intake, RAG, and draft generation planned).
- **Acceptance Criteria:** Never invents statutory sections when offline; cleanly displays backend responses or honest connection errors.

### `FEAT-004` — Emergency Safety Detection & India 112 Banner
- **Module:** Module A — Safety Guardrail (`/complaint`, `Sidebar.tsx`, `/`)
- **Description:** Immediate rule-based safety guidance displaying India emergency numbers (`112`, `100`, `1091`, `1930`) with clickable `tel:` links and instructions not to delay contacting emergency services.
- **User Benefit:** Protects users in imminent physical danger from being delayed by AI intake workflows.
- **Functional Requirements:** Triggers immediately on emergency keywords in `/complaint` (and manual toggle) without waiting for LLM processing.
- **Dependencies:** `EmergencyGuidanceBanner.tsx`, `EMERGENCY_KEYWORDS` (`demoData.ts`).
- **Implementation Status:** **In Progress** (Client-side keyword guardrail implemented; server-side rule-based emergency router planned).
- **Acceptance Criteria:** Displays `112` banner immediately when danger keywords are entered; does not require completing intake questions.

### `FEAT-005` — Indian Constitution AI Tutor Workspace
- **Module:** Module B — Constitution AI (`/constitution`)
- **Description:** Dedicated constitutional study workspace with Article search rail, quick Parts navigation (`Part III`, `Part IV`, `Part IVA`, `Part V`), suggested questions, and 7-section `ConstitutionAnswerCard`.
- **User Benefit:** Lets users study the Constitution of India with verbatim constitutional text visually separated from plain-language explanations and court interpretations.
- **Functional Requirements:** Calls `constitutionService.askQuestion()`, supports clickable Related Articles, includes layout preview without pretending live retrieval succeeded.
- **Dependencies:** `ConstitutionAnswerCard.tsx`, `CitationCard.tsx`, `constitutionService.ts`.
- **Implementation Status:** **In Progress** (Frontend UI implemented; backend Constitution Q&A RAG workflow planned).
- **Acceptance Criteria:** Visually distinguishes Original Constitutional Text from Judicial Interpretations; handles offline backend honestly.

### `FEAT-006` — Case Management & Case Details
- **Module:** Case Workspace (`/cases`, `/cases/[id]`)
- **Description:** Searchable, filterable, sortable case list with statuses (`Active`, `Information Required`, `Analysis Pending`, `Draft Generated`, `Archived`) and detailed case view with extracted facts, missing information, and delete confirmation modal.
- **User Benefit:** Keeps multi-step legal matters organized over time.
- **Functional Requirements:** Search by title/category/city, filter by status, sort by updated/created/title, view details, confirm deletion.
- **Dependencies:** `CaseStatusBadge`, `ConfirmationModal.tsx`, `caseService.ts`.
- **Implementation Status:** **In Progress** (Frontend UI implemented with demo records; PostgreSQL persistence planned).
- **Acceptance Criteria:** `/cases/[id]` builds cleanly with Next.js 16 `<Suspense>` boundary; filters and modals work interactively.

### `FEAT-007` — Document Center & Sensitive-Data Privacy Notice
- **Module:** Document Management (`/documents`)
- **Description:** Drag-and-drop upload interface supporting PDF, PNG, JPG, JPEG, DOC, DOCX, explicit sensitive-information privacy notice, metadata preview modal, delete confirmation, and honest OCR status reporting.
- **User Benefit:** Centralizes supporting evidence while warning users about sensitive PII and preventing false OCR assumptions.
- **Functional Requirements:** Attempts `documentService.uploadDocument()`, marks files `Processing Failed (Backend Offline)` if backend is unreachable rather than claiming OCR completion.
- **Dependencies:** `DocumentUpload.tsx`, `DocumentStatusBadge`, `documentService.ts`.
- **Implementation Status:** **In Progress** (Frontend UI implemented; encrypted backend storage & PyMuPDF/OCR pipeline planned).
- **Acceptance Criteria:** Never displays `Processed` unless confirmed by the backend; privacy notice is always visible.

### `FEAT-008` — Chat History & Settings Workspace
- **Module:** Core Platform (`/history`, `/settings`, `/login`)
- **Description:** Unified searchable history filtered by module; Settings page for profile, English/Hindi/Gujarati language selection, PII masking & history toggles, logout, and data deletion modals; Login screen scaffold.
- **User Benefit:** Gives users transparency and control over their conversations, language preference, and privacy.
- **Functional Requirements:** Module filtering, confirmation modals for destructive actions, progressive localization design.
- **Dependencies:** `ConfirmationModal.tsx`, `AppShell.tsx`.
- **Implementation Status:** **In Progress** (Frontend UI implemented; backend persistence, JWT auth, and Hindi/Gujarati translations planned).
- **Acceptance Criteria:** All destructive actions require explicit modal confirmation; all sidebar links navigate cleanly.

### `FEAT-009` — FastAPI Backend Core & Health Monitoring
- **Module:** Backend Core (`backend/app/`)
- **Description:** FastAPI application with OpenAPI Swagger (`/docs`) and ReDoc (`/redoc`), CORS middleware, `pydantic-settings` configuration, and liveness/readiness endpoints (`GET /`, `GET /api/v1/health`, `GET /api/v1/ready`).
- **User Benefit:** Establishes a clean, versioned API foundation ready for frontend integration and container health probes.
- **Functional Requirements:** Returns HTTP 200 JSON payloads with application name and version; loads settings from `.env`.
- **Dependencies:** `fastapi`, `uvicorn`, `pydantic-settings`.
- **Implementation Status:** **Implemented and verified** (`backend/app/main.py`, `backend/app/core/config.py`, `backend/app/api/v1/endpoints/health.py`).
- **Acceptance Criteria:** Server starts cleanly with `uvicorn app.main:app`; `/api/v1/health` returns `{"status": "healthy", ...}`.

---

## 3. Planned Features (Backend, AI & Infrastructure)

| Feature ID | Name | Module | Description | Dependencies | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `FEAT-010` | JWT Authentication & RBAC | Backend Auth | Registration, login, token refresh, password hashing (`bcrypt`/`argon2`), and case ownership enforcement. | PostgreSQL, `PyJWT`, `bcrypt` | **Planned** |
| `FEAT-011` | Multi-Stage Complaint Intelligence Workflow | Module A | Fact extraction, missing-info detection, bounded follow-ups (max 5), Criminal/Civil/Revenue multi-label classification. | FastAPI, Gemini provider, PostgreSQL | **Planned** |
| `FEAT-012` | Temporal Legislation & IPC–BNS Engine | Module A | Incident-date screening for IPC (1860) vs. BNS (2023, eff. 1 July 2024), CrPC/BNSS, IEA/BSA, and preliminary limitation checks. | Verified statutory metadata, PostgreSQL | **Planned** |
| `FEAT-013` | Hybrid Legal RAG Pipeline | Shared RAG | BGE multilingual embeddings + ChromaDB semantic search + BM25 lexical search + Reciprocal Rank Fusion + optional cross-encoder reranking. | ChromaDB, BM25, BGE model, legal corpus | **Planned** |
| `FEAT-014` | Citation & Statutory Verification Service | Shared Guardrails | Validates every statutory section, Article number, and judgment citation against the indexed official corpus before output. | ChromaDB, Legal metadata DB | **Planned** |
| `FEAT-015` | Grounded Constitution Q&A Engine | Module B | Retrieves verbatim Constitutional Articles, generates plain-language explanations, and separates judicial interpretations with verified citations. | Constitution corpus, RAG pipeline, Gemini | **Planned** |
| `FEAT-016` | Complaint Draft Generator | Module A | Produces structured preliminary complaint drafts populated strictly from confirmed facts and evidence, marked for advocate review. | Complaint workflow, PostgreSQL | **Planned** |
| `FEAT-017` | Private Document Processing & OCR | Documents | Encrypted file upload, PyMuPDF text extraction, OCR fallback for scans, and user fact confirmation. | Private storage, PyMuPDF, Tesseract/PaddleOCR | **Planned** |
| `FEAT-018` | Audit Logging & Right to Erasure | Security & Privacy | Records queries, corpus/prompt versions, and supports permanent deletion of user cases, files, and accounts. | PostgreSQL, Private storage | **Planned** |
| `FEAT-019` | Docker & Nginx Deployment Stack | Infrastructure | Production-ready Dockerfiles, Docker Compose orchestration, and Nginx reverse proxy. | Docker, Nginx | **Planned** |

