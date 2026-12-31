# NyayaAI — M2-09 Next.js Legal Assistant Integration Report

**Milestone:** M2-09 — Next.js Legal Assistant Integration  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**HEAD:** `905d3110b1072c40fcc9f32e8d285447fc1a72c6` (uncommitted working tree atop M2-06.1 through M2-08 changes)  
**Status:** **COMPLETE (Offline / Build / SSR Verification Passed)** — Live browser E2E against a running backend + Gemini API was **not** executed per milestone constraints.

---

## 1. Objective & Scope

Integrate the existing M2-08 unified grounded legal-answering backend endpoint (`POST /api/v1/retrieval/answer`) and health endpoint (`GET /api/v1/retrieval/health`) into the Next.js 16 frontend without rebuilding existing authentication, BFF proxy, layout, or UI primitives, and without inventing unbacked backend APIs.

---

## 2. Files Created & Modified

### Modified Existing Files (4 files, +22 lines)
| File | Change |
| :--- | :--- |
| `frontend/src/types/index.ts` | Added optional `retryAfter?: string` and `correlationId?: string` fields to `ApiErrorResponse`. |
| `frontend/src/services/api.ts` | Populates `retryAfter` (`Retry-After`) and `correlationId` (`X-Correlation-ID`) from error responses. |
| `frontend/src/app/api/v1/[...path]/route.ts` | Forwards `retry-after` and `x-correlation-id` headers from FastAPI through the BFF proxy. |
| `frontend/src/components/navigation/Sidebar.tsx` | Added navigation item `{ href: "/assistant", label: "Legal Assistant", icon: Sparkles, badge: "Unified" }`. |

### Created Files (9 files)
| File | Purpose |
| :--- | :--- |
| `frontend/src/types/legalAnswer.ts` | Exact TypeScript mirror of M2-08 Pydantic DTOs (`LegalAnswerRequestDto`, `GroundedAnswerResponseDto`, `VerifiedSourceBlockDto`, `GroundedClaimDto`, `CitationValidationResultDto`, `RetrievalHealthResponseDto`) plus camelCase UI types. |
| `frontend/src/services/legalAnswerService.ts` | `askQuestion()` (`POST /retrieval/answer` via `apiClient`), `getHealth()` (`GET /retrieval/health` with `timeoutMs: 5000, skipUnauthorizedEvent: true`), `buildLegalAnswerRequest()`, `mapGroundedAnswerResponse()`, `mapRetrievalHealthResponse()`, `isAnswerLegallyVerified()`, and `formatLegalAnswerError()`. |
| `frontend/src/components/legal-assistant/CitationCard.tsx` | Renders corpus badge (`Constitution of India` / `BNS 2023`), `[NOT IN FORCE]`, `Source Verified`, `Untrusted Text Flagged`, provision/part/chapter/effective-from/status/source-reference/chunk ID/truncated SHA-256/authority metadata, and collapsible `<pre>` verbatim statutory text. |
| `frontend/src/components/legal-assistant/LegalWarning.tsx` | Renders `legalStatusWarnings` (`role="alert"`), `missingSourceWarnings` (`role="alert"`), `temporalWarnings` (`role="note"`), and `promptInjectionWarnings` (`role="note"`). |
| `frontend/src/components/legal-assistant/AbstentionMessage.tsx` | Accessible (`role="status"`) amber abstention panel mapping `abstentionReason` (`ipc_source_unavailable`, `no_relevant_evidence`, `unverified_sources_only`, `insufficient_evidence`, `corpus_unavailable`, `retrieval_error`), warnings, disclaimer, `queryId`, and `retrievalMode`. |
| `frontend/src/components/legal-assistant/ChatLoading.tsx` | Accessible (`role="status"`, `aria-live="polite"`) loading indicator. |
| `frontend/src/components/legal-assistant/AssistantAnswerMessage.tsx` | Routes abstentions to `AbstentionMessage`; displays `Citations Verified` badge **only** when `isAnswerLegallyVerified(result)` is true; separates plain-language explanation and structured claims (`[NOT IN FORCE]` badge) from verified verbatim citations; displays rejected-citation alert, disclaimer, and `queryId`. |
| `frontend/src/app/assistant/page.tsx` | Protected `/assistant` page inside `AppShell`, live corpus pill from `GET /retrieval/health` (`Corpus status unavailable` if unreachable), corpus & language selectors, 4 suggested questions (Art 21, BNS 103, BNS 106(2), IPC 302), honest session-only memory notice, `inFlightRef` duplicate-submission guard, `ChatInput` with `N / 1000` counter, and accessible retry banner. |
| `frontend/tests/legal-assistant.test.ts` | Unit + SSR test suite covering M2-08 request contract, `credentials: "include"`, local validation, `400/401/403/404/422/429(Retry-After)/500/503` safe formatting, `isAnswerLegallyVerified()`, `getHealth()`, and `renderToStaticMarkup` checks for all 5 new components. |

