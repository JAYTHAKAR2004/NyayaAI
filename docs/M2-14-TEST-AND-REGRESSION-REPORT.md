# NyayaAI — M2-14 Test & Regression Report

**Date:** 2027-01-01  
**Zero tests fabricated. All counts captured verbatim from command outputs.**

## 1. Summary Matrix

| Suite / Gate | Command | Result | Duration |
| :--- | :--- | :--- | ---: |
| Backend Syntax Check | `python -m py_compile app/main.py tests/test_m214_security_hardening.py` | **Exit `0` (PASS)** | `<1s` |
| Backend Full Suite (`tests/`) | `pytest tests -q` (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`) | **`501 passed, 5 failed, 7 skipped, 6 warnings, 5 errors`** | `261.31s` |
| Backend Root Collection Note | `pytest -q` | **Error collecting `backend/test_chroma_connection.py`** (`WinError 10061` — root script connects to Chroma at import time) | `31.73s` |
| Frontend Unit & Integration Tests | `node --import file:///.../tsx-loader.mjs --test tests/*.test.ts` (`11` files) | **`51 passed, 0 failed, 0 skipped`** | `13.74s` |
| Frontend TypeScript | `npx tsc --noEmit` | **Exit `0` (PASS)** | — |
| Frontend Scoped ESLint | `npx eslint --max-warnings=0` on all `6` touched frontend files | **Exit `0` (PASS)** | — |
| Frontend Production Build | `npm run build` (Next.js `16.4.6` Turbopack) | **Exit `0` (PASS) — `20/20` pages generated** | `~25s` |
| Git Diff Hygiene | `git diff --check` | **Exit `0` (LF/CRLF warnings only)** | `<1s` |

## 2. Classification of Backend Failures & Errors (`pytest tests -q`)

All **`5` failures** and **`5` teardown errors** came exclusively from **`tests/test_redis_live_integration.py`**, which requires a live Redis server on `127.0.0.1:6379` (Docker Desktop is stopped on `2027-01-01`):

1. `test_live_redis_client_lifecycle_evalsha_noscript_and_cleanup` — `ConnectionRefusedError [WinError 10061]`
2. `test_live_redis_dotenv_and_app_lifespan_readiness_liveness` — live Redis unreachable
3. `test_live_redis_atomic_sliding_window_concurrency_ttl_and_capacity` — live Redis unreachable
4. `test_live_redis_fastapi_login_user_buckets_and_post_auth_limits` — live Redis unreachable
5. `test_live_redis_outage_fail_closed_recovery_and_secret_redaction` — `503` (fail-closed) instead of `200` because Redis proxy target is offline

**Classification:** **Environment / Infrastructure (`NOT_RUN` due to Docker Desktop stopped)** — **NOT** application regressions. Every offline backend test (`501/501`, including `test_m214_security_hardening.py`) passed.

*(Note: `test_redis_live_integration.py` passed previously during M2-10 when Docker Desktop was running.)*

## 3. Compiler & Framework Warnings Recorded (`6` total)

1. `SAWarning` (`3×`): `Skipped unsupported reflection of expression-based index ix_users_email_lower` on SQLite migration tests (pre-existing SQLite reflection limitation).
2. `StarletteDeprecationWarning` (`1×`): `HTTP_413_REQUEST_ENTITY_TOO_LARGE` deprecated in favor of `HTTP_413_CONTENT_TOO_LARGE` (`documents.py`).
3. `StarletteDeprecationWarning` (`2×`): `HTTP_422_UNPROCESSABLE_ENTITY` deprecated in favor of `HTTP_422_UNPROCESSABLE_CONTENT` (`documents.py`).

## 4. Historical Live Browser Verification Reference (M2-10, `2027-01-01`)

- Isolated headless Chrome `159.0.8154.113` CDP E2E passed earlier in this session (`console_errors: 0`, `page_exceptions: 0`, mobile `375×812` `overflow: False`, temp profile cleaned up).
- Not re-run against Docker/Redis stack in M2-14 because Docker Desktop is stopped.
