# NyayaAI — Phase 9.6: BNS Frontend Integration Report

| Field | Value |
|---|---|
| **Generated At (UTC)** | `2026-12-11T19:18:30Z` |
| **Git Branch** | `feature/bns-corpus-v1` (uncommitted working changes per instruction) |
| **Frontend Route** | `/bns` (`frontend/src/app/bns/page.tsx`) |
| **Backend Endpoints** | `POST /api/v1/bns/ask`, `GET /api/v1/bns/search`, `GET /api/v1/bns/sections/{section_number}` |
| **Auth / Proxy Pattern** | Existing Next.js HttpOnly cookie proxy (`/api/v1/[...path]`) + `AuthGuard` + `useAuth` (zero localStorage/sessionStorage JWTs) |
| **Verification Mode** | TypeScript, ESLint, Next.js production build, mocked Node fetch unit tests (`26/26`), offline backend `TestClient` (`54/54`) — **no live Gemini API or live browser server checks run** |

---

## 1. Files Created and Modified

### Created
1. `frontend/src/services/bnsService.ts` — Dedicated BNS frontend API service integrating:
   - `askQuestion({ question, topK, language })` → `POST /bns/ask` (client validation: `2..4000` non-whitespace chars, `top_k` integer `1..20`)
   - `searchProvisions(query, limit)` → `GET /bns/search?q=...&limit=...` (client validation: `1..300` non-whitespace chars, `limit` `1..25`)
   - `getSectionDetail(sectionNumber)` → `GET /bns/sections/{section_number}` (client validation: numeric `1..358` check before network call)
2. `frontend/src/components/bns/BNSStatusBadge.tsx` — Status indicator component for backend-verified commencement states (`in_force`, `not_in_force`, `status_unverified`).
3. `frontend/src/components/bns/BNSAnswerView.tsx` — Grounded Q&A answer view displaying:
   - Primary & related section navigation buttons
   - Explicit Section `106(2)` **NOT IN FORCE** warning banner (`S.O. 850(E)`, 23 February 2024)
   - Honest Corpus Abstention panel when `hasSufficientContext === false` (zero fabricated sections or answers)
   - Structured breakdown (`retrieved statutory basis` separated from `plain-language explanation`) or clean prose fallback
   - Full source citations (`Act name & number`, `Chapter`, `Section/Subsection/Clause`, `Section title`, `PDF page(s)`, `Chunk ID`, `Source SHA-256`, `commencement_status`, `excerpt`)
   - Expandable retrieval telemetry (`retrievalMethod`, `corpusChunkCount`, `returnedChunkCount`, `relevanceScore`, `llmProvider`/`llmModel`) & `legalDisclaimer`
4. `frontend/src/components/bns/BNSSectionDetailCard.tsx` — Exact section viewer displaying official Gazette Act/Chapter/Section header, enacted Gazette text, subsection-level commencement breakdown (`106(1)`=`in_force` vs `106(2)`=`not_in_force`), warnings, Gazette ID, PDF pages, and SHA-256 provenance.
5. `frontend/src/app/bns/page.tsx` — Dedicated BNS legal research page wrapped in `<Suspense>` (`cacheComponents: true` compatible) + `AppShell` (`AuthGuard`), combining Q&A composer (`en`/`hi`/`gu` + source count), BM25 search rail, exact section lookup, quick BNS links, sample starter queries, loading states, empty states, validation alerts, and retry actions.
6. `frontend/tests/bns-service.test.ts` — Unit tests covering `bnsService` & mappers (`5` test blocks covering all `7` prompt testing requirements).
7. `backend/reports/integration/phase9_6_bns_frontend_integration.md` — This report.

### Modified
1. `frontend/src/types/index.ts` — Added `BNSCommencementStatus`, `BNSCitation`, `BNSRetrievalMetadata`, `BNSStructuredExplanation`, `BNSAnswerResult`, `BNSSearchResult`, `BNSSubsectionCommencementInfo`, and `BNSSectionDetail`.
2. `frontend/src/services/mappers.ts` — Added DTO interfaces matching `backend/app/schemas/bns.py` plus pure mappers (`mapBNSCitation`, `mapBNSAskResponse`, `mapBNSSearchResponse`, `mapBNSSectionDetailResponse`) and UI formatting helpers (`formatBNSPageRange`, `getBNSCommencementLabel`, `formatBNSCitationHeading`).
3. `frontend/src/components/navigation/Sidebar.tsx` — Added navigation link `{ href: "/bns", label: "BNS 2023 Assistant", badge: "BNS" }` without altering Constitution or Complaint navigation or pages.