Zero backend files, database schemas, Alembic migrations, Docker resources, or safety flags were modified in M2-09.

---

## 3. Architecture & Contract Alignment

- **Authentication & BFF:** Reuses the existing httpOnly cookie BFF proxy (`/api/v1/[...path]`) and `apiClient` (`credentials: "include"`). No access tokens are stored in `localStorage`.
- **Exact Request Schema:** `buildLegalAnswerRequest()` sends `{ question, language, top_k, filters?, include_related_frameworks, conversation_id? }` matching M2-08 `LegalAnswerRequest` (`extra="forbid"`).
- **Local Pre-flight Validation:** Rejects blank questions, questions > 1,000 chars, non-integer or out-of-range `top_k` (outside `1–25`), and non-UUID `conversation_id` values with status `422` locally.
- **No Unbacked Endpoints Invented:** No unified `/api/v1/retrieval/conversations` backend route exists (only module-specific `/constitution/conversations`). Accordingly, `/assistant` holds threads strictly in React session memory, clears them on `New conversation`, and states this explicitly in the UI without using `localStorage`.
- **Error Sanitization & Rate Limit UX:** `formatLegalAnswerError()` maps `401`, `403`, `404`, `422`, `429` (including numeric `Retry-After` seconds when forwarded), `500`, `503`, and `0` (network failure) to safe messages without leaking provider internals or stack traces.
- **Legal Grounding Safeguards:**
  - `isAnswerLegallyVerified()` returns `true` **only** when `status === "grounded" && !abstained && citationValidation.isValid && verifiedCitations.length > 0`.
  - `[NOT IN FORCE]` metadata badges propagate to both `CitationCard` and `AssistantAnswerMessage` claims.
  - Verbatim statutory text is rendered inside a separate collapsible `<pre>` block labeled as statutory text, distinct from the AI-generated `Plain-Language Explanation`.
  - Rejected citations trigger a `role="alert"` audit banner.

---

## 4. Verification Results

