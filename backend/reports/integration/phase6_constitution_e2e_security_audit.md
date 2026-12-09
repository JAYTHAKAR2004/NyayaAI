# NyayaAI — Phase 6: Constitution Module E2E Testing & Security Audit

- **Phase:** Phase 6 (Constitution Module End-to-End Testing & Security Audit)
- **Date:** 2026-12-09
- **Branch:** `feature/constitution-audit-v2`
- **Scope:** Indian Constitution AI Tutor (Module B) only — Frontend UI, Next.js `HttpOnly` Cookie BFF Proxy, FastAPI Constitution Router, `ConstitutionTutorWorkflow`, `LegalRAGService`, `ConstitutionV2Retriever`, and `ConversationService`
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))

---

## 1. Executive Summary

An end-to-end functional, RAG-fidelity, and security audit was completed across the **Constitution module** using mocked/offline LLM responses (zero live Gemini API calls and zero ChromaDB mutations).

All offline and live-HTTP integration checks passed (`16/16` frontend mocked service tests, `166/166` backend pytest tests including `25/25` Constitution API & RAG integration tests, `tsc --noEmit`, `eslint`, `next build`, and `12/12` live HTTP E2E checks through Next.js `localhost:3000` -> ephemeral audit FastAPI `127.0.0.1:8000`). Safe frontend CSRF defense-in-depth (`Origin` + `Sec-Fetch-Site` validation), query-length bounds, Pydantic array error parsing, and article label formatting fixes were applied and verified.

Interactive Chrome DevTools browser verification could not execute in this environment because Chrome remote debugging was unavailable (`DevToolsActivePort` missing) and `C:` drive had `0` free bytes; visual DOM/mobile drawer verification in Chrome and live Gemini multilingual (`hi`/`gu`) quality verification remain open prerequisites before production release.

---

## 2. Architecture & Request-Response Flow

### End-to-End Flow
1. **Browser -> Next.js Auth BFF (`/api/auth/login`, `/api/auth/register`, `/api/auth/session`, `/api/auth/logout`):**
   - Browser sends credentials (`POST /api/auth/login` or `/register`) to Next.js.
   - Next.js checks `verifySameOriginMutation(req)` (blocking `Sec-Fetch-Site: cross-site` or mismatched `Origin`), forwards credentials to FastAPI (`/api/v1/auth/login` + `/api/v1/users/me`), and sets cookie `nyayaai_access_token` (`HttpOnly; SameSite=Lax; Path=/; Max-Age=1800`; `Secure` in production).
2. **Protected Route Guard (`AuthContext` / `AuthGuard`):**
   - `AuthProvider` calls `GET /api/auth/session` on mount. Unauthenticated users hitting `/constitution` are redirected by `AuthGuard` to `/login?next=%2Fconstitution`.
   - Any `401` on `/api/v1/[...path]` clears `nyayaai_access_token` server-side and triggers `onUnauthorized` -> `AuthGuard` redirects to `/login?reason=expired&next=...`.
3. **Browser -> Next.js Authenticated API Proxy (`/api/v1/[...path]` -> FastAPI `/api/v1/constitution/*`):**
   - `/constitution/page.tsx` calls `constitutionService` -> `apiClient` (`/api/v1/constitution/*`, `credentials: "include"`).
   - `[...path]/route.ts` enforces `verifySameOriginMutation(req)` on mutating methods, reads `nyayaai_access_token` cookie server-side, attaches `Authorization: Bearer <token>`, forwards to `http://127.0.0.1:8000/api/v1/...`, and strips unrelated headers.
4. **FastAPI Constitution Pipeline:**
   - `app/api/v1/endpoints/constitution.py` enforces JWT auth via `Depends(get_current_user)` (`app/api/deps.py`) and delegates to `ConstitutionTutorWorkflow`.
   - `ConstitutionTutorWorkflow.ask()` creates or loads a user-owned `"constitution"` conversation via `ConversationService`, saves the user turn, calls `LegalRAGService.answer_question()` (`ConstitutionV2Retriever` BM25 across all `801` chunks -> prompt assembly -> `LLMProvider`), persists the assistant message, `MessageCitation` rows, and `LegalAssessmentRecord`, and returns `ConstitutionAskResponse`.

