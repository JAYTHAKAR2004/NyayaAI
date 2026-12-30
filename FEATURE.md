# Feature Catalogue

| Metadata | Value |
| :--- | :--- |
| **Document Name** | FEATURE.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.1 |
| **Last Updated** | 2026-12-18 |
| **Status** | Living Catalogue (Separates Implemented vs. In-Progress vs. Planned Features) |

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
- **Description:** FastAPI application with OpenAPI Swagger (`/docs`) and ReDoc (`/redoc`) in non-production environments (disabled in `ENVIRONMENT=production`), CORS middleware with production HTTPS/non-loopback validation, `pydantic-settings` configuration with secret masking, lifespan management, and liveness/readiness endpoints (`GET /`, `GET /api/v1/health`, `GET /api/v1/ready`).
- **User Benefit:** Establishes a hardened, versioned API foundation for frontend integration and Kubernetes/container probes.
- **Functional Requirements:** `GET /api/v1/health` reports `"healthy"` independently of external dependencies; `GET /api/v1/ready` verifies PostgreSQL (`SELECT 1`) and, when `RATE_LIMIT_BACKEND=redis`, verifies Redis via actual `PING` without exposing credentials.
- **Dependencies:** `fastapi`, `uvicorn`, `pydantic-settings`, `SQLAlchemy`, `redis==5.2.1` (when Redis backend is enabled).
- **Implementation Status:** **Implemented and verified** (`backend/app/main.py`, `backend/app/core/config.py`, `backend/app/api/v1/endpoints/health.py`).
- **Acceptance Criteria:** Server starts cleanly via `create_app()`; `/api/v1/health` returns `200`; `/api/v1/ready` returns `200` when required dependencies pass and `503` without leaking credentials when DB or Redis is unavailable.

### `FEAT-020` — Distributed Redis-Backed Rate Limiting (Phase 2B)
- **Module:** Backend Security & Infrastructure (`backend/app/core/rate_limit.py`, `redis_client.py`, `redis_lua.py`, `redis_registry.py`, `redis_store.py`, `main.py`, `backend/docker-compose.redis.yml`)
- **Description:** Pluggable async `RateLimitStore` architecture supporting both process-local single-worker (`RATE_LIMIT_BACKEND=memory`, `InMemoryRateLimitStore`) and distributed Redis 7.4 (`RATE_LIMIT_BACKEND=redis`, `RedisRateLimitStore` + `RedisClientManager`) sliding-window enforcement via `RateLimitMiddleware`.
- **User Benefit:** Protects authentication and LLM endpoints consistently across multi-worker and multi-instance deployments without relying solely on in-process state, while keeping ordinary limit rejections and Redis outages fail-closed.
- **Functional Requirements:**
  - **Modes & Isolation:** Supports `memory` and `redis` modes (multi-worker `production` deployments with `WEB_CONCURRENCY > 1` require `RATE_LIMIT_BACKEND=redis`; production Redis URLs require `rediss://` TLS). Each `create_app()` instance maintains isolated store/manager state and closes connections cleanly on shutdown.
  - **Atomic Lua Engine & Cluster Compatibility:** Executes atomic Lua scripts (`SLIDING_WINDOW_LUA_SCRIPT`, `BOUNDED_SLIDING_WINDOW_LUA_SCRIPT`, `GHOST_PRUNE_LUA_SCRIPT`, `LOGIN_RATE_LIMIT_LUA_SCRIPT`) using Redis `TIME`, monotonic `INCR` event IDs, explicit `KEYS[]` declarations, and `{tag}` Cluster hash-slot alignment (`REDIS_KEY_PREFIX="nyayaai:{rl}:v1"`).
  - **Buckets, Per-IP Quotas & Authenticated-User Limits:** Enforces ingress IP buckets (`auth-ip:<ip>`) and SHA-256 hashed login email buckets (`auth-acct:<hash>`) with atomic per-IP distinct-account quota (`10` accounts/IP, overflowing to IP-only), `user:<verified_sub>` buckets (or `ip:<ip>` unauthenticated fallback) on LLM routes, and post-authentication `pw-user:<user_id>` checks on `PUT /api/v1/users/me/change-password`.
  - **Bounded Storage & Ghost Cleanup:** Caps registries at `max_tracked_keys=10,000` and `max_account_keys=5,000`, never evicts active buckets, runs bounded ghost sweeps (`max_ghost_sweep_batches=4`, `batch_size=64`) with at most one retry, and preserves sliding-window TTL invariants.
  - **Outage Fail-Closed & Readiness:** Returns HTTP `503` with `Retry-After: 60` (and no silent memory fallback) on Redis errors, timeouts, OOM, `CROSSSLOT`, closed/uninitialized store, malformed Lua payloads, or exhausted registries; ordinary limit breaches return HTTP `429`. Integrates with `/api/v1/ready` (`PING`) while keeping `/api/v1/health` independent (`200`), and scrubs URLs/credentials via `sanitize_redis_error()` and `format_safe_redis_target()`.
