# Development Roadmap & Implementation Plan

| Metadata | Value |
| :--- | :--- |
| **Document Name** | PLAN.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.1 |
| **Last Updated** | 2026-12-18 |
| **Status** | Active Roadmap |

---

## 1. Current Project Status

| Area | Status | Verified Repository Evidence |
| :--- | :--- | :--- |
| Repository Structure & Documentation | **Completed** | All top-level modules scaffolded; core docs actively maintained |
| Frontend Application (`frontend/`) | **Completed** | Next.js 16 App Router routes (`/`, `/dashboard`, `/complaint`, `/constitution`, `/bns`, `/cases`, `/documents`, `/history`, `/settings`, `/login`), editorial Constitution/BNS UIs, Next.js BFF auth cookie routes (`frontend/src/app/api/auth/*`) |
| Backend Core, DB & Auth (`backend/`) | **In Progress** | FastAPI `create_app()`, strict `config.py`, PostgreSQL + 5 Alembic migrations, Argon2id (`pwdlib`) + timing defense, `PyJWT` access tokens + `token_version` revocation, `require_admin` RBAC, IDOR checks on complaints (`332` backend tests passing); **refresh tokens/`sessions` and document upload/OCR APIs remain Planned** |
| Legal Corpora & RAG (`backend/app/rag/`) | **In Progress** | Verified Constitution v2 & BNS 2023 JSONL corpora, deterministic BM25 retrievers, RRF/optional ChromaDB vector hook (`RAG_ENABLE_V2_VECTOR_RETRIEVAL=False` default), `/api/v1/constitution/*`, `/api/v1/bns/*`, `/api/v1/complaints/*` |
| Distributed Redis Rate Limiting (Phase 2B Steps 1–2.2E) | **Completed (Local Live Verified)** | Async `RateLimitStore` protocol, `InMemoryRateLimitStore`, `RedisClientManager`, atomic Lua sliding-window & bounded registries, `RedisRateLimitStore`, FastAPI lifespan/readiness `PING` integration, and live Redis 7.4 integration suite (`test_redis_live_integration.py`) verified |
| Production Infrastructure (`infrastructure/`) | **Planned** | Local Redis 7.4 Compose (`backend/docker-compose.redis.yml`) implemented; full-stack Dockerfiles, Nginx TLS termination, and multi-worker `rediss://` staging deployment remain Planned |

---

## 2. Milestone-Based MVP Roadmap