### Frontend TypeScript vs Backend Pydantic Schema Audit
- `ConstitutionAskRequest` (`question` `2..4000`, `conversation_id` `UUID | None`, `language` `"en" | "hi" | "gu"`) matches `constitutionService.askQuestion`.
- `ConstitutionAskResponse` matches `mapConstitutionAskResponse()` cleanly (`snake_case` -> `camelCase`).
- **Schema Gap Noted:** `ConstitutionConversationDetailOut` (`GET /constitution/conversations/{id}`) returns `ConstitutionMessageOut` (`content` + `citations`), whereas `LegalAssessmentRecord.structured_payload` (`verbatim_excerpts`, `limitations`, `source_metadata`) is not included in history replay payloads. Frontend [constitution/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/constitution/page.tsx) handles this gracefully by rendering `CitationCard`s on reloaded turns and full `ConstitutionAnswerCard` on live turns.

---

## 3. Functional Test Results (Constitution Module Only)

| Area | Test Case / Input | Observed Result (Offline / Ephemeral Audit Server) | Verdict |
|---|---|---|---|
| Ask (Art. 14) | `"What is Article 14?"` (`en`) | Hit `const_v2_ee591ae203fe65c46a0119be` (`article_number="14"`, `part_number="III"`, `pdf_start_page=37`, rank 1); verbatim excerpt separate from explanation | **PASS (Mocked LLM)** |
| Ask (Art. 21) | `"Explain Article 21 in simple language."` (`en`/`hi`) | Hit `const_v2_e3062f6f1011bdc6ea1a8db5` (`article_number="21"`, `part_number="III"`, `pdf_start_page=42`, `printed_page_range="11"`, rank 1) | **PASS (Mocked LLM)** |
| Ask (Art. 19) | `"What does Article 19 protect?"` (`gu`) | Returned 3 `Article 19` chunks (`pdf_start_page` 40–42, `printed_page_range` `9-10`, `10`, `11`, ranks 1–3) | **PASS (Mocked LLM)** |
| Ask (FR vs DPSP) | `"Explain the difference between Fundamental Rights and Directive Principles of State Policy."` | Returned `Article 31C` (Part III), `Article 37` (Part IV), `Article 39` (Part IV), `Article 11` (Part II), `Article 243I` | **PASS (Mocked LLM)** |
| Ask (Art. 32) | `"What is Article 32?"` | Hit `const_v2_1e557b80a83555e7b4ab5c96` (`article_number="32"`, `part_number="III"`, `pdf_start_page=50`, `printed_page_range="19"`, rank 1) | **PASS (Mocked LLM)** |
| Ask (Art. 368) | `"Explain Article 368."` | Returned 2 `Article 368` chunks (Part XX, `pdf_start_page=259`, ranks 1–2) | **PASS (Mocked LLM)** |
| Synthetic Record | `"What does Article 238 state?"` | Retrieved `const_v2_a32e6ae2c2fe8aea7d7041cd` (`article_number="238"`, `part_number="VII"`, `is_synthetic=True`, `pdf_start_page=0`) clearly distinguished from source-derived chunks | **PASS (Mocked LLM)** |
| Persistence | Multi-turn continuation + `GET /conversations` + `GET /conversations/{id}` | New conversation created; subsequent turns preserved identical `conversation_id`; `12` persisted messages (`6` user + `6` assistant) reloaded intact | **PASS** |
| Search | `GET /constitution/search?q=Article%2032&limit=5`, `q=""`, `q="   "`, `limit=26`, `len=201` | Valid search returned `article_number="32"`, `source_id`, page metadata; `q=""`, `len=201`, `limit=26` -> `422`; whitespace `"   "` -> `200` with `total_results=0` | **PASS** |
| Empty Retrieval | `"xyznonexistentconstitutionalterm999"` | `has_sufficient_context=False`, `citations=[]`, `relevant_articles=[]`, `0` LLM calls | **PASS** |
| Upstream 503 | Simulated `LLMGenerationError` (`TRIGGER_MOCK_503` with Article 21 hit) | Safe `503` generic message (`"Constitutional answer generation is temporarily unavailable."`), zero secret/trace exposure | **PASS** |

---

## 4. Authentication & Authorization Audit (Step 2)

