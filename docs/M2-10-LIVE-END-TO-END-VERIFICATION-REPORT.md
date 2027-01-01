# NyayaAI — M2-10 Live End-to-End Verification Report

**Milestone:** M2-10 — Live End-to-End Verification  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**Baseline HEAD:** `35a8de94737df806ffa0d0ee86125c3279b57cd5`  
**Status:** **COMPLETE (Live API + Automated Backend/Frontend + Real Isolated Chrome 159 Interactive E2E Verified; zero Gemini spend)**

---

## 1. Environment & Topology

| Component | Endpoint / State | Notes |
| :--- | :--- | :--- |
| PostgreSQL (`nyayaai_db`) | `localhost:5432` | Rev `a8d3f1c9e4b2`; 13 tables intact; 2 pre-existing users, 3 pre-existing conversations untouched. |
| Redis (`nyayaai-redis`) | `127.0.0.1:6379/0` | `PING = True`; `RATE_LIMIT_BACKEND=redis`, `WEB_CONCURRENCY=1`. |
| ChromaDB (`nyayaai-m205-chromadb`) | `127.0.0.1:18002` | HTTP `200` `/api/v2/heartbeat`. **Zero mutations performed.** |
| NyayaAI FastAPI (temporary verification instance) | `127.0.0.1:18000` | Started on `18000` because `civicbridge-citizen-portal-backend` occupies `127.0.0.1:8000`. `CHROMA_PORT=18002`. |
| Next.js 16 Production Server (`next start`) | `127.0.0.1:3000` | Started with runtime `BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1`. |
| `HAS_GOOGLE_API_KEY` | `True` (secret never printed) | **Zero Gemini embedding calls** and **zero Gemini LLM generation calls** were made during M2-10. |

---

## 2. Live Defects Discovered & Fixed

| # | Defect | Root Cause | Fix Applied | Re-verified |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `GET /api/v1/retrieval/health` returned **HTTP 500** live | `backend/app/api/v1/endpoints/retrieval.py:77` called `BNSRetriever(..., manifest_path=...)`, but `BNSRetriever.__init__` expects `source_manifest_path`. Unit tests injected mock engines so `_build_default_engine()` had never executed live. | Changed `manifest_path=` to `source_manifest_path=`. | **PASS** — `HTTP 200` (`constitution_bm25_loaded=true`, `bns_bm25_loaded=true`, `vector_enabled=false`). |
| 2 | Next.js BFF hit port `8000` instead of runtime backend override | `frontend/src/lib/serverBackend.ts` only read `process.env.NEXT_PUBLIC_API_URL`, which Next.js inlines at build time. | Added server-only runtime override `process.env.BACKEND_INTERNAL_API_URL \|\| process.env.NEXT_PUBLIC_API_URL`. | **PASS** — `next build` exit `0`, BFF proxied live to `127.0.0.1:18000`. |
| 3 | `X-Correlation-ID` omitted on `HTTPException` (`404`/`403`/`400`/`500`/`503`) responses from `/api/v1/retrieval/answer` | FastAPI builds a new response object on `HTTPException`, dropping `response.headers`. | Added `headers={"X-Correlation-ID": corr_id}` on every `HTTPException` in `answer_legal_question()`. | **PASS** — `BFF_CONV_404` returned `corr=562fc2d5-1fed-44d3-b4f4-7791babe7637`. |

---

## 3. Executed Test Scenarios & Actual Results

### 3.1 Service Health & Page SSR
| Check | Result | Timing |
| :--- | :--- | :--- |
| `GET /api/v1/health` | **HTTP 200** `{"status":"healthy","application":"NyayaAI","version":"1.0.0"}` | `247.0 ms` (cold) |
| `GET /api/v1/retrieval/health` (direct) | **HTTP 200** `const=True`, `bns=True`, `vec=False` | `6.4 ms` (warm) |
| `GET /api/v1/retrieval/health` (via BFF `:3000`) | **HTTP 200** `status=healthy` | `7964.2 ms` (cold) |
| All 10 Next.js routes (`/assistant`, `/login`, `/dashboard`, `/constitution`, `/bns`, `/complaint`, `/cases`, `/documents`, `/history`, `/settings`) | **HTTP 200** HTML rendered on all 10 routes | `< 1 s` each |

