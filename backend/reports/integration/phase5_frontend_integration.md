# NyayaAI — Phase 5: Frontend Integration Report

- **Phase:** Phase 5 (Next.js Frontend Integration)
- **Date:** 2026-12-09
- **Branch:** `feature/constitution-audit-v2`
- **Backend Baseline:** Phase 2 RAG Integration, PostgreSQL Persistence (`a7f3c91e4b20`), Phase 3 Constitution API, Phase 4 Complaint AI API (`162/162` pytest tests passing)
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`)
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`)

---

## 1. Files Created and Modified

### Created
- [frontend/src/lib/serverBackend.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/lib/serverBackend.ts) — Server-side BFF helpers for `HttpOnly` cookie attributes (`nyayaai_access_token`, `SameSite=Lax`, `Path=/`, `Max-Age=1800`), backend API base resolution, and JSON error extraction.
- [frontend/src/app/api/auth/login/route.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/api/auth/login/route.ts) — `POST /api/auth/login` authenticating against FastAPI `POST /auth/login` + `GET /users/me` and storing the JWT inside an `HttpOnly` cookie.
- [frontend/src/app/api/auth/register/route.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/api/auth/register/route.ts) — `POST /api/auth/register` calling FastAPI `POST /auth/register` + `POST /auth/login` and issuing the `HttpOnly` session cookie.
- [frontend/src/app/api/auth/logout/route.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/api/auth/logout/route.ts) — `POST /api/auth/logout` clearing the `HttpOnly` cookie.
- [frontend/src/app/api/auth/session/route.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/api/auth/session/route.ts) — `GET /api/auth/session` validating the cookie JWT against FastAPI `GET /users/me` and clearing invalid/expired cookies on `401`/`403`.
- [frontend/src/app/api/v1/[...path]/route.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/api/v1/%5B...path%5D/route.ts) — Authenticated proxy (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) reading the `HttpOnly` cookie server-side, attaching `Authorization: Bearer <token>`, normalizing collection trailing slashes (`complaints/`, `legal-provisions/`), and returning clean JSON error payloads.
- [frontend/src/context/AuthContext.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/context/AuthContext.tsx) — `AuthProvider`, `useAuth`, `AuthGuard` route protection, and `getUserInitials()` with `401` expiration listeners redirecting to `/login?reason=expired`.
- [frontend/src/services/authService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/authService.ts) — Frontend authentication service calling `/api/auth/*`.
- [frontend/src/services/userService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/userService.ts) — Authenticated profile (`GET/PUT /users/me`) and password update (`PUT /users/me/change-password`) service.
- [frontend/src/services/mappers.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/mappers.ts) — Strict `snake_case` <-> `camelCase` DTO mappers (`mapAuthUser`, `mapCitation`, `citationToSourceReference`, `mapConstitutionAskResponse`, `mapConstitutionSearchResponse`, `mapCaseInformation`, `mapLegalAssessment`, `mapComplaintChatResponse`, `mapConversationMessage`, `mapConversationSummary`, `mapComplaintCrudToLegalCase`) without `any`.
- [frontend/tests/register-alias.mjs](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/register-alias.mjs), [frontend/tests/api-client.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/api-client.test.ts), [frontend/tests/auth-and-mappers.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/auth-and-mappers.test.ts), [frontend/tests/constitution-service.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/constitution-service.test.ts), [frontend/tests/complaint-and-cases.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/complaint-and-cases.test.ts) — Offline Node mocked-`fetch` test suite.

