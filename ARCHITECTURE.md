# System Architecture

| Metadata | Value |
| :--- | :--- |
| **Document Name** | ARCHITECTURE.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Current Foundation Implemented; Target AI/RAG/DB Architecture Planned |

---

## 1. Current vs. Target Architecture

To maintain strict transparency, this document separates what is **currently implemented** in the repository from the **planned target architecture (v1.1)**.

| Layer | Current Repository State | Planned Target State |
| :--- | :--- | :--- |
| **Presentation (`frontend/`)** | **Implemented & verified:** Next.js 16.4.6 App Router, React 19, TypeScript, Tailwind CSS v4, 10 routes, centralized Fetch API client (`frontend/src/services/`). | Connected to live FastAPI endpoints with JWT auth, real-time case/document state, and progressive i18n. |
| **Backend API (`backend/`)** | **Partially implemented:** FastAPI (`0.115.12`) app in `backend/app/main.py`, CORS middleware, `pydantic-settings` config, and health endpoints (`/`, `/api/v1/health`, `/api/v1/ready`). | Full REST API under `/api/v1` with JWT/RBAC, rate limiting, audit logging, and domain endpoints. |
| **AI Orchestration** | **Planned:** Empty folders `backend/app/workflows/complaint/` and `backend/app/workflows/constitution/`. | Rule-based intent/emergency router, 4-stage Complaint Intelligence workflow, and Constitution Q&A workflow. |
| **RAG & Legal Intelligence** | **Planned:** Empty folders `backend/app/rag/`, `ml/`. | BGE multilingual embeddings, ChromaDB vector search, BM25 lexical search, RRF fusion, optional cross-encoder reranking, Gemini LLM via provider-independent interface, temporal engine, citation verification. |
| **Data Layer** | **Planned:** Empty `backend/app/db/`, `backend/app/models/`, `datasets/`. | PostgreSQL (relational app data), ChromaDB (legal corpus embeddings), BM25 index, private encrypted file storage. |
| **Infrastructure** | **Planned:** Empty `infrastructure/docker/`, `infrastructure/nginx/`. | Docker, Docker Compose, Nginx reverse proxy. |

---

## 2. High-Level Target System Architecture

Visual reference diagram in repository root: [NyayaAI System Architecture v1.1.png](NyayaAI%20System%20Architecture%20v1.1.png).

```mermaid
flowchart TB
    User["Citizens / Students / Researchers"]

    subgraph FE["Presentation Layer — Next.js (Implemented)"]
        UI_Comp["Complaint Assistant (/complaint)"]
        UI_Const["Constitution AI (/constitution)"]
        UI_Mgmt["Dashboard, Cases, Documents, Settings"]
        API_Client["Centralized Fetch API Client (src/services/api.ts)"]
    end

    subgraph Edge["Infrastructure Layer (Planned)"]
        Nginx["Nginx Reverse Proxy / TLS"]
    end

    subgraph BE["Backend Layer — FastAPI (Foundation Implemented)"]
        Main["FastAPI App + CORS + Health (/api/v1/health, /ready)"]
        Auth["JWT Auth, RBAC & Rate Limiting (Planned)"]
        Router["Rule-Based Intent & Emergency Router (Planned)"]
    end

    subgraph Orch["AI Orchestration Layer (Planned)"]
        Emerg["Emergency Route (112 / 100 / 1091)"]
        W_Comp["Complaint Intelligence Workflow"]
        W_Const["Constitution Q&A Workflow"]
        OOS["Out-of-Scope Polite Redirect"]
    end

    subgraph RAG["Legal Intelligence & RAG Layer (Planned)"]
        LLM_IF["Provider-Independent LLM Interface (Google Gemini)"]
        Emb["BGE Multilingual Embeddings"]
        Hybrid["Hybrid Retrieval: ChromaDB + BM25 + RRF"]
        Rerank["Optional Cross-Encoder Reranker"]
        Guard["Temporal Engine, Applicability & Citation Verification"]
        DocProc["Document Processor (PyMuPDF + OCR)"]
    end

    subgraph Data["Data Layer (Planned)"]
        PG[("PostgreSQL\nUsers, Cases, Chats, Drafts, Audits")]
        Chroma[("ChromaDB\nPublic Legal Corpus Vectors")]
        BM25[("BM25 Lexical Index")]
        Vault[("Private Encrypted File Storage")]
    end

    User --> UI_Comp & UI_Const & UI_Mgmt
    UI_Comp & UI_Const & UI_Mgmt --> API_Client
    API_Client --> Nginx --> Main
    Main --> Auth --> Router
    Router --> Emerg & W_Comp & W_Const & OOS

    W_Comp --> RAG
    W_Const --> RAG
    Emb --> Hybrid --> Rerank --> LLM_IF --> Guard
    Hybrid <--> Chroma
    Hybrid <--> BM25
    DocProc <--> Vault
    BE <--> PG
    BE <--> Vault
```

---

## 3. Frontend Architecture (`frontend/`)

- **Framework:** Next.js `16.4.6` using App Router, Turbopack, `cacheComponents: true`, and `partialPrefetching: true` ([`frontend/next.config.ts`](frontend/next.config.ts)).
- **Component Modularity:** Organized by domain (`chat`, `common`, `complaint`, `constitution`, `dashboard`, `documents`, `layout`, `navigation`) with strict TypeScript interfaces in [`frontend/src/types/index.ts`](frontend/src/types/index.ts).
- **API Communication:** Centralized Fetch client in [`frontend/src/services/api.ts`](frontend/src/services/api.ts) reading `NEXT_PUBLIC_API_URL` (default `http://localhost:8000/api/v1`), with an 8-second default timeout (`AbortController`), structured `ApiResult<T>` return wrapper, and graceful offline error reporting.
- **Demo Data Isolation:** Demonstration records live exclusively in [`frontend/src/data/demoData.ts`](frontend/src/data/demoData.ts) and are never mixed into API service modules.

