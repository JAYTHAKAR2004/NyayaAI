# NyayaAI — Phase 1: Architecture Audit Report

- **Phase:** Phase 1 (Read-Only Architecture Audit — Pre-Implementation)
- **Date:** 2026-12-07
- **Repository:** `d:\Downloads\BEST AI PROJECTS\NyayaAI` (branch: `feature/constitution-audit-v2`)
- **Audit Mode:** Strictly read-only across `backend/` and `frontend/` (zero source edits, zero database/ChromaDB mutations, zero Gemini API calls, execution locks verified `False` / `False`).
- **Baseline Tests Run:**
  - `backend/`: `.\.venv\Scripts\pytest.exe tests -q` → **`130 passed in 64.19s`** (`exit 0`).
  - `backend/` (unfiltered root `pytest -q`): exited `2` with 2 collection errors (`test_chroma_connection.py` and `test_gemini.py` at `backend/` root make live network/port-8002 calls at import time).

---

## 1. Existing Architecture

### 1.1 Backend Stack (`backend/requirements.txt`, `backend/app/`)
- **Web & Validation:** FastAPI `0.165.0`, Starlette `1.10.0`, Uvicorn `0.55.0`, Pydantic `2.14.4`, `pydantic-settings 2.16.3`, `email-validator 2.4.0`, `python-dotenv 1.2.4`.
- **Database & Migrations:** PostgreSQL via SQLAlchemy `2.1.9`, Alembic `1.20.1`, `psycopg 3.3.9` (`psycopg-binary 3.3.9`).
- **Authentication & Crypto:** PyJWT `2.15.1` (`HS256`, 30-minute default expiry), `pwdlib 0.4.2` (`argon2-cffi 25.1.0` Argon2id hashing).
- **Vector Store & Lexical Retrieval:** ChromaDB Python client `1.5.9` talking to pinned Docker server `1.0.0` at `127.0.0.1:8002` ([docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml), persistent volume `nyayaai_chroma_data:/data`); `rank-bm25 0.2.2`.
- **LLM & Document Tooling:** `google-genai 3.7.0`, `langchain 1.5.2`, `langchain-chroma 1.2.0`, `langchain-core 1.9.0`, `langchain-google-genai 4.5.4`, `langgraph 1.2.25`, `pypdf 7.2.0`, `pytest 9.2.0`.
- **Missing vs `AGENTS.md` Approved Stack:** `pymupdf` (`fitz`), OCR libraries, `python-multipart` (needed for FastAPI file uploads), and local BGE packages (`langchain-huggingface` / `sentence-transformers`) are **not** in [requirements.txt](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/requirements.txt). `app/rag/nlp/text_processor.py` also imports `spacy`, which is absent from `requirements.txt`.

### 1.2 Frontend Stack (`frontend/package.json`, `frontend/src/`)
- **Framework:** Next.js `16.4.6` (`cacheComponents: true`, `partialPrefetching: true` in [next.config.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/next.config.ts)), React `19.3.0`, TypeScript `^5` (`strict: true` in [tsconfig.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tsconfig.json)), Tailwind CSS `4.3.3` (`@tailwindcss/turbopack`), `lucide-react ^1.83.0`.
- **Routes (`frontend/src/app/`):** `/login`, `/dashboard`, `/complaint`, `/constitution`, `/cases`, `/cases/[id]`, `/history`, `/documents`, `/settings`.
- **Design System (`frontend/src/app/globals.css`):** Custom CSS tokens (`#142B42`, `#203C56`, `#F7F9FC`, `#FFFFFF`, `#2563EB`, `#16A34A`, `#D97706`, `#DC2626`) bridged via Tailwind v4 `@theme inline`.