- **Dependencies:** `redis==5.2.1`, Redis `7.4-alpine` (`--maxmemory 256mb --maxmemory-policy noeviction`), `fastapi`, `pydantic`.
- **Implementation Status:** **Implemented and verified** (mocked unit/lifecycle suites + live Redis 7.4 integration tests in `backend/tests/test_redis_live_integration.py` passing; multi-worker staging / production TLS `rediss://` testing pending).
- **Acceptance Criteria:** Live Redis 7.4 verification passes concurrent limits, `EVALSHA`/`NOSCRIPT` recovery, TTL invariants, distinct-account quotas, outage `503` fail-closed handling, recovery to `200`, zero leaked secrets, and zero leftover test keys.

### `FEAT-021` — Private Encrypted Document Management & Worker Infrastructure (M2-04 Backend)
- **Module:** Backend Document Security, Storage & Processing (`backend/app/services/document_*.py`, `account_deletion.py`, `core/document_admission.py`, `core/document_metrics.py`, `api/v1/endpoints/documents.py`, `infrastructure/parser-sandbox/`)
- **Description:** AES-256-GCM encrypted private storage, PostgreSQL intent lifecycle (`storage_blobs`/`document_storage_intents`), Redis Lua distributed admission control (fail-closed `503`), strict untrusted file/ZIP-bomb/image-dimension validation, validated parser backend autowiring (`PARSER_BACKEND`, `PARSER_SIDECAR_URL`, `PARSER_SIDECAR_TOKEN`, `PARSER_SIDECAR_TIMEOUT_SECONDS`, `PARSER_MAX_REQUEST_BYTES`, `PARSER_MAX_RESPONSE_BYTES`), hardened HTTP parser sidecar (`sidecar_server.py`, `seccomp-sidecar.json`, `SidecarParserClient`, zero `docker.sock`), single-shot CLI sandbox (`seccomp-parser.json`), real `tesseract` CLI OCR (`eng`/`hin`/`guj` + OSD orientation/±6° micro-deskew) & `pdftoppm` rasterization inside hardened container, `DocumentWorkerV2` single-leader worker with `UPDATE ... RETURNING` and `SKIP LOCKED` recovery, copy-on-write key rotation (`OD-21`/`P-07`), 3-phase per-document account deletion (`P-04`), bounded pure-Python streaming multipart upload & owner-scoped REST API (`/api/v1/documents/*`), and anonymous telemetry (`DocumentObservability`).
- **Implementation Status:** **In Progress — Partially Verified** (`IMPLEMENTED` & `TESTED` in offline + live PG 16 / Redis 7.4 / hardened sidecar / Docker Linux `overlayfs`/`tmpfs`; `BLOCKED`: target Linux `ext4`/`xfs` `S_DEAD`/`dm-flakey`, real government-document OCR benchmark, `C-27`/Claude D–M/`QUARANTINED` exit workflow; `REQUIRES OWNER APPROVAL`: `OD-01`, `OD-02`, `OD-06`, `OD-12`, `OD-22`, `OD-23`; Phase 3 Frontend Integration pending).

