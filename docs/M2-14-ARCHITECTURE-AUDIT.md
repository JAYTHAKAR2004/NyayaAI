# NyayaAI — M2-14 Architecture Audit

**Status:** **VERIFIED (with documented architectural gaps for production deployment)**  
**Date:** 2027-01-01

## 1. Approved Stack Compliance (`AGENTS.md`)

| Layer | Approved Technology | Observed Implementation | Status |
| :--- | :--- | :--- | :--- |
| Frontend | Next.js (App Router), React, TypeScript, Tailwind CSS, Lucide React | Next.js `16.4.6`, React `19.3.0`, TypeScript `5.9.3`, Tailwind `4.3.3`, `lucide-react` `1.83.0` | **COMPLIANT** |
| Backend | Python, FastAPI | Python `3.12.6`, FastAPI `0.165.0`, Pydantic `2.14.4`, Starlette `1.10.0` | **COMPLIANT** |
| Relational DB | PostgreSQL | SQLAlchemy `2.1.9`, psycopg `3.3.9`, Alembic `1.20.1` (`9` migrations, head `a8d3f1c9e4b2`) | **COMPLIANT** |
| Vector DB | ChromaDB (never `pgvector`) | `chromadb==1.5.9`; pinned Docker Hub image digest in `infrastructure/m205-verify/docker-compose.m205.yml` | **COMPLIANT** |
| Lexical + Fusion | BM25 + RRF | `rank-bm25==0.2.2` + `UnifiedHybridRAGEngine` with RRF (`k=60`) | **COMPLIANT** |
| Distributed Rate Limit & Admission | Redis Lua | `redis==5.2.1`, fail-closed `RedisRateLimitStore` + `DocumentAdmissionController` | **COMPLIANT** |
| LLM Provider | Provider-independent interface | `llm_provider.py` + Gemini adapter; `GroundedLegalAnswerOrchestrator` decoupled | **COMPLIANT** |
| Document Isolation | Encrypted private storage + parser sandbox | AES-256-GCM (`cryptography==51.0.1`), `LocalPrivateStorageService`, hardened sidecar Dockerfile + seccomp | **COMPLIANT** |
| Infrastructure | Docker, Docker Compose, Nginx | **Partial** — `m205-verify` & `parser-sandbox` exist; `infrastructure/docker/` & `infrastructure/nginx/` are empty | **GAP (Deployment)** |

## 2. Boundary & Data Separation Audit

- **PostgreSQL vs ChromaDB:** Public legal corpora live in ChromaDB / JSONL files; private user accounts, cases, conversations, assessments, and document metadata live strictly in PostgreSQL.
- **Private Uploads vs Public Corpus:** `Settings._validate_document_storage_dir()` (`backend/app/core/config.py`) rejects any `DOCUMENT_STORAGE_DIR` pointing inside `storage/`, `legal_docs/`, `reports/`, or `chroma/`.
- **Frontend BFF Proxy:** Browser requests go through Next.js App Router `/api/v1/[...path]/route.ts` with `HttpOnly`, `SameSite=Lax`, `Secure` (prod) cookie storage and `verifySameOriginMutation()` CSRF protection.

## 3. Architectural Findings & Tech Debt

| ID | Severity | Component | Finding | Status |
| :--- | :--- | :--- | :--- | :--- |
| ARCH-01 | **MEDIUM** | `infrastructure/` | No unified production `docker-compose.yml`, backend/frontend `Dockerfile`, or Nginx TLS reverse-proxy config (`infrastructure/docker/` & `infrastructure/nginx/` are empty). | **OPEN (Owner/DevOps)** |
| ARCH-02 | **MEDIUM** | `.github/` | No automated CI/CD pipeline (no lint/test/build/security workflow). | **OPEN (Owner/DevOps)** |
| ARCH-03 | **LOW** | `backend/app/api/v1/endpoints/sources.py` | Runtime API imports `build_governance_source_registry` from `scripts.validate_corpus_governance` (couples API package to CLI script directory). | **OPEN (Tech Debt)** |
| ARCH-04 | **LOW** | `backend/test_chroma_connection.py` | Root-level script invokes `VectorRetriever()` at module import time, breaking bare `pytest` collection when ChromaDB is offline (must invoke `pytest tests`). | **OPEN (Tech Debt)** |
| ARCH-05 | **LOW** | `backend/app/api/v1/endpoints/documents.py` | `POST /documents/{id}/process` acquires a Redis admission slot (`lease_ms=30000`) but relies on lease expiry instead of explicit release on worker completion. | **OPEN (Tech Debt)** |
| ARCH-06 | **LOW** | `backend/.env.example` | Only lists `6` keys vs `13` in `backend/.env` and `50+` settings in `config.py`. | **OPEN (Docs/DX)** |
| ARCH-07 | **LOW** | Repo root | Three stray files (`erve amendment...`, `tatus --short`, `titution structural...`) remain from past shell mis-pastes. | **OPEN (Needs approval to delete)** |
