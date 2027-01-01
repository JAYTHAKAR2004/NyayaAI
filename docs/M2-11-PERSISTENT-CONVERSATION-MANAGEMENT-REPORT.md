# NyayaAI — M2-11 Persistent Conversation Management Report

**Milestone:** M2-11 — Persistent Conversation Management  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**Status:** **COMPLETE (Schema Reused, Backend + Frontend + Concurrency + Rollback + Responsive Mobile Drawer Verified)**

---

## 1. Reuse of Existing Database Schema

Zero duplicate tables and zero Alembic migrations were required. M2-11 reuses the existing PostgreSQL schema created in migration `a7f3c91e4b20`:
- `conversations` (`id` UUID PK, `user_id` FK→`users.id` CASCADE, `module` String(30), `title` String(255), `language` String(10), `linked_complaint_id` FK→`complaints.id` SET NULL, `case_information` JSON, `created_at`, `updated_at`) — no CHECK constraint on `module`, so `"assistant"` is supported natively.
- `messages` (`id` UUID PK, `conversation_id` FK CASCADE, `user_id` FK CASCADE, `role`, `content`, `stage`, `is_emergency`, `metadata_json`, `created_at`).
- `message_citations` (`id` UUID PK, `message_id` FK CASCADE, `user_id` FK CASCADE, `source_id`, `source`, `unit_type`, `article_number`, `article_title`, `part_number`, `provision_status`, `excerpt`, `citation_metadata`, `rank`, etc.).
- `legal_assessments` (unchanged, cascade-deleted with conversation).

---

## 2. Backend Implementation

### Modified Files
- `backend/app/services/conversation_service.py`:
  - Extended `VALID_CONVERSATION_MODULES` to `{"complaint", "constitution", "assistant"}`.
  - Added `list_user_conversations_with_counts()` using a single aggregate `LEFT OUTER JOIN` + `GROUP BY` subquery (**zero N+1 queries**).
  - Added `rename_user_conversation()` with ownership verification and whitespace trimming.
  - Added `has_assistant_turn_for_client_message_id()` for retry idempotency.
- `backend/app/api/v1/router.py`: Registered `/api/v1/conversations` router.
- `backend/app/schemas/retrieval.py`: Added optional `create_conversation: bool = False` and `client_message_id: str | None` to `LegalAnswerRequest`.
- `backend/app/rag/generation/grounded_orchestrator.py`: Added optional `conversation_id` field to `GroundedAnswerResponse`, plus optional `conversation_context` (framed strictly as `<conversation_history trust="untrusted_context">`) and language instruction hints (`en` / `hi` / `gu`) preserving exact citation IDs and Article/Section numbers.
- `backend/app/api/v1/endpoints/retrieval.py`:
  - Loads up to 6 prior turns strictly from the authenticated user's own `conversation_id` for contextual follow-ups.
  - Atomically persists `user` + `assistant` + verified `MessageCitation` rows (plus full `grounded_answer` JSON snapshot in `metadata_json`) **only** when `status in ("grounded", "abstained")` and not `corpus_unavailable` / `retrieval_error`.
  - Deduplicates retries via `client_message_id`.
  - Never creates orphan conversations or persists `provider_error` / `validation_failed` turns.
  - Returns `conversation_id` on `GroundedAnswerResponse` and `X-Correlation-ID` on all error responses.

### Created Files
- `backend/app/schemas/conversations.py`: Strict Pydantic v2 schemas (`extra="forbid"` rejects spoofed `user_id`).
- `backend/app/api/v1/endpoints/conversations.py`:
  - `POST /api/v1/conversations` (`201`)
  - `GET /api/v1/conversations` (`200`, paginated `limit`/`offset`, optional `module` filter, aggregate `message_count`)
  - `GET /api/v1/conversations/{conversation_id}` (`200`, ordered messages + citations via `selectinload`)
  - `PATCH /api/v1/conversations/{conversation_id}` (`200`, rename, lightweight `COUNT` query)
  - `DELETE /api/v1/conversations/{conversation_id}` (`204`, cascade deletes messages/citations/assessments)
- `backend/tests/test_m211_conversations.py`: 4 comprehensive integration tests.

---

## 3. Frontend Implementation

