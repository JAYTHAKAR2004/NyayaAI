# NyayaAI — M2-16 Test & Verification Report

**Date:** 2027-01-01  
**Branch:** `feature/redis-rate-limiter` · **HEAD:** `69878d8`  
**Zero skipped tests reported as passed. All counts verbatim from tool outputs.**

## 1. Test Execution Matrix

| Suite / Verification | Command | Exact Result | Duration |
| :--- | :--- | :--- | ---: |
| Backend Full Suite (incl. Live Redis!) | `pytest tests -q` (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`) | **`506 passed, 7 skipped, 6 warnings, 0 failed, 0 errors`** (exit **`0`**) | `228.95s` |
| Frontend Unit & Integration Tests (`11` files) | `node --import file:///.../tsx-loader.mjs --test tests/*.test.ts` | **`51 passed, 0 failed, 0 skipped`** (exit **`0`**) | `15.03s` |
| Frontend TypeScript | `npx tsc --noEmit` | **Exit `0` (PASS)** | — |
| Frontend Scoped ESLint | `npx eslint --max-warnings=0` (`6` modified M2-14 files) | **Exit `0` (PASS)** | — |
| Frontend Production Build | `npm run build` (`next build`, Turbopack) | **Exit `0` (PASS) — `20/20` pages** | `~18s` |
| Local PostgreSQL (`127.0.0.1:5432`) | Read-only SQLAlchemy `SELECT version_num FROM alembic_version` | **`PG_5432_OK: alembic_version=a8d3f1c9e4b2`** | — |
| Local Redis (`127.0.0.1:6379`) | Read-only `redis.ping()` + 5 live tests in `test_redis_live_integration.py` | **`REDIS_PING=True`**, **all 5 live Redis tests PASSED** | — |
| Local ChromaDB (`127.0.0.1:18002`) | Read-only `/api/v2/heartbeat` + `list_collections()` | **Healthy** — `nyayaai_bns_2023_v1`: **`50`**, `nyayaai_constitution_v2`: **`50`** | — |
| Live Vercel Frontend | `curl.exe https://nyayaai-zeta-two.vercel.app/` & `/api/v1/health` | **`/` → `HTTP 200`**, **`/api/v1/health` → sanitized `HTTP 503`** | — |

## 2. Warnings & Skipped Tests

- **`7 skipped` (NOT counted as passed):** Infrastructure/opt-in gated tests inside `backend/tests/` (e.g., PostgreSQL-only concurrency / Docker sandbox tests requiring explicit env opt-in or target fixtures).
- **`6 warnings`:**
  - `SAWarning` (`3×`): `Skipped unsupported reflection of expression-based index ix_users_email_lower` on SQLite migration tests.
  - `StarletteDeprecationWarning` (`1×`): `HTTP_413_REQUEST_ENTITY_TOO_LARGE` → `HTTP_413_CONTENT_TOO_LARGE` (`documents.py`).
  - `StarletteDeprecationWarning` (`2×`): `HTTP_422_UNPROCESSABLE_ENTITY` → `HTTP_422_UNPROCESSABLE_CONTENT` (`documents.py`).

## 3. Live Tests NOT Executed in M2-16

- Live local full-stack FastAPI (`:18000`) + Next.js (`:3000`) interactive browser E2E *(not launched without explicit approval; historical M2-10 Chrome CDP E2E passed earlier)*.
- Live Gemini Q&A / embedding calls & full-corpus indexing *(prohibited)*.
- Production Render backend tests *(paused)*.
