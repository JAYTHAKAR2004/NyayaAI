# NyayaAI — M2-14 Production Readiness Report

**Milestone:** M2-14 — Production Readiness  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**Status:** **PARTIALLY READY (Code, Local Latency, Auth/Security Controls & Backups Verified; External Production Gates Open)**  
*(No production deployment, feature flag activation, or destructive action was performed.)*

---

## 1. Security Audit Summary

| Control | Observed Implementation / Verification | Status |
| :--- | :--- | :--- |
| JWT Auth & Revocation | `get_current_user` validates signature, `exp`, UUID `sub`, integer `token_version` (`logout` revokes immediately → `401`). | **PASS (Live verified)** |
| Authorization / Ownership | `resource.user_id == current_user.id` enforced on `/api/v1/conversations/*`, `/api/v1/retrieval/answer` (`conversation_id`), and documents/cases. Cross-user access returns `403`. | **PASS (Live + pytest)** |
| BFF Cookie & CSRF Protection | `nyayaai_access_token` sets `HttpOnly`, `SameSite=Lax`, `Secure` (in `NODE_ENV=production`), `Max-Age=1800`. `verifySameOriginMutation()` rejects cross-site requests with `403`. | **PASS (Live verified)** |
| Rate Limiting | Redis-backed sliding-window limiter (`RATE_LIMIT_BACKEND=redis`, `nyayaai:{rl}:*`); live `429` verified on request `#26` with `Retry-After: 59`. | **PASS (Live verified)** |
| Input Validation & Mass Assignment | Pydantic v2 `extra="forbid"` rejects spoofed `user_id` and invalid UUIDs (`422`); blank/oversized (`>1000` chars) rejected (`422`). | **PASS (Live verified)** |
| Production Config Guardrails | `Settings` (`backend/app/core/config.py`) rejects weak/short JWT secrets (`<32` chars), wildcard/loopback/HTTP CORS origins, non-TLS `redis://` URLs, non-sidecar `PARSER_BACKEND`, and disabled document encryption in `ENVIRONMENT=production`. | **PASS (Code inspected)** |
| Prompt Injection & Grounding | Untrusted source framing (`<retrieved_source trust="untrusted_data">`), untrusted history framing, citation validator rejects fabricated Articles/Sections/chunk IDs. | **PASS (pytest)** |
| Sensitive Data Logging | Structured logs omit passwords, JWTs, API keys, and full legal conversation text (log `query_id`, `user_id`, `conversation_id`, timings, status only). | **PASS (Code inspected)** |
| External Secret Scan | `.env` and `.env.local` never printed or committed; zero secrets exposed in reports. | **PASS** |

---

## 2. Live Performance & Latency Benchmarks

Measured live against the running stack (`localhost:5432`, `127.0.0.1:6379`, `127.0.0.1:18002`, `127.0.0.1:18000`):

| Probe | Samples | Min | p50 (Median) | Max |
| :--- | ---: | ---: | ---: | ---: |
| PostgreSQL `SELECT 1` | 10 | `0.88 ms` | **`1.14 ms`** | `3.01 ms` |
| Redis `PING` | 10 | `1.39 ms` | **`2.26 ms`** | `36.02 ms` |
| ChromaDB `/api/v2/heartbeat` | 5 | `11.64 ms` | **`18.24 ms`** | `216.23 ms` |
| FastAPI `/api/v1/health` | 10 | `11.85 ms` | **`16.90 ms`** | `583.63 ms` |
| FastAPI `/api/v1/retrieval/health` | 10 | `13.55 ms` | **`30.66 ms`** | `407.53 ms` |
| BM25 Retrieval Evaluation (`m207` offline) | 26 queries | — | **`31.23 ms` mean** | — |

---

## 3. Observability & Resilience

- **Correlation ID Propagation:**
  - `backend/app/api/v1/endpoints/retrieval.py` now returns `X-Correlation-ID` on **both** `200` and `HTTPException` (`400`/`403`/`404`/`500`/`503`) responses (fixed during M2-10).
  - `frontend/src/app/api/v1/[...path]/route.ts` now forwards validated incoming `x-correlation-id` request headers (`^[A-Za-z0-9._-]{1,64}$`) **and** returns `x-correlation-id` + `retry-after` response headers.
- **Liveness vs Readiness:**
  - `GET /api/v1/health`: HTTP `200` (`healthy`).
  - `GET /api/v1/ready`: HTTP `200` (`ready`, `postgresql.ready=true`, `redis.ready=true`, `chromadb.status="not_checked"` when optional vector flag is disabled). Returns `503` if PostgreSQL or required Redis is unavailable.
- **Graceful Degradation:**
  - Unavailable IPC corpus abstains deterministically (`0` LLM calls, `temporal_warnings` + `missing_source_warnings`).
  - LLM provider failure returns sanitized `provider_error` without persisting a bad assistant turn or creating an orphan conversation.

---

## 4. Infrastructure, Deployment & Backup Verification

| Item | Verified Status |
| :--- | :--- |
| Pre-relocation backups | `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` — **`13` files, `42.91 MB`**, `SHA256SUMS.txt` verified **`12/12 OK, 0 FAIL`**. |
| Disk headroom | `C:\`: `9.15 GB` free; `D:\`: `148.59 GB` free. |
| Docker infrastructure files present | `infrastructure/m205-verify/docker-compose.m205.yml`, `infrastructure/parser-sandbox/{Dockerfile,docker-compose.parser.yml,seccomp-parser.json,seccomp-sidecar.json,sidecar_server.py}`. |
| Safety lock flags | `PHASE_2B_LIVE_EXECUTION_ENABLED=False`, `CLI_LIVE_CLIENT_WIRING_ENABLED=False`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED=False`, `NYAYAAI_ENABLE_V2_INDEXING` unset. |

---

## 5. Remaining Risks & Pre-Production Release Checklist

- [ ] **External TLS & Reverse Proxy:** Configure HTTPS termination (Nginx/LB) and `rediss://` TLS Redis URL; set `BACKEND_CORS_ORIGINS` to production HTTPS domain(s) only.
- [ ] **Parser Sandbox Sidecar:** Deploy parser sidecar with `PARSER_BACKEND="sidecar"` and a strong `>=32`-char `PARSER_SIDECAR_TOKEN`.
- [ ] **Interactive Browser E2E:** Run live Chrome verification across `/login`, `/assistant`, `/history`, rename/delete, and refresh persistence once Chrome remote debugging is enabled.
- [ ] **Corpus Legal Review & Full Indexing:** Complete human legal review and explicit owner billing authorization before indexing the remaining `1,151` chunks.
- [ ] **IPC 1860 / BNSS 2023 / BSA 2023:** Keep IPC clearly marked `source_missing` until official texts are acquired and audited.
- [ ] **Pre-existing Frontend Test Loader & Unscoped Lint:** `frontend/tests/register-alias.mjs` lacks `.tsx`/`next/*` resolution (worked around with scratch loader during verification), and unscoped `npm run lint` previously hung >21 min (scoped ESLint passed cleanly).
- [ ] **Automated Restore Drill:** Run a periodic isolated restore test from `pre_relocation_20261230` (or fresh backup) before public launch.