### `FEAT-022` — Unified Hybrid RAG Engine (M2-05)
- **Module:** Backend Retrieval Engine (`backend/app/rag/query_processor.py`, `citations/`, `corpus/`, `retrieval/rrf_fusion.py`, `retrieval/unified_hybrid_engine.py`, `evaluation/hybrid_evaluator.py`, `models/legal_corpus.py`, `schemas/retrieval.py`, `api/v1/endpoints/retrieval.py`)
- **Description:** Multilingual (`en`/`hi`/`gu`) legal query preprocessing, authoritative source registry (Constitution v2 + BNS 2023 verified; IPC 1860 explicitly `source_missing`), private-storage ingestion rejection, parallel BM25 + optional ChromaDB v2 retrieval with independent timeouts & version-parity checks, deterministic RRF fusion, identifier-preserving reranker fallback, mandatory citation resolution with prompt-injection flagging, 4-mode evaluation framework (`nDCG@K`, `Hit Rate@K`, `MRR`, `Recall@K`, `Precision@K`), reversible migration `a8d3f1c9e4b2`, and authenticated `/api/v1/retrieval/*` API (zero Gemini coupling).
- **Implementation Status:** **Implemented & Offline Verified** (`IMPLEMENTED`, `UNIT TESTED`, `INTEGRATION TESTED` offline; live ChromaDB/embedding benchmark & IPC 1860 authoritative corpus remain `BLOCKED` / `SOURCE NOT AVAILABLE`).

---

## 3. Authentication, AI, Corpus & Planned Features

| Feature ID | Name | Module | Description | Dependencies | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `FEAT-010` | JWT Authentication, Token Revocation & RBAC | Backend Auth | Registration, login (Argon2 + dummy timing hash + case-insensitive email uniqueness), `token_version` revocation on `/logout` & password change, and `require_admin` RBAC (`user`/`admin`). **Refresh tokens and PostgreSQL `sessions` table remain Planned.** | PostgreSQL, `PyJWT`, `pwdlib`, `argon2-cffi` | **In Progress** (Access tokens & revocation **Implemented**; Refresh tokens **Planned**) |
| `FEAT-011` | Multi-Stage Complaint Intelligence Workflow | Module A | Complaint CRUD with ownership checks plus chat intake (`backend/app/api/v1/endpoints/complaints.py`). | FastAPI, Gemini provider, PostgreSQL | **In Progress** |
| `FEAT-012` | Temporal Legislation & IPC–BNS Engine | Module A / BNS | Verified BNS 2023 corpus, offline BM25 retrieval (`BNSRetriever`), commencement-status handling, and `/api/v1/bns/*` endpoints integrated with frontend `/bns`. | Verified statutory corpus, FastAPI, Gemini | **Implemented and verified** (BNS); IPC/BNSS expansion ongoing |
| `FEAT-013` | Hybrid Legal RAG Pipeline | Shared RAG | Constitution v2 + BNS BM25 retrieval, optional ChromaDB semantic search (`RAG_ENABLE_V2_VECTOR_RETRIEVAL`), and RRF components. | ChromaDB, BM25, BGE embeddings, legal corpus | **In Progress** |
| `FEAT-014` | Citation & Statutory Verification Service | Shared Guardrails | Citation checks and statutory grounding across Constitution and BNS RAG services. | Legal metadata, RAG services | **In Progress** |
| `FEAT-015` | Grounded Constitution Q&A Engine | Module B | `/api/v1/constitution/*` backend Q&A/search/article lookup paired with editorial `/constitution` UI. | Constitution corpus, RAG pipeline, Gemini | **Implemented and verified** |
| `FEAT-016` | Complaint Draft Generator | Module A | Produces structured preliminary complaint drafts populated from facts and evidence, marked for advocate review. | Complaint workflow, PostgreSQL | **In Progress** |
| `FEAT-017` | Private Document Processing & OCR | Documents | Encrypted file upload, PyMuPDF text extraction, OCR fallback for scans, and user fact confirmation (`backend/app/api/v1/endpoints/documents.py` not yet added). | Private storage, PyMuPDF, Tesseract/PaddleOCR | **Planned** |
| `FEAT-018` | Audit Logging & Right to Erasure | Security & Privacy | Full query/audit persistence and permanent erasure of user cases, uploaded files, and accounts. | PostgreSQL, Private storage | **Planned** |
| `FEAT-019` | Full-Stack Docker & Nginx Deployment Stack | Infrastructure | Production-ready application Dockerfiles, full-stack Compose orchestration, and Nginx TLS reverse proxy (local `backend/docker-compose.redis.yml` implemented for Redis 7.4). | Docker, Nginx | **Planned** |