---

## 2. API & Auth Integration Details

- **Endpoint Alignment (`backend/app/schemas/bns.py`):** All request payloads (`question`, `top_k`, `language`) and snake_case response DTOs (`has_sufficient_context`, `primary_section`, `related_sections`, `commencement_status`, `legal_disclaimer`, `retrieval_metadata`, `structured_explanation`, `subsection_commencement`, `citations`) map 1:1 from backend Pydantic v2 schemas without invented fields.
- **Security & Auth Preservation:** All calls route via `apiClient` (`/api/v1/bns/...` via `frontend/src/app/api/v1/[...path]/route.ts`), attaching HttpOnly session JWTs server-side, enforcing `verifySameOriginMutation` CSRF protection on `POST /bns/ask`, firing `onUnauthorized` on HTTP `401` (`AuthGuard` redirect to `/login`), and storing zero tokens in `localStorage` or `sessionStorage`.

---

## 3. UI Functionality & Safeguards

- **Three Research Modes on `/bns`:** Natural-language BNS question asking (`POST /bns/ask`), BM25 corpus search (`GET /bns/search`), and exact statutory section reading (`GET /bns/sections/{section_number}`).
- **Section 106(2) Visibility:** Section `106(2)` never renders as operative law. Both Q&A (`BNSAnswerView`) and exact section view (`BNSSectionDetailCard`) surface explicit red warning badges (`NOT IN FORCE (S.O. 850(E) Excluded)`) and `106(1)` vs `106(2)` subsection distinction tables directly from backend metadata.
- **UI States:** Dedicated `LoadingIndicator` spinners, `EmptyState` guidance prior to first action, client & backend validation error alerts (`422`), explicit **Retry** buttons for failed questions/searches/section lookups (`503`/`404`/network errors), and compact `DisclaimerBanner` reminders.

---

## 4. Verification Results

Executed after all Phase 9.6 edits:

1. **TypeScript Check (`npx tsc --noEmit` in `frontend/`):** **PASS** (exit code `0`).
2. **ESLint (`npm run lint` in `frontend/`):** **PASS** (exit code `0`, 0 errors).
3. **Frontend Unit Tests (`node --experimental-strip-types --import ./tests/register-alias.mjs --test tests/*.test.ts`):** **26 / 26 PASSED** (`5/5` tests in `tests/bns-service.test.ts` using mocked `globalThis.fetch`, plus `21/21` existing tests in `api-client.test.ts`, `auth-and-mappers.test.ts`, `complaint-and-cases.test.ts`, and `constitution-service.test.ts`).
4. **Next.js Production Build (`npm run build` in `frontend/`):** **PASS** (`✓ Compiled successfully in 4.6s`, `18/18` static/partial pages including `├ ○ /bns`).
5. **Backend BNS & API Tests (`OPENBLAS_NUM_THREADS=1 pytest tests/test_bns_api.py tests/test_bns_rag_service.py tests/test_bns_retriever.py tests/test_constitution_api.py tests/test_complaint_api.py -v`):** **54 / 54 PASSED** in `11.32s` (`MockLLM` / offline `TestClient`).

---

## 5. Known Limitations & Protected Assets Confirmation

1. **Mocked Unit & API Tests vs. End-to-End Browser Verification:** All frontend unit tests mocked `fetch`, and backend API tests used `MockLLM`. Live browser interaction against a running Next.js + FastAPI + PostgreSQL + Gemini `gemini-3.8-flash` stack has not yet been executed in this phase.
2. **No BNS Conversation Persistence:** Matches Phase 9.5 stateless BNS API design (questions live in client session state until a future persistence phase is authorized).
3. **Untouched Protected Modules & Files:** Constitution UI (`frontend/src/app/constitution/`), Complaint UI (`frontend/src/app/complaint/`), Constitution 801-chunk corpus, ChromaDB collections, BNSS PDF, PostgreSQL schema/migrations, `.env`, `.env.local`, and both live execution locks (`PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`) remain completely untouched. No Git commits or pushes were executed.
