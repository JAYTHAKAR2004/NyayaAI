# NyayaAI — M2-15 Step-by-Step Deployment Runbook

**Date:** 2027-01-01  
**Status:** **PENDING OWNER APPROVAL — NO STEPS EXECUTED.**

## Phase 1 — Pre-Deploy Fixes & Git Prep
1. Review and commit M2-10 through M2-15 changes on approved release branch (`main` or `feature/redis-rate-limiter`).
2. Confirm `backend/data/legal_corpus/bns/bns_chunks.jsonl` is available to Render (either committed to Git or mounted onto persistent storage — see Finding in `M2-15-FINAL-CLOSURE-REPORT.md`!).
3. Resolve `REDIS_URL` TLS requirement (`rediss://` managed Redis like Upstash or Render Key Value external TLS URL with IP allowlist).
4. Prepare `DATABASE_URL` with **`postgresql+psycopg://`** driver prefix and **`sslmode=require`**.
5. Generate high-entropy CSPRNG secrets (`>= 32` chars) for `JWT_SECRET_KEY`, `PARSER_SIDECAR_TOKEN`, and 32-byte `DOCUMENT_ENCRYPTION_KEY`.
6. Verify valid Gemini model ID for `LLM_MODEL_NAME` (currently defaulted to `gemini-3.8-flash` in `config.py`).

## Phase 2 — Provision Infrastructure on Render (Same Region!)
1. Confirm no duplicate services exist in Render Dashboard.
2. Provision paid PostgreSQL (`basic-256mb` or `0.5c-1g` — NOT Free).
3. Provision TLS Redis (`rediss://`, `noeviction` policy).
4. Provision `nyayaai-parser-sandbox` Private Service using `infrastructure/parser-sandbox/Dockerfile` (`NYAYA_PARSER_SIDECAR_TOKEN`).
5. *(When vector retrieval is approved)* Provision `nyayaai-chromadb` Private Service with pinned digest + `5 GB` Persistent Disk (`/data`, `IS_PERSISTENT=TRUE`).
6. Create `nyayaai-backend` Web Service (`rootDir: backend`, `requirements.txt`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --log-level info`, `healthCheckPath: /api/v1/health`, `autoDeployTrigger: off`, `RAG_ENABLE_V2_VECTOR_RETRIEVAL=false`).
7. Configure all env vars per `M2-15-ENVIRONMENT-VARIABLE-MATRIX.md`.

## Phase 3 — Database Migration & Backend Verification
1. Verify fresh Postgres backup exists.
2. Run `alembic upgrade head` **once** from Render Shell; confirm head `a8d3f1c9e4b2`.
3. Verify `GET https://<render>.onrender.com/api/v1/health` → `200` and `/api/v1/ready` → `200`.

## Phase 4 — Vercel Frontend Setup & Integration
1. Confirm no existing NyayaAI Vercel project on older pages.
2. Import GitHub repo with Root Directory **`frontend`**, Node `22.x`, Install `npm ci`, Build `npm run build`.
3. Set `BACKEND_INTERNAL_API_URL=https://<render>.onrender.com/api/v1` and `APP_ORIGIN=https://<prod>.vercel.app`.
4. Update Render `BACKEND_CORS_ORIGINS=["https://<prod>.vercel.app"]` and redeploy backend.
5. Execute all 17 checks in `M2-15-PRODUCTION-TEST-PLAN.md` and record real outputs.