| Requirement | Verification Result | Evidence |
|---|---|---|
| 1. Unauthenticated requests blocked | **PASS** | `POST /ask`, `GET /search`, `GET /conversations`, `GET /conversations/{id}` all return `401` (tested directly and via `/api/v1/*` proxy) |
| 2. Authenticated Q&A permitted | **PASS** | Verified in `test_constitution_api.py` and live HTTP E2E probe |
| 3. JWT expiration enforced | **PASS** | Expired JWT returns `401 Unauthorized` (`"Invalid or expired token"`) and clears BFF cookie |
| 4. Invalid / tampered tokens rejected | **PASS** | Tested in `test_constitution_api.py` and live HTTP proxy (`tampered.invalid.jwt` -> `401` + `Set-Cookie` empty) |
| 5. Cross-user isolation (`User A` vs `User B`) | **PASS** | `User B` sees `[]` on `/conversations` and receives `403 Forbidden` on `GET /conversations/{alice_id}` and `POST /ask` with `alice_id` |
| 6. Ownership enforced on all endpoints + module isolation | **PASS** | `ConversationService.get_user_conversation` checks `user_id`; cross-module complaint ID returns `400` |
| 7. Logout clears `HttpOnly` cookie | **PASS** | Verified `POST /api/auth/logout` returns `Set-Cookie: nyayaai_access_token=; Max-Age=0` |
| 8. Zero `localStorage` / `sessionStorage` JWT exposure | **PASS** | Recursive source scan of `frontend/src/` confirmed zero `localStorage`/`sessionStorage` API usage; unit test verified proxy cookie pattern |
| 9. Cookie attributes (`HttpOnly`, `SameSite`, `Secure`) | **PASS (with note)** | `httpOnly: true`, `sameSite: "lax"`, `path: "/"`, `maxAge: 1800`, `secure: process.env.NODE_ENV === "production"` (see Section 10 note on HTTP `next start`) |
| 10. Proxy secret / token isolation | **PASS** | Only `content-type` and server-read `Authorization: Bearer` forwarded; backend internal error details never leak secret env vars |

### CSRF Assessment & Mitigation Applied
- **Risk Found:** Prior to Phase 6, cookie-backed Next.js mutating handlers (`/api/auth/login`, `/api/auth/register`, `/api/auth/logout`, `/api/v1/[...path]`) relied solely on `SameSite=Lax` without validating request `Origin` / `Sec-Fetch-Site`.
- **Safe Frontend Fix Applied:** Added `verifySameOriginMutation(req)` in [serverBackend.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/lib/serverBackend.ts) and enforced it on all `POST`, `PUT`, `PATCH`, `DELETE` requests across auth and v1 proxy routes. Verified live on `http://localhost:3000`: cross-origin `Origin: https://evil-attacker.example` and `Sec-Fetch-Site: cross-site` both returned `403 Forbidden`.

---

## 5. RAG Retrieval & Citation Audit (Step 4)

| Invariant | Status | Evidence |
|---|---|---|
| 1. Full 801-chunk deterministic JSONL BM25 retrieval | **PASS** | `ConstitutionV2Retriever` loads all `801` records from `backend/reports/constitution_chunks_v2/chunks.jsonl` |
| 2. `800` source-derived vs `1` synthetic Article 238 record distinguished | **PASS** | Verified via Art. 238 query (`is_synthetic=True`, `pdf_start_page=0`) vs source chunks (`is_synthetic=False`, `pdf_start_page > 0`) |
| 3. Article & PDF/printed page metadata alignment | **PASS** | Verified across Articles `14`, `19`, `21`, `32`, `368` |
| 4. Deterministic RRF fusion | **PASS** | `fuse_rrf()` uses deterministic tie-breaking `(-rrf_score, best_rank, id)` verified in `test_rag_integration.py` |
| 5. Empty retrieval skips LLM | **PASS** | `rag_service.py:326` returns `has_sufficient_context=False` immediately with `0` LLM calls |
| 6. Citations strictly derived from retrieved chunks | **PASS** | `build_structured_citation` maps direct chunk `id` (`const_v2_*`) and chunk metadata only |
| 7. Unsupported questions do not fabricate provisions | **PASS** | Confirmed on `"xyznonexistentconstitutionalterm999"` and insufficient-context prompts |
| 8. Transparent partial vector coverage (`50/801`) | **PASS** | With `RAG_ENABLE_V2_VECTOR_RETRIEVAL=False`, response metadata discloses `bm25_only` over `801` chunks and zero live Gemini embedding calls; `ChromaV2VectorRetrieverAdapter.build_coverage_info(50)` reports partial `50/801` coverage |

---

## 6. Browser & Live HTTP Verification Results (Step 7)

### Chrome Browser Automation Status: **BLOCKED (Environment)**
- Invoked the `browser` subagent against running servers (`127.0.0.1:8000` ephemeral audit backend + `http://localhost:3000` Next.js dev).
- Chrome DevTools MCP failed to attach: `Could not find DevToolsActivePort for chrome at C:\Users\Jay\AppData\Local\Google\Chrome\User Data\DevToolsActivePort (ENOENT)`.
- Host `C:` drive also reported `0` free bytes during sandbox/temp operations (`D:` has ~143 GB free), preventing sandboxed runs or browser profile initialization on `C:`.

