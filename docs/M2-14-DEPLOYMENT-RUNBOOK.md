# NyayaAI — M2-14 Deployment Runbook (Draft — Pending Owner Approval)

**Date:** 2027-01-01  
**Status:** **DRAFT — No production deployment performed.**

## 1. Prerequisites & Missing Infrastructure Artifacts

Before production deployment, create and review:
- Unified production `docker-compose.yml` under `infrastructure/docker/` (currently empty).
- Backend and frontend multi-stage Dockerfiles (non-root users, pinned base image digests).
- Nginx/LB TLS reverse proxy configuration under `infrastructure/nginx/` (currently empty) forwarding `X-Correlation-ID`, `Idempotency-Key`, and HTTPS termination.
- CI/CD workflow under `.github/workflows/` (lint, typecheck, tests, build, `pip-audit`, `npm audit`).

## 2. Mandatory Production Environment Checklist (`Settings` Enforced)

| Variable | Production Requirement |
| :--- | :--- |
| `ENVIRONMENT` | `production` (disables `/docs`, `/redoc`, `/openapi.json`; enables HSTS) |
| `JWT_SECRET_KEY` | `>= 32` chars, high-entropy CSPRNG secret from secret manager (weak/placeholder strings rejected) |
| `BACKEND_CORS_ORIGINS` | Non-empty HTTPS origin list only (no `*`, no HTTP, no localhost/loopback) |
| `DATABASE_URL` | Managed PostgreSQL 16+ over TLS with dedicated least-privilege role |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | Sized explicitly for worker count × DB max connections |
| `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS` | Explicit positive server-side timeouts |
| `RATE_LIMIT_BACKEND` | `redis` (mandatory when `WEB_CONCURRENCY > 1`) |
| `REDIS_URL` | TLS **`rediss://`** URL (plaintext `redis://` rejected in production) |
| `DOCUMENT_ENCRYPTION_ENABLED` | `true` (cannot be `false` in production) |
| `DOCUMENT_ENCRYPTION_KEY` | 32-byte AES-256-GCM key (hex or URL-safe base64) from secret manager |
| `PARSER_BACKEND` | **`sidecar`** (mandatory; `auto`, `docker_cli`, `subprocess` rejected in production) |
| `PARSER_SIDECAR_URL` | Internal Docker network URL (`http://parser-sandbox:8090`) |
| `PARSER_SIDECAR_TOKEN` | `>= 32` chars high-entropy shared token |
| `APP_ORIGIN` (Frontend) | Exact production HTTPS origin for CSRF `verifySameOriginMutation()` |
| `BACKEND_INTERNAL_API_URL` (Frontend) | Runtime internal FastAPI URL for Next.js BFF server proxy |

## 3. Safe Rollout Sequence

1. Take fresh verified PostgreSQL + ChromaDB + encrypted-storage backup (record SHA-256).
2. Run Alembic migrations (`alembic upgrade head`) against target DB and confirm head revision.
3. Deploy `parser-sandbox` sidecar on internal-only network (`infrastructure/parser-sandbox/docker-compose.parser.yml`).
4. Start Redis (`noeviction` policy, TLS) and ChromaDB (pinned digest).
5. Deploy FastAPI backend (`uvicorn` with matched `WEB_CONCURRENCY`), wait for `GET /api/v1/ready` `200`.
6. Deploy Next.js frontend (`next build` + `next start`, `NODE_ENV=production` so `Secure` cookies activate).
7. Verify smoke checks: `/api/v1/health`, `/api/v1/ready`, auth register/login/logout revocation, `/assistant` IPC abstention, `/sources`, security headers (`HSTS`, `nosniff`, `DENY`, `no-store`).
8. **Rollback:** Revert frontend/backend image tag to previous digest; never run destructive migration downgrades without a verified backup.

## 4. Safety Flags — Keep Locked Until Explicitly Approved

Do **not** enable `PHASE_2B_LIVE_EXECUTION_ENABLED`, `CLI_LIVE_CLIENT_WIRING_ENABLED`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED`, or `NYAYAAI_ENABLE_V2_INDEXING` until the owner explicitly authorizes Gemini billing and human legal evaluation completes.