### Modified
- [frontend/src/types/index.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/types/index.ts) — Added `AuthUser`, `CitationDto`, `StructuredCitation`, `VerbatimExcerpt`, `ConstitutionSearchHit`, `BackendCaseStatus` (`draft | submitted | under_review | resolved`), `"Emergency Flagged"` status, `temporalStatuteGuidance`, `ipcBnsTemporalNote`, and `limitations`.
- [frontend/src/services/api.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/api.ts) — Proxy routing (`/api/v1/*` with `credentials: "include"` in browser), `45s` request timeout (`4s` for health check), Pydantic `detail` array formatting, `onUnauthorized` hook, zero `localStorage`.
- [frontend/src/services/constitutionService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/constitutionService.ts), [frontend/src/services/complaintService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/complaintService.ts), [frontend/src/services/caseService.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/services/caseService.ts) — Wired to real backend endpoints and strict mappers; removed unimplemented `generateDraft`.
- [frontend/src/components/layout/AppShell.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/layout/AppShell.tsx) — Protected routes with `AuthGuard`, dynamic authenticated user initials/name, and Sign Out button.
- [frontend/src/components/common/StatusBadge.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/common/StatusBadge.tsx), [frontend/src/components/common/BackendStatusBanner.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/common/BackendStatusBanner.tsx), [frontend/src/components/complaint/CitationCard.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/complaint/CitationCard.tsx), [frontend/src/components/constitution/ConstitutionAnswerCard.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/constitution/ConstitutionAnswerCard.tsx), [frontend/src/components/complaint/CaseInformationPanel.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/complaint/CaseInformationPanel.tsx), [frontend/src/components/complaint/LegalAssessmentView.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/components/complaint/LegalAssessmentView.tsx).
- [frontend/src/app/layout.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/layout.tsx), [frontend/src/app/login/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/login/page.tsx), [frontend/src/app/constitution/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/constitution/page.tsx), [frontend/src/app/complaint/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/complaint/page.tsx), [frontend/src/app/dashboard/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/dashboard/page.tsx), [frontend/src/app/history/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/history/page.tsx), [frontend/src/app/cases/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/cases/page.tsx), [frontend/src/app/cases/[id]/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/cases/%5Bid%5D/page.tsx), [frontend/src/app/documents/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/documents/page.tsx), [frontend/src/app/settings/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/settings/page.tsx).

---

## 2. Frontend-to-Backend API Mappings

| Frontend Service / Route | Next.js Proxy Target | FastAPI Endpoint | Purpose |
|---|---|---|---|
| `authService.login` | `/api/auth/login` | `POST /api/v1/auth/login` + `GET /users/me` | Issue `HttpOnly` JWT cookie + profile |
| `authService.register` | `/api/auth/register` | `POST /api/v1/auth/register` + `POST /auth/login` | Register user & issue session cookie |
| `authService.getSession` | `/api/auth/session` | `GET /api/v1/users/me` | Restore/verify active session |
| `authService.logout` | `/api/auth/logout` | — (cookie cleared) | End browser session |
| `userService.getProfile` / `updateProfile` | `/api/v1/users/me` | `GET` / `PUT /api/v1/users/me` | Profile sync |
| `userService.changePassword` | `/api/v1/users/me/change-password` | `PUT /api/v1/users/me/change-password` | Password change |
| `constitutionService.askQuestion` | `/api/v1/constitution/ask` | `POST /api/v1/constitution/ask` | Grounded Q&A (`en`/`hi`/`gu`) |
| `constitutionService.searchArticles` | `/api/v1/constitution/search` | `GET /api/v1/constitution/search` | Search 801-chunk Constitution corpus |
| `constitutionService.listConversations` / `getConversation` | `/api/v1/constitution/conversations*` | `GET /api/v1/constitution/conversations*` | Study thread history & details |
| `complaintService.sendMessage` | `/api/v1/complaints/chat` | `POST /api/v1/complaints/chat` | Intake chat, facts, `112` triage, RAG |
| `complaintService.listConversations` / `getConversation` | `/api/v1/complaints/conversations*` | `GET /api/v1/complaints/conversations*` | Complaint thread history & details |
| `caseService.listCases` / `createCase` / `getCaseById` / `updateCaseStatus` / `deleteCase` | `/api/v1/complaints*` | `/api/v1/complaints/*` | Formal complaint CRUD & statuses |
| `apiClient.healthCheck` | `/api/v1/health` | `GET /api/v1/health` | Backend connectivity check |

---

## 3. Authentication Architecture (`HttpOnly` Cookie Strategy)

- FastAPI (`backend/app/api/v1/endpoints/auth.py` and `backend/app/api/deps.py`) currently accepts `OAuth2PasswordBearer` / `Authorization: Bearer <token>` and does **not** set `HttpOnly` cookies directly.
- Because modifying FastAPI authentication endpoints was unnecessary and out of Phase 5 scope, the Next.js App Router acts as a Backend-for-Frontend (BFF):
  - `/api/auth/login` and `/api/auth/register` obtain the JWT server-side and set an `HttpOnly; SameSite=Lax; Path=/` cookie (`nyayaai_access_token`).
  - `/api/v1/[...path]` reads that cookie server-side and forwards `Authorization: Bearer <token>` to `http://localhost:8000/api/v1/...`.
  - No JWT token is ever written to `localStorage` or `sessionStorage`.
  - On `401`, `/api/v1/[...path]` clears the stale cookie and `AuthGuard` redirects to `/login?reason=expired&next=...`.

---

## 4. Demo Data Disposition