- `frontend/src/types/legalAnswer.ts`: Added DTO/UI types for unified conversations and `create_conversation` / `client_message_id` / `conversation_id`.
- `frontend/src/types/index.ts`: Added `"assistant"` to `ConversationSummary.module`.
- `frontend/src/services/legalAnswerService.ts`: Added `listConversations()`, `createConversation()`, `getConversation()`, `renameConversation()`, `deleteConversation()`, and retry idempotency fields.
- `frontend/src/app/assistant/page.tsx`: Added collapsible saved-conversations sidebar (`New conversation`, list history with message counts, inline rename, delete confirmation dialog, skeleton loading, empty state, URL `?conversation=<id>` restoration after refresh, `client_message_id` retry reuse, and responsive mobile slide-over conversation drawer for `< md` viewports).
- `frontend/src/app/history/page.tsx`: Added `"Legal Assistant"` tab, resume links (`/assistant?conversation=<id>`), and real PostgreSQL `Delete` confirmation wired to `DELETE /api/v1/conversations/{id}`. Removed the outdated notice stating deletion was unavailable.
- `frontend/tests/legal-assistant.test.ts`: Added conversation CRUD service test.
- `frontend/tests/m211-conversations.test.ts`: Dedicated M2-11 test suite (pagination query params, `create_conversation` + `client_message_id`, safe `401`/`403`/`404`/`422`/`500` error handling, and empty/populated thread hydration).

---

## 4. Verification Results (2027-01-01 Final Run)

### Live PostgreSQL Schema Inspection (Read-Only)
- Alembic revision: `a8d3f1c9e4b2` (zero migrations added; existing data untouched: `3` conversations, `10` messages, `25` citations, `5` legal assessments).
- Verified existing indexes and foreign keys (`ON DELETE CASCADE` on `user_id`/`conversation_id`/`message_id`; `ON DELETE SET NULL` on `linked_complaint_id`/`legal_provision_id`/`complaint_id`).

### Automated Tests, Lint & Build
| Check | Result | Duration |
| :--- | :--- | :--- |
| `pytest tests/test_m211_conversations.py -q` | **5 passed, 0 failed** — covers `_build_default_engine()` regression, CRUD/ownership/`401`/`403`/`404`/`422`, auto-create + `client_message_id` retry dedupe + cross-user `403` + `X-Correlation-ID` + follow-up context framing, `provider_error` non-persistence, pagination (`limit`/`offset`/`total`), empty conversation retrieval, client-provided citations rejected (`422`), concurrent turn persistence, and DB transaction rollback. | `17.23s` |
| `pytest tests/test_m208_legal_answer_api.py tests/test_m207_grounded_orchestrator.py` (prior batch) | **18 passed, 0 failed** | — |
| `frontend/tests/m211-conversations.test.ts` + `legal-assistant.test.ts` | **11 passed, 0 failed, 0 skipped** (`FE_TEST_EXIT=0`) | `4.15s` |
| `npx eslint --max-warnings=0 src/app/assistant/page.tsx tests/m211-conversations.test.ts` | **PASS** (`ESLINT_EXIT=0`, 0 errors, 0 warnings) | `37s` |
| `npm run build` (`next build`, Turbopack, Cache Components) | **PASS** (`BUILD_EXIT=0`, TypeScript `15.0s`, `19/19` pages) | `51s` |
| `git diff --check` | **PASS** (exit `0`; LF→CRLF warnings only) | — |

---

## 5. Privacy & Security Guarantees

- All `/api/v1/conversations` endpoints require valid JWT (`get_current_user`) and enforce `conversation.user_id == current_user.id`.
- Client-supplied `user_id` is rejected (`422`, `extra="forbid"`).
- Structured logs emit only `conversation_id`, `user_id`, and `module` — never full legal question/answer text.
- Unverified/failed LLM turns are never persisted as successful assistant answers.
- Follow-up context is isolated strictly per user conversation and framed as untrusted data.

---

## 6. Known Limitations & Approval Gate

- Mobile slide-over drawer supports viewing and switching saved conversations; inline rename/delete controls remain in the desktop sidebar and on `/history`.
- `frontend/tests/m211-conversations.test.ts` runs via the scratch TypeScript/TSX loader until `register-alias.mjs` supports `next/*` and `.tsx`.
- Docker Desktop was not restarted during this run (zero destructive DB operations performed; zero commits or pushes).
- **Stopped cleanly at the M2-11 approval gate** — awaiting owner approval before formally advancing to M2-12.