### Live HTTP E2E Proxy Verification Status: **12/12 PASS**
Executed against the live running Next.js `:3000` + ephemeral SQLite/mocked-LLM FastAPI `:8000` processes before terminating them cleanly:
- `unauthenticated_session_401=PASS`
- `unauthenticated_constitution_proxy_401=PASS`
- `register_httponly_samesite_cookie=PASS`
- `csrf_cross_origin_and_sec_fetch_site_blocked_403=PASS`
- `representative_6_questions_and_multiturn_persistence=PASS`
- `search_endpoint_valid_and_422_empty=PASS`
- `empty_retrieval_insufficient_context=PASS`
- `mock_503_safe_error=PASS`
- `cross_user_isolation_403=PASS`
- `persisted_history_reload_count_12=PASS`
- `tampered_cookie_401_and_cleared=PASS`
- `logout_clears_cookie=PASS`

*(What remains unverified live in Chrome: visual DOM inspection, `window.localStorage` runtime verification inside Chrome DevTools, clicking UI mobile drawer at `390px`, and live Gemini Hindi/Gujarati generation output.)*

---

## 7. Automated Test Results

| Suite | Command | Outcome | Notes |
|---|---|---|---|
| Frontend TypeScript | `.\node_modules\.bin\tsc.cmd --noEmit` | **PASS (exit 0)** | Zero errors across `src/` + `tests/` |
| Frontend ESLint | `npm run lint` | **PASS (exit 0)** | 0 errors, 0 warnings |
| Frontend Production Build | `npm run build` | **PASS (exit 0)** | Next.js 16.4.6 (`Cache Components enabled`), `17/17` routes built |
| Frontend Mocked Unit Tests | `node --experimental-strip-types --import ./tests/register-alias.mjs --test tests/*.test.ts` | **16/16 PASS** | Added client query-bounds + `503` tests in `constitution-service.test.ts` |
| Backend Constitution + RAG Subset | `.\.venv\Scripts\pytest.exe tests/test_constitution_api.py tests/test_rag_integration.py -q` | **25/25 PASS (`27.60s`)** | Mocked LLM + isolated SQLite DB |
| Backend Full Suite | `.\.venv\Scripts\pytest.exe tests -q` | **166/166 PASS (`36.87s`)** | Added 4 security/representative/synthetic API tests in `test_constitution_api.py` |
| Protected Diff & Whitespace | `git diff --exit-code ...` & `git diff --check` | **PASS (exit 0)** | Zero protected modifications |

---

## 8. Bugs Found & Safe Fixes Applied

1. **CSRF Defense Gap on Cookie Proxy ([serverBackend.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/lib/serverBackend.ts), `/api/auth/*`, `/api/v1/[...path]/route.ts`):** Added `verifySameOriginMutation(req)` enforcing `Origin` + `Sec-Fetch-Site` validation on state-changing requests (`403` on cross-site/origin mismatch).
2. **Proxy Validation Error Formatting ([serverBackend.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/lib/serverBackend.ts)):** Updated `parseErrorDetail()` to extract `.msg` strings cleanly from Pydantic validation error arrays instead of stringifying raw JSON.
3. **Article Search Prompt Label Duplication ([constitution/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/constitution/page.tsx)):** Added `formatArticleRef()` so backend `"21"` displays and asks as `"Article 21"` rather than `"21"` or `"Article Article 21"`.
4. **Client Query Bounds Validation ([constitutionService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/constitutionService.ts), [constitution/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/constitution/page.tsx)):** Enforced `2..4000` chars on `askQuestion` and `1..200` chars (`limit` clamped `1..25`) on `searchArticles`, displaying clean inline validation messages before issuing network calls.
5. **Audit Test Hardening ([test_constitution_api.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_constitution_api.py), [constitution-service.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/constitution-service.test.ts)):** Added tests covering all 6 representative questions, synthetic Article 238 flagging, JWT expiry/tampering, cross-module isolation, SQLi-payload safety, length bounds, and secret redaction.

---

## 9. Known Limitations