### 4.1 Frontend Unit & SSR Tests (Node.js v22.17.0)
Executed **without** installing new dependencies, using a scratch ESM TypeScript/TSX loader (`tsx-loader.mjs` backed by the repo's installed `typescript` package) that also resolves bare `next/*` subpaths (`.js`) for `proxy-security.test.ts`:

| Test File | Result |
| :--- | :--- |
| `tests/api-client.test.ts` | **5/5 PASS** |
| `tests/auth-and-mappers.test.ts` | **6/6 PASS** |
| `tests/bns-markdown.test.ts` | **4/4 PASS** |
| `tests/bns-service.test.ts` | **5/5 PASS** |
| `tests/complaint-and-cases.test.ts` | **3/3 PASS** |
| `tests/constitution-service.test.ts` | **6/6 PASS** |
| `tests/legal-assistant.test.ts` | **6/6 PASS** |
| `tests/proxy-security.test.ts` | **6/6 PASS** |
| **Total** | **41/41 PASS, 0 FAIL, 0 SKIPPED** |

**Note on Node v22.17.0 runner behavior:** Running `node --experimental-strip-types --import ./tests/register-alias.mjs --test` directly passes the 6 pure `.ts` service suites (`29/29`), but fails on `tests/proxy-security.test.ts` (bare `next/server` / `next/headers` imports require `.js`) and `tests/legal-assistant.test.ts` (imports `.tsx` components directly for SSR checks). Both files pass cleanly with the scratch loader using installed `typescript`.

### 4.2 ESLint (Scoped to M2-09 Files)
Command run in `frontend/`:
```text
npx eslint --max-warnings=0 src/types/index.ts src/types/legalAnswer.ts src/services/api.ts src/services/legalAnswerService.ts "src/app/api/v1/[...path]/route.ts" src/components/navigation/Sidebar.tsx src/components/legal-assistant/CitationCard.tsx src/components/legal-assistant/LegalWarning.tsx src/components/legal-assistant/AbstentionMessage.tsx src/components/legal-assistant/ChatLoading.tsx src/components/legal-assistant/AssistantAnswerMessage.tsx src/app/assistant/page.tsx tests/legal-assistant.test.ts
```
- **Result:** **PASS** (`ESLINT_EXIT=0`, 31 s, 0 errors, 0 warnings).
- **Note on unscoped `npm run lint`:** An earlier full-directory `npm run lint` run hung >21 minutes in this environment and was cancelled; it was not re-run. Only the 13 M2-09 files above were lint-verified.

### 4.3 TypeScript & Next.js Production Build
- `npx tsc --noEmit` (prior run on identical TS/TSX files): **PASS** (`TSC_EXIT=0`).
- `npm run build` (`next build`, Next.js `16.4.6`, Turbopack, Cache Components & Partial Prefetching enabled): **PASS** (`BUILD_EXIT=0`, 51 s):
  - Compiled successfully in `13.7s`
  - TypeScript check finished in `11.3s`
  - Generated static pages `19/19` in `1650ms`
  - `/assistant` emitted cleanly as `○ (Static)` (no `cacheComponents` violations; `new Date()` is invoked only inside client event handlers).

### 4.4 Safety Flags & Git Hygiene
- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`) — **unchanged**.
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`) — **unchanged**.
- `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_bns_v2.py:65`) — **unchanged**.
- `NYAYAAI_ENABLE_V2_INDEXING` — **unset**.
- `git diff --check` — **exit 0** (LF→CRLF warnings only on prior backend/doc files).
- **Zero Git commits or pushes performed.**

---

## 5. Known Limitations & Out-of-Scope Items

1. **No Live Browser / Gemini E2E Run:** `/assistant` was verified via TypeScript, ESLint, `next build`, and `renderToStaticMarkup` SSR tests—no live FastAPI + ChromaDB + Gemini API call or visual browser screenshot was executed.
2. **Session-Only Conversation Memory:** Because no unified retrieval conversation CRUD API exists on the backend, `/assistant` stores messages in memory for the current session only.
3. **Unscoped `npm run lint`:** Timed out previously (>21 min) and was replaced by scoped `npx eslint --max-warnings=0` over all 13 M2-09 files.
4. **Full Corpus Indexing & Production BNS Vector Routing:** Remain locked/deferred behind owner authorization flags.
5. **Pre-existing Test Loader Quirk:** `frontend/tests/register-alias.mjs` does not resolve bare `next/*` subpaths or transpile `.tsx`; updating it was kept out of scope for M2-09.
6. **Backend Regression Suite:** Not re-run in this turn because zero backend files were modified in M2-09 (last verified in M2-08: `test_m205_hybrid_rag.py` → `test_m208_legal_answer_api.py` `12/12` passed).

---

## 6. Next Recommended Steps

1. Run an authenticated manual smoke test of `/assistant` against a local FastAPI backend (`GET /api/v1/retrieval/health` and `POST /api/v1/retrieval/answer` covering Art 21, BNS 103, BNS 106(2) `[NOT IN FORCE]`, and IPC 302 abstention).
2. Decide whether to add a backend unified conversation persistence API (if cross-session history is desired for `/assistant`).
3. Investigate why unscoped `npm run lint` hung in `frontend/` and consider adding `.tsx` / `next/*` support to `frontend/tests/register-alias.mjs` so `npm`-level test invocation runs all 8 files directly.
