# NyayaAI — M2-16 Environment Configuration Reference

**Date:** 2027-01-01  
**Rule:** Zero secret values printed or committed.

## 1. Environment Templates Maintained

- [backend/.env.example](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/.env.example) — **Rewritten in M2-16** (removed old literal password `2004`; added all required/optional backend settings using exact `app/core/config.py` names).
- [frontend/.env.example](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/.env.example) — **Created in M2-16** (safe template for `BACKEND_INTERNAL_API_URL`, `NEXT_PUBLIC_API_URL`, and optional `APP_ORIGIN`).
- [infrastructure/m205-verify/.env.example](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/infrastructure/m205-verify/.env.example) — Preserved unchanged.

## 2. Key Name Drift Check (Local `backend/.env` Keys Only)

Present in `backend/.env` (`13` keys, values NOT inspected/printed):
- `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `API_V1_PREFIX`, `BACKEND_CORS_ORIGINS`, `DATABASE_URL`, `JWT_SECRET_KEY`, `GOOGLE_API_KEY`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL_NAME`, `RATE_LIMIT_BACKEND`, `WEB_CONCURRENCY`, `REDIS_URL`.

*(Note: `EMBEDDING_PROVIDER` and `EMBEDDING_MODEL_NAME` are ignored safely by `Settings(extra="ignore")` — they belong to indexing scripts. `CHROMA_PORT` is currently unset in `backend/.env` so it defaults to `8002`, while the running `nyayaai-m205-chromadb` container is on `18002`.)*

## 3. Local vs Production Separation

| Setting | Local Development | Production (When Resumed) |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | `production` (disables `/docs`, enables HSTS) |
| `BACKEND_CORS_ORIGINS` | `["http://localhost:3000"]` | `["https://nyayaai-zeta-two.vercel.app"]` (HTTPS only, no `*`) |
| `DATABASE_URL` | `postgresql+psycopg://...@localhost:5432/nyayaai_db` | `postgresql+psycopg://...@host:5432/db?sslmode=require` |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | **`rediss://...`** (TLS required by `config.py`) |
| `PARSER_BACKEND` | `auto` (default) | **`sidecar`** (`PARSER_SIDECAR_URL` + `>=32`-char token) |
| `DOCUMENT_ENCRYPTION_ENABLED` | `true` | `true` (cannot be `false`) |
| `JWT_SECRET_KEY` | Local generated secret | Separate `>=32`-char CSPRNG secret |
| `BACKEND_INTERNAL_API_URL` (Frontend) | `http://127.0.0.1:18000/api/v1` | `https://<backend-domain>/api/v1` |
| `APP_ORIGIN` (Frontend) | Optional locally | `https://nyayaai-zeta-two.vercel.app` |
