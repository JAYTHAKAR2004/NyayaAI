# NyayaAI — M2-15 Environment Variable Matrix

**Date:** 2027-01-01  
**Rule:** Zero secret values printed or committed. Exact variable names verified from `backend/app/core/config.py`, `frontend/src/lib/serverBackend.ts`, and `infrastructure/parser-sandbox/docker-compose.parser.yml`.

## 1. Name Mismatch Corrections (Prompt Examples vs Actual Code)

| Prompt Example | Actual Variable Name in Code | Action |
| :--- | :--- | :--- |
| `APP_ENV` | **`ENVIRONMENT`** | Use `ENVIRONMENT=production` |
| `GEMINI_API_KEY` | **`GOOGLE_API_KEY`** | Use `GOOGLE_API_KEY` |
| `GEMINI_MODEL` | **`LLM_MODEL_NAME`** | Use `LLM_MODEL_NAME` (currently defaults to `gemini-3.8-flash` — verify model ID!) |
| `CHROMA_COLLECTION` | **`CHROMA_V2_COLLECTION`** | Use `CHROMA_V2_COLLECTION=nyayaai_constitution_v2` (BNS collection `nyayaai_bns_2023_v1` is hardcoded in `bns_v2_adapter.py`) |
| `LOG_LEVEL` | *(Not in `Settings`)* | Pass `--log-level info` to `uvicorn` |
| `PORT` | *(Render-injected)* | Used directly in `uvicorn --port $PORT` |

## 2. Render — `nyayaai-backend` (FastAPI Web Service)

| Variable | Secret? | Prod Value / Format | Required? |
| :--- | :--- | :--- | :--- |
| `PYTHON_VERSION` | No | `3.12.6` | Yes |
| `ENVIRONMENT` | No | `production` | Yes |
| `API_V1_PREFIX` | No | `/api/v1` | Yes |
| `WEB_CONCURRENCY` | No | `1` (or match workers; requires Redis if `>1`) | Yes |
| `BACKEND_CORS_ORIGINS` | No | JSON array of HTTPS origins, e.g. `["https://<app>.vercel.app"]` | Yes |
| `DATABASE_URL` | **Yes** | `postgresql+psycopg://user:pass@host:5432/db?sslmode=require` | Yes |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | No | Explicit positive ints sized for DB plan | Recommended |
| `DB_STATEMENT_TIMEOUT_MS` / `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS` / `DB_LOCK_TIMEOUT_MS` | No | Positive ints (e.g. `15000`, `30000`, `5000`) | Recommended |
| `RATE_LIMIT_BACKEND` | No | `redis` | Yes (prod multi-worker) |
| `REDIS_URL` | **Yes** | **`rediss://...`** (TLS required in prod!) | Yes |
| `JWT_SECRET_KEY` | **Yes** | `>= 32`-char CSPRNG secret | Yes |
| `JWT_ALGORITHM` | No | `HS256` (default) | Optional |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `30` (default) | Optional |
| `LLM_PROVIDER` | No | `gemini` | Yes |
| `LLM_MODEL_NAME` | No | Verify valid Gemini model ID | Yes |
| `GOOGLE_API_KEY` | **Yes** | Gemini API key (server-only) | Yes (for live Q&A) |
| `RAG_ENABLE_V2_VECTOR_RETRIEVAL` | No | `false` initially until ChromaDB deployed & verified | Yes |
| `CHROMA_HOST` / `CHROMA_PORT` | No | Private hostname / `8000` (once Chroma deployed) | When vector enabled |
| `CHROMA_V2_COLLECTION` | No | `nyayaai_constitution_v2` | Yes |
| `DOCUMENT_ENCRYPTION_ENABLED` | No | `true` (cannot be `false` in prod) | Yes |
| `DOCUMENT_ENCRYPTION_KEY` | **Yes** | 32-byte key (64-hex or URL-safe base64) | Yes (for doc APIs) |
| `PARSER_BACKEND` | No | **`sidecar`** (enforced in prod!) | Yes |
| `PARSER_SIDECAR_URL` | No | Internal URL e.g. `http://nyayaai-parser-sandbox:8090` | Yes |
| `PARSER_SIDECAR_TOKEN` | **Yes** | `>= 32`-char CSPRNG secret matching sidecar | Yes |

## 3. Render — `nyayaai-parser-sandbox` (Private Service, When Deployed)

| Variable | Secret? | Value |
| :--- | :--- | :--- |
| `NYAYA_PARSER_SIDECAR_HOST` | No | `0.0.0.0` |
| `NYAYA_PARSER_SIDECAR_PORT` | No | `8090` |
| `NYAYA_PARSER_SIDECAR_TOKEN` | **Yes** | Same `>= 32`-char token as backend `PARSER_SIDECAR_TOKEN` |

## 4. Vercel — Next.js Frontend

| Variable | Visibility | Prod Value / Format | Required? |
| :--- | :--- | :--- | :--- |
| `BACKEND_INTERNAL_API_URL` | **Server-only (runtime)** | `https://<render-service>.onrender.com/api/v1` (NO trailing slash) | **Yes (recommended)** |
| `APP_ORIGIN` | **Server-only (runtime)** | `https://<your-prod-domain>.vercel.app` (exact origin for CSRF!) | **Yes (strongly recommended)** |
| `ALLOWED_APP_HOSTS` | Server-only (optional) | Comma-separated hostnames (only if multiple approved preview/prod domains) | Optional |
| `NEXT_PUBLIC_API_URL` | Client bundle (build-time) | Leave unset or set to public API URL (BFF routes ignore it when `BACKEND_INTERNAL_API_URL` is set) | Optional |

**NEVER** place `GOOGLE_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `DOCUMENT_ENCRYPTION_KEY`, or `PARSER_SIDECAR_TOKEN` in Vercel or any `NEXT_PUBLIC_*` variable!
