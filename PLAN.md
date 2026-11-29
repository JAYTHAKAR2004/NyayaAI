# Development Roadmap & Implementation Plan

| Metadata | Value |
| :--- | :--- |
| **Document Name** | PLAN.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Active Roadmap |

---

## 1. Current Project Status

| Area | Status | Verified Repository Evidence |
| :--- | :--- | :--- |
| Repository Structure & Documentation | **Completed** | All top-level modules scaffolded; `README.md` and 14 core docs created |
| Frontend Application (`frontend/`) | **Completed** | 10 Next.js 16 routes, modular UI components, Fetch API client, TypeScript + ESLint + production build passing |
| Backend Foundation (`backend/`) | **In Progress** | FastAPI app (`main.py`), `pydantic-settings` (`config.py`), CORS, and `/api/v1/health`, `/api/v1/ready` implemented; `requirements.txt` needs pruning from global freeze; `test_health.py` is empty |
| Database, Auth, RAG, Corpus & Deployment | **Planned** | Directories scaffolded; implementation pending |

---

## 2. Milestone-Based MVP Roadmap

### Milestone 1 — Foundation & Frontend (Current)

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M1-01` | Initialize repository directory layout (`frontend/`, `backend/`, `datasets/`, `ml/`, `infrastructure/`, `scripts/`, `documentation/`, `tests/`) | None | P0 | **Completed** | Directories exist and match `ARCHITECTURE.md` |
| `M1-02` | Build complete Next.js 16 frontend (10 routes, design system, reusable components, isolated demo data, API service layer) | `M1-01` | P0 | **Completed** | `npx tsc --noEmit`, `npm run lint`, and `npm run build` pass with 0 errors |
| `M1-03` | Initialize FastAPI app, `pydantic-settings` config, CORS middleware, and `/api/v1/health`, `/api/v1/ready` endpoints | `M1-01` | P0 | **Completed** | `backend/app/main.py`, `config.py`, `router.py`, `health.py` implemented |
| `M1-04` | Clean up `backend/requirements.txt` into minimal curated project dependencies and implement `backend/tests/test_health.py` | `M1-03` | P0 | **Planned** | Clean venv install succeeds; `pytest` passes health & ready tests |

### Milestone 2 — PostgreSQL, Authentication & Core Platform

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M2-01` | Configure PostgreSQL connection pool (`backend/app/db/`), SQLAlchemy 2.0 base, and Alembic migrations (proposed) | `M1-04` | P0 | **Planned** | `/api/v1/ready` verifies live DB connection; migrations apply cleanly |
| `M2-02` | Implement `users` and `sessions` models plus JWT authentication (`/api/v1/auth/register`, `login`, `refresh`, `logout`, `me`) | `M2-01` | P0 | **Planned** | Passwords hashed with Argon2/bcrypt; protected routes reject invalid tokens |
| `M2-03` | Implement Case, Conversation, and Message CRUD endpoints with server-side ownership checks | `M2-02` | P0 | **Planned** | Users can only access/delete their own cases and chat history |
| `M2-04` | Implement private encrypted Document Upload, PyMuPDF extraction, and OCR fallback (`/api/v1/documents/*`) | `M2-02` | P1 | **Planned** | Uploaded files validated, stored privately, never indexed into ChromaDB; honest OCR status persisted |
| `M2-05` | Connect frontend services (`frontend/src/services/*`) to live FastAPI endpoints and align route paths | `M2-03`, `M2-04` | P0 | **Planned** | Dashboard, Cases, Documents, History, and Login operate against live FastAPI backend |

### Milestone 3 — Legal Corpus Ingestion & Hybrid RAG

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M3-01` | Collect official legal texts (Constitution of India, IPC, BNS, CrPC, BNSS, IEA, BSA) from `indiacode.nic.in`, `legislative.gov.in`, `egazette.gov.in` | `M1-01` | P0 | **Planned** | Raw files and provenance metadata stored in `datasets/raw/` and `datasets/metadata/` |
| `M3-02` | Build deterministic extraction, cleaning, section/article-aware chunking, and metadata validation scripts (`scripts/ingestion/`) | `M3-01` | P0 | **Planned** | 100% of chunks retain Act/Article number, verbatim text, effective date, and official source URL |
| `M3-03` | Generate BGE multilingual embeddings and index chunks into ChromaDB (`indian_constitution_v1`, `indian_statutes_v1`) | `M3-02` | P0 | **Planned** | Collections persist cleanly and return metadata-filtered semantic results |
| `M3-04` | Build BM25 lexical index, Reciprocal Rank Fusion (RRF), and optional cross-encoder reranker (`backend/app/rag/`) | `M3-03` | P0 | **Planned** | Hybrid retrieval outperforms single-mode retrieval on exact Article/Section queries |

### Milestone 4 — AI Provider & Dual Legal Workflows

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M4-01` | Implement provider-independent `BaseLLMProvider` interface and `GeminiLLMProvider` adapter | `M1-04` | P0 | **Planned** | Workflows depend only on abstract interface; Gemini errors handled gracefully |
| `M4-02` | Implement rule-based Emergency (`112`) and Out-of-Scope Intent Router + server-side PII masking | `M4-01` | P0 | **Planned** | Emergency prompts return immediate `112` guidance in `< 200ms` without LLM calls |
| `M4-03` | Build Module B: Constitution AI Tutor workflow (`/api/v1/constitution/chat`, `/articles/{number}`) with citation verification | `M3-04`, `M4-01` | P0 | **Planned** | Returns 7-section structured answer with verified verbatim text separated from judicial interpretations |
| `M4-04` | Build Module A: Complaint Intelligence workflow (fact extraction, bounded follow-ups, Criminal/Civil/Revenue classification, temporal IPC/BNS screening, applicability analysis, citation verification, draft generator) | `M2-03`, `M3-04`, `M4-02` | P0 | **Planned** | Distinguishes fact types; passes temporal IPC/BNS tests; verifies all citations; marks drafts for advocate review |

### Milestone 5 — Testing, Evaluation & Deployment

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M5-01` | Implement unit, integration, API, security, and legal-safety test suites (`backend/tests/`, `tests/`) | `M4-03`, `M4-04` | P0 | **Planned** | CI test suite passes; zero critical security/hallucination failures |
| `M5-02` | Run RAG & ML evaluation suite (Precision@K, Recall@K, MRR, nDCG@K, citation precision, temporal accuracy) in `ml/evaluation/` | `M4-04` | P1 | **Planned** | Evaluation report documented with reproducible metrics |
| `M5-03` | Create Dockerfiles, `docker-compose.yml`, and Nginx reverse proxy config (`infrastructure/`) | `M5-01` | P1 | **Planned** | Full stack boots via `docker compose up` with health checks passing |

---

## 3. Future Post-MVP Improvements

- Full Hindi (`हिन्दी`) and Gujarati (`ગુજરાતી`) UI and legal response localization.
- Voice-to-text complaint intake.
- Expanded State legislation and High Court judgment corpora.
- Optional read-only MCP tool servers (`MCP_CONNECTION.md`).
- Advocate-oriented case brief export.