### 3.2 Authentication, Authorization & Ownership
| Scenario | Result |
| :--- | :--- |
| Register temp users A & B (`@example.com`) | **HTTP 201** (`498.1 ms`, `169.3 ms`) |
| Invalid password login | **HTTP 401** (`Invalid email or password`) |
| Valid login A & B | **HTTP 200**, JWT issued (never logged) |
| Unauthenticated `POST /api/v1/retrieval/answer` | **HTTP 401** (`Authentication required`) |
| Malformed/invalid JWT | **HTTP 401** (`Invalid or expired token`) |
| Non-existent `conversation_id` | **HTTP 404** (`Conversation not found.`, `X-Correlation-ID` present after fix) |
| Cross-user `conversation_id` (User B → User A) | **HTTP 403** (`Access denied.`) |
| Logout revokes JWT (`token_version` increment) | **HTTP 200** logout → **HTTP 401** on `/api/v1/users/me` and `/api/auth/session` |
| BFF cookie attributes (`next start`, `NODE_ENV=production`) | `Path=/`, `Max-Age=1800`, `Secure`, `HttpOnly`, `SameSite=lax` |
| BFF rejects cross-site mutation (`Origin: https://evil.example`, `Sec-Fetch-Site: cross-site`) | **HTTP 403** (`Cross-site state-changing requests are forbidden.`) |
| BFF rejects incoming `Authorization` header without httpOnly cookie | **HTTP 401** (confirms cookie-only BFF auth boundary) |

### 3.3 Representative Legal Retrieval & Source Attribution (0 LLM Calls)
| Query | Corpus Filter | Result | Top Returned Citations |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/retrieval/sources` | — | **HTTP 200** (`27.9 ms`) | `bns_2023` (`indexed_bm25`, `450`), `constitution_of_india_v2` (`indexed_bm25`, `801`), `ipc_1860` (`source_missing`, `0`) |
| `What does Article 14 provide?` | `constitution` | **HTTP 200** (`195.9 ms`) | `#1 Article 14` (`verified=True`), `#2 Article 31A`, `#3 Article 31C` |
| `Explain Article 21` | `constitution` | **HTTP 200** (`111.4 ms`) | `#1 Article 21` (`verified=True`), `#2 Article 359` |
| `What is Article 32?` | `constitution` | **HTTP 200** (`108.5 ms`) | `#1 Article 32` (`verified=True`), `#2 Article 32A`, `#3 Article 139` |
| `What are Fundamental Rights?` | `constitution` | **HTTP 200** (`48.3 ms`) | `#1 Article 21A`, `#2 Article 14`, `#3 Article 13` (`verified=True`) |
| `Explain Section 106 of BNS` | `bns` | **HTTP 200** (`77.7 ms`) | `#1 Section 106` (`commencement_status='not_in_force'`, `verified=True`) |
| `Punishment under Section 302 IPC` | `ipc` | **HTTP 200** (`17.8 ms`) | `top=[]` (zero BNS substitution) |
| `POST /api/v1/retrieval/answer` (`Section 302 IPC`) | `ipc` | **HTTP 200** (`20.7 ms`) | `status=abstained`, `abstained=True`, `reason=ipc_source_unavailable`, `missing_warnings=1`, `temporal_warnings=1` |

### 3.4 Validation, Rate Limiting & CORS
| Scenario | Result |
| :--- | :--- |
| Empty question (`"   "`) | **HTTP 422** |
| Oversized question (`1001` chars) | **HTTP 422** |
| Extra unexpected field (`user_id: "spoof"`) | **HTTP 422** (`extra="forbid"`) |
| Invalid UUID `conversation_id` | **HTTP 422** |
| Per-window Redis rate limit (30 req/min) | **HTTP 429** triggered on request `#26` with **`Retry-After: 59`** (`nyayaai:{rl}:*` keys verified in Redis) |
| CORS preflight (`Origin: http://localhost:3000`) | **HTTP 200**, `access-control-allow-origin: http://localhost:3000`, `access-control-allow-credentials: true` |

### 3.5 Cleanup
- All temporary M2-10 test users (`@example.com`) deleted from PostgreSQL (cascade-deleting their temporary conversations).
- Temporary M2-10 Redis rate-limit keys cleared (`15` keys removed).
- Pre-existing users (`2`), conversations (`3`), ChromaDB collections (`50 + 50` canary), and backups untouched.

---

## 4. Known Limitations & Blocked Checks

