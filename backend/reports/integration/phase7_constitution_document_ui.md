# NyayaAI — Phase 7: Constitution Document Experience UI Redesign Report

| Field | Value |
|---|---|
| **Branch** | `feature/constitution-audit-v2` |
| **Scope** | `/constitution` document-style reading & learning redesign + structured educational response pipeline |
| **Live Indexing Locks** | `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False` |
| **Live Gemini Embedding / ChromaDB Operations** | None (0 calls) |

---

## 1. Summary of Changes

### Backend (Structured Educational Response & Provenance Preservation)
- **`backend/app/schemas/constitution.py`**
  - Added `source`, `part_number`, and `part_title` optional fields to `VerbatimExcerptOut`.
  - Added `ConstitutionProtectionPointOut` (`title`, `description`) and `ConstitutionEducationalOut` (`heading`, `introduction`, `protections`, `clarification_heading`, `clarification_text`, `key_takeaway`, `legal_context_note`).
  - Added `educational: ConstitutionEducationalOut | None = None` to `ConstitutionAnswerOut`.
- **`backend/app/services/rag_service.py`**
  - Added `_STRUCTURED_CONSTITUTION_SYSTEM_PROMPT`, `_clean_plain_text()`, `_extract_json_object_text()`, `_parse_educational_payload()`, and `_select_focused_hits()`.
  - Extended `LegalRAGResponse` with `educational_sections: dict[str, Any] | None = None` and `LegalRAGService.answer_question()` with `structured_constitution: bool = False`.
  - Populated `source`, `part_number`, and `part_title` inside `verbatim_excerpts` while keeping full `retrieval.hits` traceability in `citations` and `verbatim_excerpts`, and focusing prompt context when `structured_constitution=True`.
  - Preserved safe plain-text Markdown stripping fallback when non-JSON prose is returned (including existing mocked LLM tests).
- **`backend/app/workflows/constitution/tutor_workflow.py`**
  - Updated `ConstitutionTutorWorkflow.ask()` to invoke `rag_service.answer_question(..., structured_constitution=True)`.
  - Persisted `educational` sections inside `LegalAssessmentRecord.structured_payload["educational"]` (no database migrations required) and hydrated `answer.educational` cleanly during conversation replay in `_message_to_schema()`.

### Frontend (Document Edition Reading Experience & Collapsible Chrome)
- **`frontend/src/app/globals.css`**
  - Added Constitution editorial palette tokens (`--nyaya-navy-deep: #142D46`, `--nyaya-paper: #F7F5EF`, `--nyaya-tint: #EAF0F4`, `--nyaya-gold: #B79A60`, `--nyaya-slate: #394956`) and offline system serif stack `--font-editorial` / `.constitution-serif` (zero network font dependencies).
- **`frontend/src/components/navigation/Sidebar.tsx` & `frontend/src/components/layout/AppShell.tsx`**
  - Added desktop collapse/expand control (`w-64` <-> `w-20`) alongside the existing mobile slide-over drawer while keeping all workspace links intact.
  - Added optional `defaultSidebarCollapsed` and `surfaceClassName` props on `AppShell`.
- **`frontend/src/types/index.ts` & `frontend/src/services/mappers.ts`**
  - Added `ConstitutionProtectionPoint`, `ConstitutionEducationalAnswer`, `ConstitutionAnswer.educational`, `ConstitutionAnswer.partLabel`, and `VerbatimExcerpt` `source` / `partNumber` / `partTitle` mappings.
  - Added `formatPartLabel()` to render clean Constitutional Part headers (`Part III — Fundamental Rights`).