### 1.3 Vector Store & On-Disk Corpora State
- **Protected v1 Collection (`nyayaai_legal_documents`):** `800` records (`3072` dims, `metadata = null`, covering PDF pp. 1–224 with ~15.6% front-matter leak per offline evals). Matches [rag_corpus.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/storage/rag_corpus.jsonl) (`800` chunks).
- **Isolated v2 Collection (`nyayaai_constitution_v2`):** `50 / 801` verified canary vectors indexed in Gate 5 (`3072` dims, `gemini-embedding-001`, 8-key provenance metadata, `hnsw:space = "l2"`, `embedding_function = null`); `751` chunks remain unindexed because Gate 6 stopped at billing-linkage preflight ([phase2c_17_gate6_full_indexing.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_17_gate6_full_indexing.md)). Both locks (`PHASE_2B_LIVE_EXECUTION_ENABLED` and `CLI_LIVE_CLIENT_WIRING_ENABLED`) remain `False`.
- **Offline v2 Corpus ([chunks.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunks.jsonl)):** `801` deterministic Chunker v2 records (`800` source-derived + `1` synthetic Art. 238 explanatory record; 505/505 Articles, 12 Schedules, 3 Appendices; 100% scalar metadata). **Only** `constitution.pdf` is present in `backend/data/legal_docs/`; no BNS, BNSS, BSA, IPC, CrPC, or case-law corpus exists on disk.
- **Stale Local SQLite:** [storage/chroma/chroma.sqlite3](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/storage/chroma/chroma.sqlite3) holds only `100` legacy embeddings and is **not** used by Docker ChromaDB.

---

## 2. Implementation Status Matrix (Working vs Partial vs Missing)

| Component | Status | Verified Details |
|---|---|---|
| FastAPI core, CORS, Argon2id, PyJWT (`core/`, `api/deps.py`) | **Implemented** | JWT validation + active-user check work; lacks `RAG`/`LLM` config in [config.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/core/config.py) and refresh/revocation support. |
| Auth & Users API (`endpoints/auth.py`, `endpoints/users.py`) | **Implemented** | `POST /auth/register`, `POST /auth/login`, `GET/PUT /users/me`, `PUT /users/me/change-password`. Missing email normalization, `/logout`, `/refresh`. |
| Complaints CRUD API (`endpoints/complaints.py`) | **Implemented (CRUD only)** | `POST/GET /complaints/`, `GET/PUT/DELETE /complaints/{id}`, `PATCH /complaints/{id}/status` with `user_id == current_user.id` ownership checks. Zero AI/RAG/emergency logic. |
| Legal Provisions CRUD (`endpoints/legal_provisions.py`) | **Broken at DB layer** | Endpoints exist (admin-gated writes), but Alembic migration `94d725d37f78` is empty (`pass`), so `legal_provisions` table is never created. |
| Health / Readiness (`endpoints/health.py`) | **Partial** | `/health` works; `/ready` is a static stub (no PostgreSQL or ChromaDB connectivity probe). |
| Services & Workflows (`app/services/`, `app/workflows/`) | **Missing (0 files)** | `backend/app/services/` and `backend/app/workflows/{complaint,constitution}/` are completely empty directories. |
| Constitution Chunker v2 & v2 Indexing Adapter | **Implemented (Offline/CLI)** | `ConstitutionChunkerV2` (`801` chunks), `ChromaV2ClientAdapter`, `V2VectorIndexer`, `index_constitution_v2.py` — 100% tested (`130` tests passing). Not wired to runtime retrieval or FastAPI. |
| Runtime Legal RAG Service (v2 retrieval + RRF + LLM) | **Missing / Incompatible** | `VectorRetriever`/`HybridRetriever` are hardcoded to v1 `nyayaai_legal_documents`; `LegalAnswerGenerator` breaks on v2 metadata (`page_number` missing) and lacks provider-independent interface & structured citations. |
| Constitution HTTP API (`/api/v1/constitution/*`) | **Missing (0 endpoints)** | Not implemented and not mounted in [router.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/router.py). |
| Complaint AI Chat HTTP API (`/api/v1/complaints/chat`, `/conversations`, `/draft`) | **Missing (0 endpoints)** | Not implemented; no rule-based `112` backend endpoint, no IPC/BNS temporal reasoning workflow. |
| Documents / OCR API (`/api/v1/documents/*`) | **Missing (0 endpoints)** | Not implemented; `pymupdf`/OCR/`python-multipart` absent from `requirements.txt`. |
| Conversation / Message / Assessment Persistence | **Missing** | Only `users`, `complaints`, and broken `legal_provisions` exist; zero tables for conversations, messages, citations, or assessments. |
| Frontend Reusable UI & Design System | **Implemented** | Clean Tailwind v4 components (`AppShell`, `ChatMessage`, `ChatInput`, `CaseInformationPanel`, `LegalAssessmentView`, `EmergencyGuidanceBanner`, `ConstitutionAnswerCard`, `StatusBadge`). |
| Frontend Services & Real Page Integration | **Partial / Disconnected** | Only `complaint/page.tsx`, `constitution/page.tsx`, `documents/page.tsx`, and `dashboard/page.tsx` call API endpoints (all unauthenticated); `login`, `cases`, `cases/[id]`, `history`, `settings` are 100% static/demo. |