### Milestone 1 — Foundation & Frontend

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M1-01` | Initialize repository directory layout (`frontend/`, `backend/`, `datasets/`, `ml/`, `infrastructure/`, `scripts/`, `documentation/`, `tests/`) | None | P0 | **Completed** | Directories exist and match `ARCHITECTURE.md` |
| `M1-02` | Build complete Next.js 16 frontend (design system, reusable components, BNS/Constitution/Complaint UIs, API proxy/BFF layer) | `M1-01` | P0 | **Completed** | `npx tsc --noEmit`, `npm run lint`, and `npm run build` pass |
| `M1-03` | Initialize FastAPI app, `pydantic-settings` config, CORS middleware, and `/api/v1/health`, `/api/v1/ready` endpoints | `M1-01` | P0 | **Completed** | `backend/app/main.py`, `config.py`, `router.py`, `health.py` implemented |
| `M1-04` | Curate minimal project dependencies (`backend/requirements-minimal.txt`) and implement health/readiness tests (`backend/tests/test_health.py`) | `M1-03` | P0 | **Completed** | `requirements-minimal.txt` created and `test_health.py` passing (`requirements.txt` broad freeze remains available) |

### Milestone 2 — PostgreSQL, Authentication, Rate Limiting & Core Platform

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M2-01` | Configure PostgreSQL connection pool (`backend/app/db/`), SQLAlchemy 2.0 base, and Alembic migrations (`backend/migrations/versions/`) | `M1-04` | P0 | **Completed** | 5 Alembic migrations present; `/api/v1/ready` verifies `SELECT 1` |
| `M2-02` | Implement `users` model, Argon2 password hashing, email normalization, JWT access-token auth (`/api/v1/auth/register`, `login`, `logout`, `/users/me*`), plus refresh-token `sessions` (`refresh`) | `M2-01` | P0 | **In Progress** | Register, login (with dummy timing hash), logout (`token_version`), password change, `/users/me`, and RBAC **Completed**; refresh token `/auth/refresh` & `sessions` table remain **Planned** |
| `M2-02R` | **Phase 2B Distributed Redis Rate Limiting (Steps 1–2.2E):** Async `RateLimitStore`, `RedisClientManager`, Lua sliding-window + bounded registries, `RedisRateLimitStore`, FastAPI lifespan + `/api/v1/ready` `PING`, and live Redis 7.4 integration tests | `M2-02` | P0 | **Completed** | Mocked unit/lifecycle suites + 5 live Redis 7.4 integration tests (`test_redis_live_integration.py`) passing (`332` total backend tests) |
| `M2-03` | Implement Complaint & Legal Provision CRUD endpoints with server-side ownership (`user_id == current_user.id`) and `require_admin` RBAC | `M2-02` | P0 | **Completed** | Cross-user IDOR and unauthorized admin mutation tests pass |
| `M2-04` | Implement private encrypted Document Upload, extraction, OCR, storage intents, Redis admission, worker v2, key rotation, and deletion (`/api/v1/documents/*`) | `M2-02` | P1 | **In Progress (Partially Verified)** | Backend services, APIs, worker v2, FastAPI lifespan, **strict production `PARSER_BACKEND=sidecar` enforcement** (rejects omitted/`auto`/`docker_cli`/`subprocess` in production, zero fallback, nested shutdown closes Redis even after worker+parser errors), hardened HTTP sidecar (`sidecar_server.py`, `seccomp-sidecar.json`, `SidecarParserClient`, zero `docker.sock`), OCR orientation/±6° micro-deskew, PG 16 + Redis 7.4 + live sidecar E2E/restart + Docker Linux `overlayfs`/`tmpfs` passing; remaining: target Linux `ext4`/`xfs` `S_DEAD`/`dm-flakey` (`C-25`/`P-16`/`OD-15`), real scanned government-document OCR benchmark, unavailable source docs (`C-27`/Claude D–M, `QUARANTINED` exit workflow), and owner decisions (`OD-01`, `OD-02`, `OD-06`, `OD-12`, `OD-22`, `OD-23`) |
| `M2-05` | Align all frontend workflows (`frontend/src/services/*`) to live FastAPI endpoints & implement unified M2-05 Hybrid RAG Engine (`/api/v1/retrieval/*`) | `M2-03`, `M2-04` | P0 | **In Progress (RAG Backend Implemented)** | Unified Hybrid RAG Engine (`LegalQueryProcessor`, `CitationResolver`, `LegalCorpusRegistry`, `reciprocal_rank_fuse`, `LegalIdentifierReranker`, `UnifiedHybridRAGEngine`, `hybrid_evaluator`, migration `a8d3f1c9e4b2`, `/api/v1/retrieval/*`) implemented and offline-verified reusing Constitution v2 + BNS 2023; remaining: authoritative IPC 1860 corpus (`SOURCE NOT AVAILABLE`), live ChromaDB/embedding full-corpus benchmark, and frontend alignment |

### Milestone 3 — Legal Corpus Ingestion & Hybrid RAG

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M3-01` | Collect official legal texts (Constitution of India, IPC, BNS, CrPC, BNSS, IEA, BSA) from official government sources | `M1-01` | P0 | **In Progress** | Official Constitution & BNS 2023 Gazette PDFs audited; BNSS/IPC/BSA expansion ongoing |
| `M3-02` | Build deterministic extraction, cleaning, section/article-aware chunking, and metadata validation scripts (`scripts/ingestion/`) | `M3-01` | P0 | **In Progress** | Constitution v2 & BNS 2023 deterministic JSONL corpora built with commencement metadata |
| `M3-03` | Generate embeddings and index chunks into ChromaDB (`nyayaai_constitution_v2`) | `M3-02` | P0 | **In Progress** | Vector retriever implemented; disabled by default unless `RAG_ENABLE_V2_VECTOR_RETRIEVAL=True` |
| `M3-04` | Build BM25 lexical index, Reciprocal Rank Fusion (RRF), and optional cross-encoder reranker (`backend/app/rag/`) | `M3-03` | P0 | **In Progress** | Constitution & BNS BM25 retrievers and RRF helpers active |

### Milestone 4 — AI Provider & Dual Legal Workflows

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M4-01` | Implement provider-independent `BaseLLMProvider` interface and `GeminiLLMProvider` adapter | `M1-04` | P0 | **Completed** | Abstract provider layer prevents workflow lock-in |
| `M4-02` | Implement rule-based Emergency (`112`) and Out-of-Scope Intent Router + server-side PII masking | `M4-01` | P0 | **In Progress** | Rule-based safety checks preserved; full server-side PII masking coverage ongoing |
| `M4-03` | Build Module B: Constitution AI Tutor workflow (`/api/v1/constitution/*`) and BNS RAG endpoints (`/api/v1/bns/*`) | `M3-04`, `M4-01` | P0 | **Completed** | Structured grounded answers with commencement status & source citations |
| `M4-04` | Build Module A: Complaint Intelligence workflow (`/api/v1/complaints/*`) | `M2-03`, `M3-04`, `M4-02` | P0 | **In Progress** | Core complaint chat & persistence active; full multi-stage screening/draft refinement ongoing |