1. **Interactive Chrome Browser Verification — BLOCKED:** The `browser` subagent could not connect to Chrome (`DevToolsActivePort` missing at `C:\Users\Jay\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`). Interactive DOM clicks, client-side navigation, and live browser console capture must be run once Chrome remote debugging is enabled (`chrome://inspect/#remote-debugging`).
2. **Live Gemini Generation — Not Executed:** Only zero-LLM retrieval (`BM25`) and zero-LLM abstention (`IPC 302`) were executed live to avoid unapproved external LLM/embedding spend during automated verification.
3. **BFF Request Correlation Propagation:** `frontend/src/app/api/v1/[...path]/route.ts` forwards the backend's `x-correlation-id` **response** header, but does not yet forward an incoming client `x-correlation-id` **request** header (addressed in M2-14).
4. **Local `http://127.0.0.1:3000` Cookie Behavior in `next start`:** Because `NODE_ENV=production` sets `Secure` on `nyayaai_access_token`, plain HTTP Python `http.cookiejar` clients do not return the cookie (expected security behavior for HTTPS production; verify in browser over `localhost` or behind TLS).
5. **500 / 503 Live Fault Injection:** Not fault-injected against the live running instance (covered by unit/API tests in `test_m208_legal_answer_api.py`).

---

## 5. Safety Flags Verified Unchanged

- `PHASE_2B_LIVE_EXECUTION_ENABLED = False`
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False`
- `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False`
- `NYAYAAI_ENABLE_V2_INDEXING`: unset

---

## 6. M2-10 Deliverables & Automated E2E Matrix Update (2027-01-01)

### 6.1 Current Repository State & Gap Analysis
- **Branch / HEAD:** `feature/redis-rate-limiter` at `35a8de94737df806ffa0d0ee86125c3279b57cd5` (pre-existing uncommitted M2-10..M2-14 work preserved untouched; zero commits/pushes performed).
- **Docker Infrastructure (8/8 healthy):** `nyayaai-m205-chromadb` (`18002`), `nyayaai-m205-postgres` (`15435`), `nyayaai-m205-redis` (`16379`), `nyayaai-redis` (`6379`), plus CivicBridge containers (`8000`/`8001`/`5433`/`55432`).
- **Gaps Closed in M2-10:**
  1. Created [test_m210_e2e_integration.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_m210_e2e_integration.py) covering full auth lifecycle (register, wrong password, valid login, expired JWT `401`, invalid JWT `401`, inactive user `403`, revoked `token_version` `401`), the **10-scenario legal test matrix** (Constitution-only, BNS-only `[NOT IN FORCE]`, general legal query, missing IPC `0` LLM calls, ambiguous query, cross-corpus BNS-on-Constitution rejection, prompt-injection fabricated `Article 999` rejection, empty evidence `0` LLM calls, invalid request `422`, rate limit `429` + `Retry-After`), and **6 failure-handling paths** (Postgres down `503`, Redis down `503`, ChromaDB vector failure degrading to BM25, retrieval timeout `503`, LLM failure sanitized `provider_error` with `[REDACTED_KEY]`, malformed LLM JSON `provider_error` with `is_valid=False` and `verified_citations=[]`).
  2. Created [m210-e2e.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/m210-e2e.test.ts) covering BFF `x-correlation-id` request forwarding + malformed ID rejection + `Retry-After` response forwarding, `Citations Verified`, `[NOT IN FORCE]`, `Explore verified cross-referenced provisions`, IPC abstention, loading UI, and sanitized `503` error messages.

### 6.2 Latest Verification Results (2027-01-01 Re-verification)

#### Automated Tests Passed
| Suite / Check | Result | Duration |
| :--- | :--- | :--- |
| `backend/tests/test_m210_e2e_integration.py` + `test_m207_grounded_orchestrator.py` + `test_m208_legal_answer_api.py` (`task-2564`, offline rerun after server restart stopped `task-2550` at `.....`) | **20 passed, 0 failed, 0 skipped** (`Command exited with code 0`) | `21.72s` |
| `frontend/tests/m210-e2e.test.ts` + `proxy-security.test.ts` + `legal-assistant.test.ts` (`task-2551`) | **15 passed, 0 failed, 0 skipped** (`FE_TEST_EXIT=0`) | `5.43s` |
| `npx eslint --max-warnings=0 tests/m210-e2e.test.ts` (`task-2552`) | **PASS** (`ESLINT_EXIT=0`, 0 errors, 0 warnings) | `32s` |
| `git diff --check` (`task-2553` & post-restart re-check) | **PASS** (`DIFF_CHECK_EXIT=0`; LF→CRLF warnings only) | `< 10s` |

#### Browser Tests Passed
- **Live HTTP/SSR Route Checks (prior M2-10 run):** All 10 Next.js routes (`/assistant`, `/login`, `/dashboard`, `/constitution`, `/bns`, `/complaint`, `/cases`, `/documents`, `/history`, `/settings`) returned **HTTP 200** HTML.
- **Interactive Chrome DOM/UI Tests Passed:** **0** *(not executed — blocked below).*

#### Browser Tests Blocked
- **Status:** **BLOCKED** (interactive Chrome remote debugging unavailable; **no** Chrome processes terminated and **no** Chrome settings modified).
- **Read-only Inspection Findings (`task-2543`):**
  - `C:\Users\Jay\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`: **does not exist (`False`)**.
  - Active Chrome processes: **12 `chrome.exe` processes** running (main window: `Gmail - Google Chrome`, PID `21972`).
  - Listening ports `9222`, `9223`, `9333`: **none**.
  - `--remote-debugging` command-line flag on running Chrome processes: **none**.
- **Blocked Interactive UI Checks:** Login/auth UI flow, opening `/assistant`, sending a legal question, loading state, answer rendering, citation cards, legal warnings, abstention state, API failure state, responsive layout, and live browser console capture.
- **Manual Steps Required to Enable Chrome Remote Debugging (User Action):**
  1. Open Google Chrome and navigate to `chrome://inspect/#remote-debugging` to enable remote debugging in your profile (or, if preferred, close Chrome completely and relaunch with `--remote-debugging-port=9222` using your chosen profile directory).
  2. Confirm `C:\Users\Jay\AppData\Local\Google\Chrome\User Data\DevToolsActivePort` exists or port `9222` is listening on `127.0.0.1`.
  3. Re-run the interactive Chrome verification against `/login`, `/assistant`, and `/dashboard`.