---

## 3. Detailed API Contract Mismatches & Bugs

### 3.1 Missing Authentication Wiring & Port Mismatch
1. **No JWT in Frontend ([api.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/api.ts), [login/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/login/page.tsx)):** `api.ts` stores no JWT and never sets `Authorization: Bearer <token>`; `login/page.tsx:16-21` shows a static warning instead of calling `POST /api/v1/auth/login`. Every protected backend route (`Depends(get_current_user)`) returns `401`.
2. **Base URL Port Conflict ([frontend/.env.local:1](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/.env.local#L1)):** `.env.local` configures `http://localhost:8001/api/v1`, whereas [api.ts:4](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/api.ts#L4) and hardcoded page error strings (`complaint/page.tsx:158`, `constitution/page.tsx:106`) reference `http://localhost:8000/api/v1`.
3. **Timeout Too Short ([api.ts:15](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/api.ts#L15)):** `timeoutMs = 8000` is insufficient for hybrid retrieval + Gemini LLM generation (needs ~`30000–45000ms` for AI endpoints).

### 3.2 Endpoint Path, HTTP Method & Payload Mismatches
1. **Missing AI & Document Routes:** Frontend already calls `POST /complaints/chat`, `POST /constitution/ask`, `POST /documents/upload` and defines `GET /complaints/conversations`, `GET /complaints/conversations/{id}`, `POST /complaints/cases/{id}/draft`, `GET /constitution/search?q=...`, `GET /constitution/conversations`, `GET /documents`, `DELETE /documents/{id}` — **none exist** in [router.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/router.py).
2. **Cases vs Complaints Mismatch ([caseService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/caseService.ts) vs [complaints.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/complaints.py)):** Frontend expects `/cases`, `/cases/{id}`, `PATCH /cases/{id}` with `{ status }`, while backend exposes `/complaints/`, `/complaints/{complaint_id}`, `PATCH /complaints/{id}/status`. Also trailing slashes on FastAPI `@router.get("/")` / `@router.post("/")` can trigger `307` redirects that drop `Authorization` headers across origins.
3. **Field Casing & Shape Mismatch:** Frontend TypeScript types ([types/index.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/types/index.ts)) expect `camelCase` (`conversationId`, `caseInformation`, `isEmergency`, `articleNumber`, `originalText`, `simpleExplanation`, `legalSources`), whereas FastAPI Pydantic schemas emit `snake_case`. `LegalCase` expects `summary`, `partiesInvolved`, `extractedFacts`, `missingInformation`, `evidenceCount`, whereas `ComplaintResponse` returns `description`, nullable `location`/`incident_date`, and `updated_at`.
4. **Status Enum & UI Crash Risk:** Frontend `CaseStatus` uses Title Case (`"Active" | "Information Required" | "Analysis Pending" | "Draft Generated" | "Archived"`); backend [complaints.py:21](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/schemas/complaints.py#L21) enforces `^(draft|submitted|under_review|resolved)$`. [StatusBadge.tsx:21](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/common/StatusBadge.tsx#L21) has no fallback map class for unknown status strings.
5. **Frontend State & Error-Masking Bugs:**
   - [complaint/page.tsx:138-151](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/complaint/page.tsx#L138-L151): Drops returned `conversationId`, drops top-level `response.data.assessment`, initializes/resets right panel with `DEMO_CASE_INFORMATION`, hardcodes `language: "en"`, and fakes file attachments without uploading.
   - [constitution/page.tsx:86-119](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/constitution/page.tsx#L86-L119): Drops `conversationId`, hardcodes `language: "en"`, and routes article lookup to `handleAsk` instead of `searchArticles`.
   - [documents/page.tsx:42-64](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/documents/page.tsx#L42-L64): Masks every failed HTTP status (`401`/`404`/`413`/`422`/`500`) as `"Backend Offline"` and fabricates a local document card.
   - [BackendStatusBanner.tsx:25-29](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/common/BackendStatusBanner.tsx#L25-L29): Always renders `"FastAPI Backend Not Connected"` header even when `healthCheck()` succeeds on `dashboard/page.tsx`.
6. **Backend Schema / Config / Endpoint Bugs:**
   - [complaints.py:88-111](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/complaints.py#L88-L111) & [legal_provisions.py:100-128](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/legal_provisions.py#L100-L128): Explicit `null` on non-nullable columns in `PUT` payloads passes Pydantic and triggers unhandled `500 IntegrityError`.
   - `ComplaintCreate` / `ComplaintUpdate` omit `max_length=255` on `location`.
   - `backend/.env.example` omits required `JWT_SECRET_KEY` and contains literal password `2004`.

---

## 4. Database Persistence Requirements

### Critical Existing Migration Defects
- [migrations/versions/94d725d37f78_create_legal_provisions_table.py:21-32](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/migrations/versions/94d725d37f78_create_legal_provisions_table.py#L21-L32): Both `upgrade()` and `downgrade()` are empty `pass` statements — `legal_provisions` does not exist after running Alembic migrations.
- [migrations/env.py:11](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/migrations/env.py#L11): Imports only `User`, omitting `Complaint` and `LegalProvision` from `Base.metadata`.

### New Tables Required (Non-Destructive Additive Migration)
1. **`conversations`:** `id` (UUID PK), `user_id` (UUID FK -> `users.id` ON DELETE CASCADE, indexed), `module` (`"complaint" | "constitution"`), `title` (String), `language` (`"en" | "hi" | "gu"`), `linked_complaint_id` (nullable UUID FK -> `complaints.id` ON DELETE SET NULL), `case_information_json` (JSON/JSONB nullable — persisted structured facts/stage), `created_at`, `updated_at`.
2. **`messages`:** `id` (UUID PK), `conversation_id` (UUID FK -> `conversations.id` ON DELETE CASCADE, indexed), `user_id` (UUID FK -> `users.id` ON DELETE CASCADE, indexed), `role` (`"user" | "assistant" | "system"`), `content` (Text), `stage` (nullable String), `is_emergency` (Boolean default `false`), `citations_json` (JSON/JSONB nullable), `assessment_json` (JSON/JSONB nullable — stores structured `LegalAssessment` or `ConstitutionAnswer`), `limitations_json` (JSON/JSONB nullable), `created_at`.
3. **`legal_provisions` repair:** Non-destructive `IF NOT EXISTS` check/creation (or dedicated clean forward migration) + updating `migrations/env.py` and `app/models/__init__.py` to register all models (`User`, `Complaint`, `LegalProvision`, `Conversation`, `Message`).

All conversation queries and mutations must strictly enforce `Conversation.user_id == current_user.id` inside explicit transactional boundaries.

---

## 5. RAG Integration Risks & Constraints

1. **Partial v2 Vector Coverage (`50 / 801` chunks) & Strict Lock Preservation:** `nyayaai_constitution_v2` currently holds only the 50-chunk Gate 5 canary (`751` chunks unindexed; execution locks must remain `False`; no live Gemini embeddings allowed during integration). **Mitigation:** Build the runtime v2 retriever around **full `801`-chunk BM25** loaded read-only from [chunks.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunks.jsonl) (covering 100% of Articles 1–395, Schedules 1–12, Appendices I–III, and Art. 238 with zero Gemini embedding calls), paired cleanly with an **optional** pre-embedded/mockable v2 vector channel (`ChromaV2ClientAdapter` with `embedding_function=None`) fused via deterministic Reciprocal Rank Fusion (RRF), and surface explicit vector-coverage status in retrieval provenance/limitations.
2. **Legacy v1 vs v2 Pipeline Isolation:** [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py) hardcodes `nyayaai_legal_documents` (`800` legacy chunks, pp. 1–224 only, `metadata = null`) and passes `embedding_function=...` to `langchain_chroma`, conflicting with v2's `embedding_function=None` contract. Preserve legacy retrievers intact and create a dedicated v2 retrieval adapter/service.
3. **`HybridRetriever` Read-Only / Scoring Defects:** [hybrid_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/hybrid_retriever.py) mutates Chroma inside `index_documents()`, mixes BM25 scores and L2 distances under one `"score"` field, drops per-channel ranks, and lacks deterministic tie-breaking. Reuse `BM25Retriever` read-only and adopt deterministic RRF (`(-rrf_score, best_rank, chunk_id)` as proven in `IsolatedCorpusRetriever.fuse_rrf`).
4. **Generator Metadata & Provider Coupling ([answer_generator.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/generation/answer_generator.py)):**
   - Reads `metadata.get("page_number")` (`L66`), which does **not** exist in v2 chunks (`pdf_start_page`, `pdf_end_page`, `printed_page_range`), and ignores `article_number`, `article_title`, `part_number`, `schedule_number`, `provision_status`, `is_synthetic`, `amendment_notes`.
   - Hardcodes `ChatGoogleGenerativeAI("gemini-2.5-flash")` without a provider-independent `LLMProvider` interface (`AGENTS.md` §2 violation), lacks `load_dotenv()`, lacks error/timeout handling, and outputs unstructured plain text instead of structured citations + verified context grounding.
5. **Corpus Scope for Complaint AI:** Only `constitution.pdf` is indexed on disk (no BNS/BNSS/BSA/IPC/CrPC vector corpus exists yet). The Complaint AI workflow must use retrieved Constitutional provisions + any populated PostgreSQL `legal_provisions` records, distinguish IPC historical vs BNS (effective 1 July 2024) rules explicitly via verified guidance/disclaimers without fabricating statutory section numbers, and clearly report corpus limitations when statutory text is unavailable in retrieval.
6. **Metadata Key & Artifact Drift:** `chunks.jsonl` stores `id` at top level (`chunk_id` only added at Chroma write time), collection metadata uses `"Constitution v2"` / `"v2"` while chunk metadata uses `"constitution_2026_pocket_6th_ed"` / `"v2.0"`, and `reports/retrieval_eval_v1_vs_v2/` reflects an older `798`-chunk snapshot.

---

## 6. Proposed Implementation Sequence

1. **Phase 2 — Legal RAG Service Layer (`backend/app/services/`, `backend/app/rag/`):**
   - Add RAG/LLM/Chroma config fields to `app/core/config.py` (with safe defaults).
   - Introduce a provider-independent `LLMProvider` protocol (`app/rag/generation/llm_provider.py`) with a Gemini implementation (`GeminiLLMProvider` wrapping `google-genai` / `langchain-google-genai`) and clean mockability.
   - Implement a dedicated v2 retrieval service/adapter (`ConstitutionV2RetrieverService`) that loads `801` chunks read-only into `BM25Retriever`, supports optional injected/mocked v2 vector search via `ChromaV2ClientAdapter` (`embedding_function=None`, without calling live Gemini embeddings), merges results via deterministic RRF, and preserves full v2 metadata (`article_number`, `article_title`, `unit_type`, `pdf_start_page`, `pdf_end_page`, `printed_page_range`, `source`, `is_synthetic`). Preserves legacy v1 modules untouched.
   - Implement grounded structured answer generation with structured JSON citations, source validation against retrieved chunk IDs, insufficient-context detection, and Module B verbatim-vs-explanation separation.
2. **Phase 3 (Design Phase 5 DB First or Alongside Routes) — Persistence & Migrations:**
   - Create `Conversation` and `Message` SQLAlchemy models (`app/models/conversation.py`), export all models in `app/models/__init__.py` and `migrations/env.py`, repair `legal_provisions` migration safety, and add non-destructive Alembic migration for `conversations` and `messages`.
   - Build `ConversationService` (`app/services/conversation_service.py`) enforcing `user_id == current_user.id` ownership checks and transactional commits.
3. **Phase 4 — Constitution API (`backend/app/api/v1/endpoints/constitution.py`, `app/workflows/constitution/`):**
   - Implement Pydantic v2 schemas, `POST /api/v1/constitution/ask`, `GET /api/v1/constitution/search?q=...`, and `GET /api/v1/constitution/conversations` (plus single conversation fetch for history loading). Register router in `api/v1/router.py` with `Depends(get_current_user)`.
4. **Phase 5 — Complaint AI API (`backend/app/api/v1/endpoints/complaints.py`, `app/workflows/complaint/`):**
   - Implement rule-based `112` emergency detector (independent of LLM), temporal IPC/BNS awareness helper, legal issue/fact extraction + RAG retrieval + grounded response generator, `POST /api/v1/complaints/chat`, `GET /api/v1/complaints/conversations`, `GET /api/v1/complaints/conversations/{id}`, and `POST /api/v1/complaints/cases/{id}/draft`. Report attachment OCR honestly as not yet implemented without pretending OCR succeeded. Also harden existing `/complaints` update/validation edge cases and `/ready` DB/Chroma check.
5. **Phase 6 — Frontend Integration (`frontend/src/`):**
   - Build `authService.ts` + token persistence + `Authorization: Bearer` injection & `401` handling in `api.ts`; wire `/login` (login + register UI) and update timeout for AI endpoints; unify port configuration (`:8000` vs `:8001` alignment with backend startup).
   - Align `complaintService.ts`, `constitutionService.ts`, `caseService.ts`, and `userService.ts` contracts cleanly (`snake_case` backend <-> `camelCase` UI mapping at service boundary).
   - Wire `complaint/page.tsx` and `constitution/page.tsx` (multi-turn `conversationId`, language selector `en`/`hi`/`gu`, real conversation history loading, real structured assessments/citations, article search bar, clear loading/error states, remove demo bleed from live panels) while preserving UI design and components.
6. **Phase 7 — Testing & Verification:**
   - Run & expand backend `pytest` suite (`backend/tests/`: RAG RRF, v2 metadata, empty retrieval, mocked Gemini generation, Constitution API, Complaint AI workflow, emergency `112`, auth/ownership, DB persistence) without requiring live Gemini calls.
   - Run `npx tsc --noEmit`, `npm run lint`, and `npm run build` in `frontend/` plus add frontend service contract tests.
7. **Phase 8 — Integration Documentation Suite:**
   - Author all 5 requested reports under `backend/reports/integration/` (`phase2_rag_integration.md`, `phase3_constitution_api.md`, `phase4_complaint_api.md`, `phase5_frontend_integration.md`, `final_integration_report.md`) and sync root docs (`API.md`, `DATABASE.md`, `FEATURE.md`, `SETUP.md`, `PLAN.md`) per `AGENTS.md` §7.

---

**Audit Status:** `PHASE 1 AUDIT COMPLETE — AWAITING APPROVAL TO PROCEED TO PHASE 2`