### Milestone 5 — Testing, Evaluation & Deployment

| Task ID | Description | Dependencies | Priority | Status | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `M5-01` | Implement unit, integration, API, security, and legal-safety test suites (`backend/tests/`) | `M4-03`, `M4-04` | P0 | **In Progress** | `332` backend tests passing (including offline security + live Redis 7.4 integration); document/OCR suites pending `M2-04` |
| `M5-02` | Run full automated RAG & ML evaluation suite (Precision@K, Recall@K, MRR, nDCG@K, citation precision, temporal accuracy) in `ml/evaluation/` | `M4-04` | P1 | **Planned** | Automated benchmark evaluation report documented |
| `M5-03` | Create production Dockerfiles, full-stack `docker-compose.yml`, Nginx TLS reverse proxy (`infrastructure/`), and verify multi-worker TLS `rediss://` Redis in staging | `M5-01` | P1 | **Planned** | Full stack boots with TLS termination, `WEB_CONCURRENCY > 1`, and health probes passing |

---

## 3. Open Review Items & Technical Risks (Tracked)

The following low-severity items from Phase 2B Steps 2.2C and 2.2D independent security/lifecycle reviews remain open and explicitly tracked:
1. **Offset-based `ZRANGE` ghost pagination rank shift:** `sweep_ghost_members(start=...)` caps single-request cleanup at `max_ghost_sweep_batches * ghost_sweep_batch_size` (`4 × 64 = 256` entries); concurrent expirations or score updates between batches can shift boundary ranks or defer ghosts beyond rank 256 to subsequent requests ([`redis_registry.py`](backend/app/core/redis_registry.py), [`redis_store.py`](backend/app/core/redis_store.py)).
2. **Non-transactional mid-Lua OOM during login:** In `LOGIN_RATE_LIMIT_LUA_SCRIPT`, `ZADD` on `primary_bucket` executes before account/quota writes; a Redis OOM mid-script fails closed with HTTP `503` (blocking endpoint execution) while leaving the primary event recorded with a 60s TTL ([`redis_store.py`](backend/app/core/redis_store.py)).
3. **Narrow `/api/v1/ready` boot-recovery vs. shutdown race:** When booted while Redis is down (`client is None`), `readiness_check` checks `redis_lifespan_active` before `redis_manager.startup(verify_ping=True)` acquires `_lock`; simultaneous ASGI shutdown could complete `close()` before `startup()` runs ([`health.py`](backend/app/api/v1/endpoints/health.py), [`main.py`](backend/app/main.py)).
4. **Pending Production Verification:** Multi-worker (`WEB_CONCURRENCY > 1`) concurrency under Uvicorn/Gunicorn workers, Redis Cluster multi-node `CROSSSLOT` routing, and TLS `rediss://` verification await `M5-03` staging infrastructure.

---

## 4. Future Post-MVP Improvements

- Full Hindi (`हिन्दी`) and Gujarati (`ગુજરાતી`) UI and legal response localization.
- Voice-to-text complaint intake.
- Expanded State legislation and High Court judgment corpora.
- Optional read-only MCP tool servers (`MCP_CONNECTION.md`).
- Advocate-oriented case brief export.