- **`frontend/src/components/constitution/ConstitutionAnswerCard.tsx`**
  - Redesigned as an editorial document card inside the Constitution page:
    - **Original Constitutional Text:** Renders directly relevant verbatim excerpts (filtering out unrelated BM25 tail articles), Part/Article labels, `Source: Constitution of India`, and `PDF page X · Printed page Y` (never inferring missing page metadata).
    - **Structured Educational Reading Sections:** Renders plain-language introduction, visual safeguard/protection cards (`#EAF0F4`), optional phrase clarification block, highlighted `Key Takeaway`, honest `Important Legal Context` box, and clean Markdown-stripped fallback prose for older persisted messages.
    - **Related Constitutional Provisions:** Interactive cross-reference chips excluding the active Article.
    - **Collapsible Drawers:** Separate expandable `Citations & Primary Sources` drawer and `Retrieval Coverage & Limitations` technical diagnostics panel.
- **`frontend/src/components/chat/ChatInput.tsx`**
  - Added optional `isSending`, `showVoice`, and `footerLeftExtra` props to support inline language selection and generating feedback inside the persistent bottom composer.
- **`frontend/src/app/constitution/page.tsx`**
  - Redesigned around the three-area Constitution reading experience (`#F7F5EF` ivory canvas, centered `#FFFFFF` document sheet, collapsible Constitution Index & Study History rail + mobile drawer, dynamic `THE CONSTITUTION OF INDIA` masthead with Part/Article title, session-based article bookmarking, multi-turn inquiry switcher, follow-up study chips, error retry recovery, and persistent bottom composer with English/Hindi/Gujarati selector and `Enter` / `Shift+Enter` support).

---

## 2. Regression Tests Added & Verification Results

### Backend Verification
- **`backend/tests/test_rag_integration.py`**
  - Added `test_structured_constitution_parses_json_and_falls_back_cleanly` verifying fenced JSON parsing, Markdown stripping, `part_number`/`part_title`/`source` excerpt fields, and plain-text fallback (`educational_sections=None`).
- **`backend/tests/test_constitution_api.py`**
  - Added `test_constitution_ask_persists_and_replays_structured_educational_payload` verifying `POST /api/v1/constitution/ask` and `GET /api/v1/constitution/conversations/{conversation_id}` persist and replay `answer.educational` and `verbatim_excerpts` Part metadata.
- **Full Backend Test Suite (`Set-Location backend; .\.venv\Scripts\pytest.exe tests -q`):**
  - **176 passed** (exit code `0`, 164.29s). Zero failures, zero skipped.

### Frontend Verification
- **`frontend/tests/auth-and-mappers.test.ts`**
  - Added mapper test verifying `partLabel`, structured `educational` fields, and `VerbatimExcerpt.partNumber` preservation.
- **`frontend/tests/constitution-service.test.ts`**
  - Added test verifying structured `educational` payload mapping and replay across Gujarati (`gu`) follow-up queries with preserved `conversation_id`.
- **Checks Executed After Final Edits:**
  - `.\node_modules\.bin\tsc.cmd --noEmit`: **PASS** (exit code `0`)
  - `node --experimental-strip-types --import ./tests/register-alias.mjs --test tests/*.test.ts`: **20/20 PASS** (`pass 20`, `fail 0`, `skipped 0`)
  - `npm run lint`: **PASS** (exit code `0`)
  - `npm run build`: **PASS** (Next.js 16.4.6 Turbopack compiled and generated `17/17` routes, exit code `0`)
  - `git diff --check`: **PASS** (exit code `0`)

---

## 3. Safety & Integrity Confirmation

- Verified `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`).
- Verified `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`).
- Verified `git diff --exit-code backend/scripts/index_constitution_v2.py backend/app/rag/indexing/v2_vector_indexer.py backend/app/rag/chunking/v2 backend/app/rag/embeddings/embedding_service.py backend/backups` exited `0` (unchanged).
- No `.env`, `.env.local`, Docker config, Alembic migrations, ChromaDB collections, or Git commits/pushes were modified.
- **Live Browser QA Note:** Automated tests verified backend RAG/API persistence and frontend TypeScript/mapper/service/build checks; live authenticated browser visual verification against a running local Next.js + FastAPI server remains recommended before release sign-off.
