# NyayaAI — M2-17 Live Local Full-Stack E2E Test Report

**Date:** 2027-01-01  
**Branch:** `feature/redis-rate-limiter` · **HEAD:** `69878d8`  
**Stack Tested:** Next.js `16.4.6` (`next start` on `127.0.0.1:3000`) → BFF Proxy → FastAPI (`127.0.0.1:18000`, `CHROMA_PORT=18002`) → PostgreSQL (`5432`) + Redis (`6379`) + ChromaDB (`18002`, read-only).  
**External AI Calls:** **`0`** live Gemini API calls. **Corpus Mutations:** **`0`**.

## 1. Configuration Verification (Step 1 — Read-Only, Zero Secrets Printed)

| File | Key | Status |
| :--- | :--- | :--- |
| `backend/.env` | `CHROMA_PORT=18002` | **ABSENT** (`HAS_CHROMA_PORT=0`; defaults to `8002`) — passed via process env for M2-17 without modifying `.env` |
| `frontend/.env.local` | `BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1` | **ABSENT** (`HAS_BACKEND_INTERNAL_API_URL=0`; defaults to `8000` CivicBridge) — passed via process env for M2-17 without modifying `.env.local` |
| Existing Services | `5432`, `6379`, `18002` | All **LISTENING** and left untouched (zero restarts) |

## 2. Health Checks (Step 3)

| Endpoint | HTTP | Result |
| :--- | ---: | :--- |
| `GET http://127.0.0.1:18000/api/v1/health` | **`200`** | `{"status":"healthy","application":"NyayaAI","version":"1.0.0"}` |
| `GET http://127.0.0.1:18000/api/v1/ready` | **`200`** | `postgresql.ready=true`, `redis.ready=true` (`backend="redis"`), `chromadb.status="not_checked"` |
| `GET http://127.0.0.1:18000/api/v1/retrieval/health` | **`200`** | `constitution_bm25_loaded=true`, `bns_bm25_loaded=true`, `vector_enabled=false`, `rrf_constant=60` |
| `GET http://127.0.0.1:18002/api/v2/heartbeat` | **`200`** | `{"nanosecond heartbeat":...}` |
| `GET http://127.0.0.1:3000/api/v1/health` | **`200`** | `{"status":"healthy","application":"NyayaAI","version":"1.0.0"}` (BFF → FastAPI `18000` confirmed!) |

**Security Headers Verified Live on FastAPI:** `x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: strict-origin-when-cross-origin`, `permissions-policy: camera=(), microphone=(), geolocation=()`, `cache-control: no-store`.

## 3. End-to-End Test Matrix (Step 4 — `16 / 16 PASS`)

| # | Test Case | Result | Observed Evidence |
| ---: | :--- | :--- | :--- |
| 1 | Frontend routes (`12` App Router pages) | **PASS** | `12/12` returned `HTTP 200` |
| 2 | Unauthenticated protected endpoints | **PASS** | `/api/auth/session`, `/api/v1/conversations`, `/api/v1/complaints`, `/api/v1/sources` → all **`401`** |
| 3 | BFF CSRF protection | **PASS** | Bare `POST` → **`403`**, cross-origin `POST` → **`403`** |
| 4 | Register & Cookie Flags | **PASS** | `POST /api/auth/register` → **`201`**, `nyayaai_access_token` sets **`Secure; HttpOnly; SameSite=Lax`** |
| 5 | Authenticated session | **PASS** | `GET /api/auth/session` → **`200`** |
| 6 | Invalid login | **PASS** | Wrong password → **`401`** |
| 7 | Complaints CRUD (PostgreSQL) | **PASS** | `POST=201`, `GET=200`, `PUT=200`, `DELETE=200` |
| 8 | Conversations CRUD (PostgreSQL) | **PASS** | `POST=201`, `PATCH=200`, `GET=200`, `DELETE=204` |
| 9 | Constitution search (`Article 21`) | **PASS** | `GET /api/v1/constitution/search?q=Article+21` → **`200`** |
| 10 | BNS Section `106` commencement honesty | **PASS** | `GET /api/v1/bns/sections/106` → **`200`**, `not_in_force` present |
| 11 | Hybrid retrieval search matrix | **PASS** | `Article 32` → `200`, `5` candidates, top-1 **`Constitution of India — Article 32`**; `IPC 302` → `200`, **`0`** candidates, `temporal_warning=True` |
| 12 | `POST /api/v1/retrieval/answer` IPC abstention | **PASS** | **`200`**, `status="abstained"`, `abstained=True`, `X-Correlation-ID: m217-ipc-abstain` (`0` Gemini calls!) |
| 13 | Source Explorer API | **PASS** | `200`, sources: `['constitution_of_india_v2', 'bns_2023', 'bnss_2023', 'ipc_1860', 'bsa_2023']` |
| 14 | Logout & JWT Revocation | **PASS** | `logout=200`, post-session `401`, direct old JWT `/api/v1/users/me` → **`401`** |
| 15 | ChromaDB canary integrity (read-only) | **PASS** | `nyayaai_constitution_v2`: **`50`** (`dim=3072`), `nyayaai_bns_2023_v1`: **`50`** (`dim=3072`) |
| 16 | Redis sliding-window rate limit | **PASS** | Burst hit **`429`** on request `#28`, `Retry-After: 34` |

*(Note on test 4 & initial run: Python `httpx` omits `Secure` cookies over plain `http://`, proving `next start` enforces `Secure` properly; forwarding the extracted cookie header matched Chromium's loopback secure-context behavior. Two initial test-script schema key typos — `results` vs `candidates`, and `query` vs `question` — were corrected and re-verified `PASS`.)*

## 4. Cleanup Performed
- Deleted synthetic test accounts `m217_e2e_7b1df41802@example.com`, `m217_e2e_abd58e2198@example.com`, and `m217_ret_28956504@example.com` (and cascaded rows).
- Stopped temporary FastAPI (`18000`) and Next.js (`3000`) daemons cleanly.
- PostgreSQL, Redis, and ChromaDB left running and untouched.
