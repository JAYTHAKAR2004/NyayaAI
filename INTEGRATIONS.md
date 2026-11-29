# External & Internal Integrations

| Metadata | Value |
| :--- | :--- |
| **Document Name** | INTEGRATIONS.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Frontend-Backend HTTP Client Implemented; All External Services Planned |

---

## 1. Integration Summary Matrix

| Integration | Purpose | Current Status |
| :--- | :--- | :--- |
| **Frontend <-> Backend (HTTP/REST)** | Next.js Fetch client communicating with FastAPI `/api/v1` | **Implemented (Health check verified; domain routes planned)** |
| **Google Gemini LLM** | Context-grounded legal reasoning & structured outputs via provider-independent interface | **Planned** (`google-genai` present in `requirements.txt`, no adapter code yet) |
| **PostgreSQL** | Relational persistence for users, cases, chats, documents, and audits | **Planned** (`SQLAlchemy` present in `requirements.txt`, no DB code yet) |
| **ChromaDB** | Approved vector database for semantic legal corpus retrieval | **Planned** (`chromadb==1.1.1` present in `requirements.txt`, no client code yet) |
| **BGE Multilingual Embeddings** | Dense embeddings for English/Hindi/Gujarati legal queries and corpus chunks | **Planned** |
| **BM25 Lexical Retrieval** | Exact keyword & section-number matching | **Planned** |
| **Reciprocal Rank Fusion (RRF)** | Rank fusion merging ChromaDB + BM25 results | **Planned** |
| **Cross-Encoder Reranking** | Optional second-stage precision reranking | **Planned (Optional)** |
| **PyMuPDF & OCR** | PDF text extraction and scanned document OCR | **Planned** (`PyMuPDF`, `pytesseract` present in `requirements.txt`) |
| **Docker & Nginx** | Containerization and reverse proxy | **Planned** (`infrastructure/docker/`, `infrastructure/nginx/` empty) |

---

## 2. Frontend-Backend Communication

- **Purpose:** Connect the Next.js UI to FastAPI REST endpoints.
- **Architecture:** Centralized Fetch wrapper in [`frontend/src/services/api.ts`](frontend/src/services/api.ts) consumed by domain services (`complaintService.ts`, `constitutionService.ts`, `caseService.ts`, `documentService.ts`).
- **Configuration & Env Vars:** `NEXT_PUBLIC_API_URL` (default `http://localhost:8000/api/v1`); backend `BACKEND_CORS_ORIGINS=["http://localhost:3000"]`.
- **Data Flow:** UI triggers service -> Fetch request with 8s `AbortController` timeout -> FastAPI CORS middleware -> `/api/v1/*` router -> JSON response wrapped in `ApiResult<T>`.
- **Error Handling:** Network failures, timeouts, and non-2xx responses return `{ ok: false, error: ApiErrorResponse }` without crashing the UI or faking success.
- **Security:** CORS allow-list enforced on backend; JWT `Authorization` headers will be attached once auth is implemented.
- **Status:** **Implemented and verified** for `/api/v1/health`; domain endpoints **Planned**.

---

## 3. Google Gemini LLM Integration (Planned)

- **Purpose:** Generate plain-language explanations, structured fact extractions, applicability analyses, and preliminary complaint drafts grounded strictly in retrieved legal context.
- **Architecture:** Encapsulated behind an abstract `BaseLLMProvider` interface in `backend/app/rag/` (concrete `GeminiLLMProvider` using `google-genai` or `langchain-google-genai`).
- **Configuration & Env Vars:** `GEMINI_API_KEY`, `GEMINI_MODEL` (e.g., `gemini-2.5-flash` or configured model), `LLM_TIMEOUT_SECONDS`, `LLM_TEMPERATURE`.
- **Data Flow:** PII-masked prompt + retrieved statutory/constitutional context -> `GeminiLLMProvider` -> structured JSON output -> Citation & Guardrail Verifier.
- **Error Handling:** Bounded retries with exponential backoff on `429`/`503`; graceful fallback error to user if provider is unreachable (never fabricates answers).
- **Security:** API key stored exclusively in server-side `.env`; PII masking runs prior to outbound API calls.