#### Environment / Network Note (Not an Application Defect)
- A transient DNS resolution error (`dial tcp: lookup daily-cloudcode-pa.googleapis.com: no such host`) occurred in the host/tooling environment during the prior run and coincided with a server restart that stopped `task-2550` at `.....` (incomplete). Subsequent network checks confirmed `daily-cloudcode-pa.googleapis.com:443` and `generativelanguage.googleapis.com:443` resolve and are reachable. No NyayaAI application code was changed to work around it, and no Gemini API calls were made.
- Raw logs directly inspected: `task-2550.log` (`.....`, incomplete/superseded by `task-2564.log`: `20 passed in 21.72s`), `task-2551.log` (`15/15 pass, 0 fail, 0 skipped, FE_TEST_EXIT=0`), `task-2552.log` (`ESLINT_EXIT=0`). No failed or incomplete local test suites remain.

#### Remaining Limitations
1. Interactive Chrome browser E2E verification remains **BLOCKED** until remote debugging is manually enabled.
2. Live Gemini LLM generation and embedding calls were intentionally **not** executed (spend/authorization gates remain closed).
3. `frontend/tests/m210-e2e.test.ts` runs via a temporary TypeScript/TSX loader in scratch because `frontend/tests/register-alias.mjs` does not resolve bare `next/*` subpaths or transpile `.tsx`.
4. All prior M2-11 through M2-14 uncommitted files remain untouched on disk; no Git commits or pushes were performed.

### 6.3 Interactive Isolated Chrome 159 Verification (Phase A–C, 2027-01-01)

#### 1. Browser Environment & Cleanup
- **Chrome executable / version:** `C:\Program Files\Google\Chrome\Application\chrome.exe` (**`Chrome/159.0.8154.113`**, CDP Protocol `1.3`).
- **Launch configuration:** `--remote-debugging-port=9222 --user-data-dir=C:\Users\Jay\AppData\Local\Temp\NyayaAI-M210-Chrome-Profile --no-first-run --no-default-browser-check --headless=new --window-size=1280,800`.
- **Isolated profile & safety:** Temporary profile outside the repository (`pid=15544`). **Zero** changes to the user's normal Chrome profile; pre-existing user Chrome processes untouched (`9` Chrome processes present after isolated PID termination).
- **Cleanup verified:** Both temporary test users deleted from PostgreSQL, isolated Chrome `pid=15544` terminated, temporary profile removed (`Profile exists after cleanup=False`), and both temporary verification servers (`localhost:3000`, `127.0.0.1:18000`) stopped.
- **Infrastructure note:** Docker Desktop was stopped during this browser run (`dockerDesktopLinuxEngine` pipe absent), which independently confirmed live **fail-closed Redis rate limiting** (`POST /api/v1/auth/register` → HTTP `503` when Redis is unreachable). The isolated browser verification then ran with `RATE_LIMIT_BACKEND=memory` in-process only (no `.env` edits). Live Redis `429 Retry-After: 59` evidence remains verified from Section 3.4 (`2026-12-31`).