1. **Chrome Browser DOM Verification Incomplete:** Chrome DevTools `DevToolsActivePort` could not connect (environment issue + `C:` drive at `0` bytes free); DOM interactions & responsive drawer CSS were verified by code inspection, build compilation, and HTTP E2E proxy tests rather than live Chrome screenshots.
2. **Mocked LLM Only (No Live Gemini Test Executed):** Hindi (`hi`) and Gujarati (`gu`) prompts are passed cleanly to `LLMProvider` (`RESPONSE LANGUAGE: Hindi (hi)` / `Gujarati (gu)`), but actual Gemini translation quality was NOT tested live.
3. **Conversation History Reload Omits `LegalAssessmentRecord` Payload:** `GET /constitution/conversations/{id}` returns persisted `MessageCitation` lists and text only; verbatim-excerpt cards only appear on newly answered turns until backend schema hydration is approved.
4. **Dense Retrieval Remains Canary-Only (`50/801`):** Offline BM25 (`801/801`) handles all Constitution searches; `751` vectors remain intentionally unindexed.

---

## 10. Findings Requiring Separate Approval Before Backend/Architecture Changes

1. **Orphaned User Turn on `503 RAGServiceError` (`tutor_workflow.py` + `conversation_service.py`):**
   - `ConversationService.create_conversation` and `add_user_message` both commit to PostgreSQL *before* `rag_service.answer_question()` executes. If Gemini fails (`503`), the user's message persists without an assistant turn and the `503` response omits `conversation_id`, so clicking `"Retry Last Question"` either opens a duplicate conversation or duplicates the user prompt.
   - *Recommendation:* Keep conversation + user + assistant turns in one DB transaction after RAG completes (or persist inside a failure-recovery block cleanly returning `conversation_id`).
2. **`search_articles` Numeric Regex Too Broad (`constitution_v2_retriever.py:30`):**
   - `_ARTICLE_QUERY_RE = re.compile(r"\b(?:art(?:icle)?\.?\s*)?(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)` makes `"Article"` optional, so queries like `"42nd amendment"` or `"page 50"` match Article `42` or `50` as `exact_article` #1. `_EXPLICIT_ARTICLE_REF_RE` (which requires `art`/`article`) avoids false matches unless purely numeric (`"21"` / `"21A"`).
3. **Whitespace Search Handling (`constitution.py:104`):**
   - `q: str = Query(..., min_length=1, max_length=200)` accepts `"   "` and returns `200 OK` with `0` results rather than `422` (`StringConstraints(strip_whitespace=True, min_length=1)` would reject blank queries uniformly).
4. **Defense-in-Depth CSRF Tokens & Native Backend Cookie Support:**
   - Currently Next.js enforces `SameSite=Lax` + `Origin`/`Sec-Fetch-Site` validation. If Next.js and FastAPI are ever split across domains or native cookie auth is moved into FastAPI, implement signed double-submit CSRF tokens (`X-CSRF-Token`) alongside FastAPI cookie endpoints.
5. **Cookie `Secure` Flag Under Local `next start` (`serverBackend.ts`):**
   - `secure: process.env.NODE_ENV === "production"` enforces `Secure` even if someone runs `npm run start` over plain `http://127.0.0.1:3000`. Checking HTTPS protocol/proxy headers or enforcing TLS reverse proxy in production prevents broken HTTP local `next start` logins.

---

## 11. Protected-State & Safety Verification

- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`) — untouched.
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`) — untouched.
- `NYAYAAI_ENABLE_V2_INDEXING` — not set.
- `git diff --exit-code backend/app/rag/indexing backend/app/rag/chunking/v2 backend/backups` — **exit 0** (untouched).
- Zero Gemini embedding/generation API calls made; zero ChromaDB collections created, modified, or deleted; zero existing DB records modified or deleted (live HTTP E2E probe ran against a deleted ephemeral scratch SQLite DB); zero `.env` / `.env.local` modifications; zero Git commits/pushes performed.

---

## 12. Final Readiness Assessment

- **Technical Code & HTTP E2E Audit Verdict:** **PASS (Conditional)** — All backend Constitution APIs, BM25 RAG retrieval over all `801` chunks, citation grounding, ownership isolation, `HttpOnly` proxy auth, and CSRF same-origin enforcement passed verification with mocked LLM responses.
- **Prerequisites Before Production Sign-Off:**
  1. Free disk space on `C:` drive and enable Chrome remote debugging (`chrome://inspect/#remote-debugging`) to complete live visual Chrome DevTools checks (mobile drawer, visual card rendering, web storage inspection).
  2. Perform an authorized manual QA check against running local PostgreSQL + live Gemini API key covering English, Hindi, and Gujarati generation quality.
  3. Review and approve any backend remediation items in Section 10 (`tutor_workflow.py` atomicity, `search_articles` regex, whitespace `422`) before implementing backend changes.