- `frontend/src/data/demoData.ts` is **retained as a static reference/fixture file only** and is **no longer imported or rendered** by any application page (`/dashboard`, `/complaint`, `/constitution`, `/cases`, `/cases/[id]`, `/history`, `/documents`, `/settings`, `/login`).
- `DEMO_CASE_INFORMATION`, `DEMO_CONVERSATIONS`, `DEMO_CASES`, `DEMO_DOCUMENTS`, and `DEMO_ASSESSMENT` were completely removed from live workflows.

---

## 5. Verification Results (Observed Offline Checks)

| Check | Command | Outcome | Notes |
|---|---|---|---|
| TypeScript | `.\node_modules\.bin\tsc.cmd --noEmit` | **PASS (exit 0)** | Strict mode (`strict: true`), zero `any` |
| ESLint | `npm run lint` | **PASS (exit 0)** | 0 errors, 0 warnings across `src/` and `tests/` |
| Production Build | `npm run build` | **PASS (exit 0)** | Next.js 16.4.6 (`Cache Components enabled`), 17/17 routes built |
| Frontend Unit Tests | `node --experimental-strip-types --import ./tests/register-alias.mjs --test tests/*.test.ts` | **15/15 PASS** | Mocked `globalThis.fetch`, zero live Gemini calls |
| Backend Regression | `.\.venv\Scripts\pytest.exe tests -q` | **162/162 PASS** | Run in `backend/` (`50.15s`) |
| Protected Paths | `git diff --exit-code backend/app/rag/indexing backend/app/rag/chunking/v2 backend/backups` | **PASS (exit 0)** | Zero changes to v2 indexing, chunker v2, or backups |

*(Note: During an earlier parallel execution of `npm run build` + `pytest` simultaneously inside the sandbox, 4 Python subprocess tests in `test_v2_vector_indexer.py` hit transient Windows OpenBLAS memory-allocation limits; running `pytest tests -q` standalone immediately after passed `162/162` in `50.15s`.)*

---

## 6. Known Limitations & Unimplemented Backend Features

1. **Document Upload & OCR (`/documents`):** Backend `/api/v1/documents` and OCR extraction endpoints are not yet implemented; `/documents` displays this status transparently rather than fabricating upload failures or demo documents. File attachments selected in `/complaint` remain local notes only.
2. **Formal Complaint Draft Generation:** `POST /api/v1/complaints/cases/{case_id}/draft` remains deferred (statutory BNS/BNSS/BSA/IPC/CrPC texts are not indexed yet).
3. **Conversation Deletion:** `DELETE /constitution/conversations/{id}` and `DELETE /complaints/conversations/{id}` HTTP routes are not yet exposed on FastAPI; `/history` discloses this instead of performing fake client-side deletion.
4. **User Preferences & Erasure:** Server-persisted city/state, default language, PII-masking flags, bulk case erasure, and account deletion endpoints are not yet exposed under `/api/v1/users`.
5. **History Replay Detail:** `GET /constitution/conversations/{id}` and `GET /complaints/conversations/{id}` return persisted message text and `MessageCitation[]` (not full `LegalAssessmentRecord.structured_payload` verbatim-excerpt arrays); reloaded messages render citations via `CitationCard` cleanly while live turns render full `ConstitutionAnswerCard` / `LegalAssessmentView`.
6. **Live Full-Stack Browser Verification:** Automated frontend tests verified service contracts, `snake_case`/`camelCase` mapping, error handling, and `401` hooks using mocked `fetch`. Interactive end-to-end verification in a live browser against running FastAPI + PostgreSQL + Gemini API requires manual execution (Section 7).

---

## 7. Manual End-to-End Verification Steps

1. Start PostgreSQL (`docker compose up -d postgres` in `infrastructure/` or local PostgreSQL) and ensure `backend/.env` has valid database + Gemini API settings.
2. Run database migrations in `backend/`: `alembic upgrade head`.
3. Start FastAPI on port `8000`: `uvicorn app.main:app --host 0.0.0.0 --port 8000` inside `backend/`.
4. Start Next.js in `frontend/`: `npm run dev` (opens `http://localhost:3000`).
5. Visit `http://localhost:3000/login` -> Create an account or Sign In -> Confirm redirect to `/dashboard` and green `FastAPI Backend Connected` banner.
6. Visit `/constitution`: switch language (`en` / `hi` / `gu`), test Article search (`Article 21`), ask a question, verify verbatim excerpts stay separate from AI explanation, refresh `/constitution`, and reload from Study History.
7. Visit `/complaint`: submit an emergency keyword test (`someone is attacking me`) to verify `112` banner, start a new thread with a post-July 2024 dispute to verify IPC/BNS temporal note + honest statutory/OCR limitations, and inspect saved records in `/cases`, `/history`, and `/settings`.