---

## 4. PostgreSQL Integration (Planned)

- **Purpose:** Primary relational datastore for application state, user accounts, cases, chats, documents metadata, and audit logs.
- **Architecture:** SQLAlchemy 2.0 engine and session dependency in `backend/app/db/`, ORM models in `backend/app/models/`, migrations via Alembic (proposed).
- **Configuration & Env Vars:** `DATABASE_URL` (e.g., `postgresql+psycopg://user:pass@localhost:5432/nyayaai`).
- **Error Handling:** Connection pooling with `pool_pre_ping=True`; readiness probe (`GET /api/v1/ready`) will check DB connectivity.
- **Security:** Least-privilege DB user, parameterized queries via ORM, encrypted backups.

---

## 5. ChromaDB Integration (Planned)

- **Purpose:** Approved vector database for semantic search over official Indian legal texts (Constitution, Statutes, Judgments).
- **Architecture:** Persistent ChromaDB client in `backend/app/rag/` querying versioned collections (`indian_constitution_v1`, `indian_statutes_v1`, `indian_judgments_v1`) with metadata filters (e.g., `effective_date`).
- **Configuration & Env Vars:** `CHROMA_PERSIST_DIRECTORY` (or `CHROMA_HOST` / `CHROMA_PORT` in client-server Docker mode).
- **Error Handling:** Timeout guards; if ChromaDB is unavailable, return `503 Service Unavailable` rather than falling back to ungrounded LLM generation.
- **Security:** Stores **public official legal corpus only** — never user-uploaded private documents.

---

## 6. BGE Embeddings, BM25, RRF & Optional Reranking (Planned)

- **BGE Multilingual Embeddings:** Converts queries and legal chunks into dense semantic vectors supporting English and Indian languages; configured via `EMBEDDING_MODEL_NAME` (e.g., `BAAI/bge-m3`).
- **BM25 Retrieval:** Maintains an exact lexical index over statutory/constitutional chunks so exact queries like `"Article 21"` or `"Section 420"` rank accurately.
- **Reciprocal Rank Fusion (RRF):** Combines semantic (`ChromaDB`) and lexical (`BM25`) ranked lists using $\text{score}(d) = \sum \frac{1}{k + \text{rank}_i(d)}$ (typically $k=60$).
- **Optional Cross-Encoder Reranking:** Re-scores top fused candidates before context assembly when latency budgets allow; toggled via feature flag (`ENABLE_RERANKER=false` by default).

---

## 7. Document Processing & OCR (Planned)

- **Purpose:** Extract readable text from user-uploaded PDFs (using **PyMuPDF**) and scanned images/PDFs (using **OCR** such as Tesseract or PaddleOCR).
- **Configuration & Env Vars:** `UPLOAD_STORAGE_DIR`, `MAX_UPLOAD_SIZE_MB=15`, `TESSERACT_CMD` (on Windows).
- **Data Flow:** Upload -> MIME/magic-byte validation -> Encrypted private storage -> PyMuPDF text extraction -> If scanned/empty text, run OCR -> Store extracted text encrypted -> Update status to `Processed` only on verified completion.
- **Error Handling:** Corrupted or encrypted PDFs set status to `Processing Failed` with a clear user message.

---

## 8. Docker & Nginx Infrastructure (Planned)

- **Docker / Docker Compose (`infrastructure/docker/`):** Multi-service setup (`frontend`, `backend`, `postgres`, `chromadb`, `nginx`) with persistent volumes and health checks.
- **Nginx (`infrastructure/nginx/`):** Routes `/` to Next.js (`:3000`), `/api/` and `/docs` to FastAPI (`:8000`), enforces request body size limits (`client_max_body_size 15M`), security headers, and TLS termination.