---

## 4. Backend Architecture (`backend/`)

### Currently Implemented
- **Entry Point (`backend/app/main.py`):** Initializes FastAPI with OpenAPI docs (`/docs`, `/redoc`), configures `CORSMiddleware` from `settings.BACKEND_CORS_ORIGINS`, mounts `api_router` under `/api/v1`, and exposes `GET /`.
- **Configuration (`backend/app/core/config.py`):** Uses `pydantic-settings` (`BaseSettings`) with `.env` loading and `@lru_cache`.
- **Health Router (`backend/app/api/v1/endpoints/health.py`):** Exposes `GET /api/v1/health` and `GET /api/v1/ready`.

### Planned Modular Structure
- `app/api/v1/endpoints/`: Thin HTTP controllers for auth, complaints, constitution, cases, documents, and health.
- `app/schemas/`: Pydantic v2 request/response contracts.
- `app/models/` & `app/db/`: SQLAlchemy 2.0 ORM models, async/sync PostgreSQL session management, and Alembic migrations.
- `app/services/`: Domain services (auth, case management, document storage/OCR, audit logging, citation verification, temporal rules).
- `app/workflows/complaint/` & `app/workflows/constitution/`: Multi-stage orchestration pipelines.
- `app/rag/`: Embeddings, ChromaDB client, BM25 index, RRF merger, optional reranker, and provider-independent LLM adapter.

---

## 5. Data Responsibilities Separation

| Store | Responsibility | Strict Boundary |
| :--- | :--- | :--- |
| **PostgreSQL** | Users, auth tokens/sessions, cases, extracted facts, conversations, messages, document metadata, assessments, drafts, citation records, audit logs. | Primary relational source of truth. Do **not** use pgvector for vector search. |
| **ChromaDB** | Semantic vector embeddings of **public official Indian legal texts** (Constitution, Acts, verified judgments) with statutory metadata. | Approved vector database. Must **never** store confidential user-uploaded files. |
| **BM25 Index** | Exact lexical matching for Section numbers, Article numbers, Act titles, and legal terminology. | Complements ChromaDB semantic retrieval. |
| **Private File Storage** | Encrypted storage for user-uploaded PDFs/images and extracted OCR text. | Strictly scoped to the owning user; supports permanent deletion. |

---

## 6. AI Provider Abstraction & RAG Architecture (Planned)

### Provider-Independent LLM Interface
All LLM calls must go through an abstract base interface (e.g., `BaseLLMProvider` in `backend/app/rag/`) with a concrete `GeminiLLMProvider` implementation. Business workflows must never import vendor-specific SDKs directly, allowing seamless model swaps or local fallbacks.

### Hybrid Retrieval & Verification Flow

```mermaid
sequenceDiagram
    participant U as User (Next.js)
    participant API as FastAPI Router
    participant R as Safety & Intent Router
    participant Ret as Hybrid Retriever (ChromaDB + BM25 + RRF)
    participant LLM as Gemini (Provider Interface)
    participant Ver as Citation & Guardrail Verifier
    participant DB as PostgreSQL

    U->>API: POST /api/v1/complaints/{case_id}/chat
    API->>R: Rule-based emergency & scope check
    alt Immediate Danger Detected
        R-->>U: Immediate India 112 Emergency Guidance (No Delay)
    else Legal Complaint / Constitution Query
        R->>Ret: Normalized query + BGE embedding
        Ret-->>R: Top-K fused passages (RRF + optional rerank)
        R->>LLM: Grounded context + structured prompt
        LLM-->>Ver: Structured JSON response + citations
        Ver->>Ver: Verify sections/articles against indexed corpus
        Ver->>DB: Persist message, facts, citations & audit log
        Ver-->>U: Verified response + source links + disclaimer
    end
```

---

## 7. Document Ingestion Pipeline (Planned)

1. **Legal Corpus Ingestion (`scripts/ingestion/`):** Official Sources (`indiacode.nic.in`, `legislative.gov.in`, `egazette.gov.in`, `sci.gov.in`) -> PDF/HTML extraction (PyMuPDF / HTML parser) -> Text cleaning -> Section/Article-aware chunking -> Metadata & effective-date tagging -> BGE multilingual embedding -> Dual indexing in ChromaDB + BM25.
2. **User Document Processing (`backend/app/services/`):** User uploads file via `/documents` -> File type/size validation -> Encrypted private storage -> PyMuPDF text extraction (with OCR fallback for scanned PDFs/images) -> User confirmation of extracted facts -> Status updated in PostgreSQL.

---

## 8. Authentication, Error Handling, Logging & Deployment

- **Authentication Flow (Planned):** JWT access/refresh tokens issued by FastAPI `/api/v1/auth/login`, verified via dependency injection on protected routes with server-side case/document ownership checks.
- **Error Handling:** Frontend `apiClient` converts HTTP and network/timeout errors into structured `ApiErrorResponse` objects; FastAPI will use centralized exception handlers returning consistent JSON error payloads without leaking stack traces.
- **Logging & Monitoring (Planned):** Structured JSON logs recording request IDs, latency, model/prompt/corpus versions, and citation verification outcomes (with PII redaction).
- **Deployment Architecture (Planned):** Dockerized `frontend` (Next.js) and `backend` (FastAPI/Uvicorn) services orchestrated via Docker Compose alongside PostgreSQL and ChromaDB volumes, fronted by Nginx for reverse proxying and HTTPS termination.

