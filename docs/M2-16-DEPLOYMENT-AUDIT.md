# NyayaAI — M2-16 Deployment Audit

**Date:** 2027-01-01  
**Branch:** `feature/redis-rate-limiter` · **HEAD:** `69878d8` (`chore: complete M2-15 deployment preparation and Vercel frontend setup`)  
**Decision:** **Pause paid cloud hosting (Render). Prioritize local full-stack operation while preserving the existing live Vercel frontend.**

## 1. Current Cloud Deployment Status

| Component | Target | Status | Findings |
| :--- | :--- | :--- | :--- |
| Frontend | Vercel (`jaythakar2004s-projects/nyayaai`, Hobby) | **LIVE (`HTTP 200`)** | https://nyayaai-zeta-two.vercel.app — serves all `20/20` routes with security headers; **untouched** in M2-16 |
| Frontend → Backend API | Vercel BFF (`/api/v1/health`) | **UNCONNECTED (`HTTP 503`)** | Expected — returns sanitized `{"detail":"Unable to reach NyayaAI backend service. Please try again later."}` (zero `localhost` leak) |
| Backend | Render (paused) | **FAILED STARTUP / PAUSED** | Render startup failed because required env vars **`JWT_SECRET_KEY`** and **`DATABASE_URL`** were missing; paid Postgres tier declined |
| Cloud Database / Redis / Chroma | Render / Managed | **NOT PROVISIONED** | No paid cloud resources created |

## 2. Deployment-Specific Issues & Findings Identified

| ID | Severity | Location | Finding | Resolution |
| :--- | :--- | :--- | :--- | :--- |
| D-01 | **HIGH** | Render config | Missing `JWT_SECRET_KEY` and `DATABASE_URL` blocked FastAPI startup (`Settings` fail-closed validation). | Documented in `M2-16-ENVIRONMENT-CONFIGURATION.md`; Render paused via header note in `render.yaml`. |
| D-02 | **HIGH** | `.gitignore:34` | `backend/data/legal_corpus/bns/bns_chunks.jsonl` is gitignored (`/backend/data/`) — deploying from GitHub omits all BNS 2023 BM25 chunks. | Works **locally** (file exists on disk). Must be resolved before any future cloud deploy. |
| D-03 | **MEDIUM** | `backend/.env.example` | Previously contained a literal numeric password (`2004`) and only `8` lines (missing `JWT_SECRET_KEY`, `REDIS_URL`, `CHROMA_*`, etc.). | **Fixed in M2-16:** replaced with safe placeholder template covering all required & optional settings. |
| D-04 | **MEDIUM** | `frontend/.env.example` | Did not exist. | **Created in M2-16** with safe local dev defaults (`BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1`). |
| D-05 | **MEDIUM** | Local port coexistence | CivicBridge occupies local port **`8000`** (`civicbridge-citizen-portal-backend`), while `frontend/src/lib/serverBackend.ts` & `backend/app/core/config.py` default to `8000`. | Documented running local NyayaAI FastAPI on **`18000`** with `BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1`. |
| D-06 | **LOW** | `backend/.env` / `config.py` | `CHROMA_PORT` defaults to `8002`, while the running healthy container `nyayaai-m205-chromadb` listens on **`18002`** (`nyayaai_bns_2023_v1`: 50, `nyayaai_constitution_v2`: 50). | Documented in `backend/.env.example` & local setup guide (`backend/.env` not modified without approval). |
| D-07 | **LOW** | `backend/requirements-minimal.txt` | Omits `cryptography==51.0.1` required by M2-04. | Always install from `backend/requirements.txt`. |

## 3. Hardcoded `localhost` Scan (`backend/app` & `frontend/src`)

Only **3** safe development fallback defaults exist (none leaked to production Vercel bundles or 503 responses):
1. `backend/app/core/config.py:74` — `"http://localhost:3000"` *(explicitly rejected when `ENVIRONMENT=production`)*
2. `frontend/src/lib/serverBackend.ts:16` — `"http://localhost:8000/api/v1"` *(overridden at runtime by `BACKEND_INTERNAL_API_URL`)*
3. `frontend/src/services/api.ts:4` — `process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"` *(not used by browser BFF calls)*