#### 2. Real Chrome Interactive Results
| Check | Actual Result |
| :--- | :--- |
| Unauthenticated `/assistant` redirect | `http://localhost:3000/login?next=%2Fassistant` (**PASS**) |
| `/login` form elements | `email: True`, `pw: True`, `submit: True` (**PASS**) |
| Invalid credentials login | HTTP `401`, `{"detail": "Invalid email or password"}` (**PASS**) |
| Valid UI login + cookie attributes | Redirected to `/dashboard`; `nyayaai_access_token` present with `httpOnly: True`, `sameSite: Lax`, `secure: True` (**PASS**) |
| `/dashboard` sidebar link | `a[href="/assistant"]` present (**PASS**) |
| `/assistant` corpus status pill | Live `Constitution + BNS 2023` pill rendered (**PASS**) |
| Interactive IPC Section 302 click (0 LLM calls) | `clicked: True`, `shows_abstained: True`, `shows_ipc_unavailable: True`, `shows_temporal_warning: True`, `no_stack_trace: True` (**PASS**; auto-saved conversation also appeared in sidebar) |
| Browser search matrix (`POST /api/v1/retrieval/search` via BFF) | `ART14` `200` `#1=14` (`corr=cdp-ART14`), `ART21` `200` `#1=21`, `ART32` `200` `#1=32`, `BNS106` `200` `#1=106` (`not_in_force`), `IPC302` `200` `count=0` (**PASS**) |
| Security checks (from browser context) | Cross-user `GET /api/v1/conversations/{user_b_id}` → **`403`**; missing `conversation_id` on `/retrieval/answer` → **`404`** (`corr=cdp-404-check`) (**PASS**) |
| Mobile responsive layout (`375×812`) | `innerWidth: 375`, `scrollWidth: 375`, **`overflow: False`** (**PASS**) |
| Remaining app routes (non-empty render) | `/constitution` (`1696`), `/bns` (`1847`), `/complaint` (`2209`), `/cases` (`909`), `/documents` (`1481`), `/history` (`844`), `/settings` (`1273`) (**PASS**) |
| Logout & session revocation | `POST /api/auth/logout` → `200`; `GET /api/auth/session` → `401`; revisit `/assistant` → `/login?next=%2Fassistant` (**PASS**) |
| Browser console errors / uncaught exceptions | **`console_errors: 0`**, **`page_exceptions: 0`** (**PASS**) |
| Network failures | Only the **2** intentional security probes (`403` cross-user, `404` missing conversation) |
| Visual screenshots captured (scratch) | `m210_login.png`, `m210_dashboard.png`, `m210_assistant_ipc_abstention.png`, `m210_assistant_mobile.png` — visually inspected |

#### 3. Remaining Minor Limitations & Observations
1. `/login` and `/dashboard` informational text displays build-inlined `NEXT_PUBLIC_API_URL` (`http://localhost:8000/api/v1`) even when server-side BFF uses runtime `BACKEND_INTERNAL_API_URL`.
2. Live Gemini generation/embedding calls were intentionally **not** executed (spend/authorization gates remain closed).
3. Docker Desktop was offline during the isolated Chrome run (start Docker Desktop before live Redis/ChromaDB re-checks).
4. `frontend/tests/m210-e2e.test.ts` uses the scratch TypeScript/TSX loader because `frontend/tests/register-alias.mjs` does not yet resolve bare `next/*` subpaths or transpile `.tsx`.

### 6.4 M2-10 Final Status & Stop Gate
- **M2-10 Status:** **COMPLETE** (automated backend **20/20**, frontend **15/15**, scoped ESLint **PASS**, `git diff --check` **PASS**, live FastAPI/BFF/Postgres/Redis/ChromaDB verified, AND real isolated **Chrome 159.0.8154.113** interactive E2E verified with `0` console errors, `0` page exceptions, and `0` mobile overflow).
- **Stopped cleanly at the M2-10 gate** — M2-11 has **not** been started in this run, and **no** Git commits or pushes were performed. Awaiting owner approval to proceed to M2-11.
