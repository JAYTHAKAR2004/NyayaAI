# NyayaAI — Phase 9.6.2: Premium BNS Legal Answer Experience

**Branch:** `feature/bns-corpus-v1`
**Status:** COMPLETED (Offline Verified)

---

## 1. Root-Cause Diagnosis

Inspection of the BNS RAG pipeline, schemas, mappers, and frontend rendering identified three distinct causes behind the degraded Section 103 presentation:

1. **Escaped Markdown & Unrendered Prose (`bns_rag_service.py` + `BNSAnswerView.tsx`):**
   - When `strict_structured_output=False`, Gemini prose responses containing backslash-escaped Markdown (`\###`, `\*\*`, `\*`, `\-`, `1\.`) were forwarded unaltered.
   - `BNSAnswerView.tsx` rendered `result.answer` and `plainExplanation` inside `<div className="whitespace-pre-line">`, displaying literal `\###` and `\**` sequences instead of clean headings, bold text, bullet points, or blockquotes.
2. **Truncated Statutory Text (`schemas/bns.py` + `bns_rag_service.py`):**
   - `BNSCitation` carried only `excerpt` clipped at `max_excerpt_chars=360`, cutting off Subsection 103(2) on longer sections and mixing statutory quotes into general explanation boxes.
3. **Unstructured Hierarchy & Repetitive Citations (`BNSAnswerView.tsx`):**
   - Punishment and subsection distinctions (`103(1)` individual murder vs. `103(2)` mob/group murder) lacked dedicated summary and subsection slots, while all citations were rendered identically with inline rank/score clutter and repetitive truncated snippets.

---

## 2. Files Changed & Created

### Backend
- `backend/app/schemas/bns.py`
  - Removed duplicate definitions of `BNSSearchResponse`, `BNSSubsectionCommencementInfo`, and `BNSSectionDetailResponse`.
  - Added `statutory_text: str | None = None` to `BNSCitation`.
  - Added `BNSSubsectionExplanation` (`label`, `summary`, `ingredients`) and extended `BNSStructuredExplanation` with `quick_answer` and `subsection_breakdown`.
- `backend/app/services/bns_rag_service.py`
  - Added `_unescape_ai_markdown()` to normalize escaped Markdown (`\###`, `\**`, `\*`, `\-`, etc.) across AI explanations and structured summary fields while preserving exact verbatim Gazette text in `citations[*].statutory_text` and `excerpt`.
  - Populated `statutory_text=raw_content` on `_hit_to_citation()`.
  - Updated `_parse_bns_llm_output()` and `answer_question()` instructions to support `quick_answer` and `subsection_breakdown` safely without breaking prose fallback.
- `backend/tests/test_bns_rag_service.py`
  - Added `test_13_section_103_markdown_normalization_and_full_statutory_text` verifying normalization of literal `\###`/`\**` artifacts and full untruncated Gazette text (> 360 chars, containing both `(1)` and `(2)`) for Section 103.

### Frontend
- `frontend/src/types/index.ts`
  - Added `statutoryText?: string | null` on `BNSCitation`, `BNSSubsectionExplanation`, and `quickAnswer` / `subsectionBreakdown` on `BNSStructuredExplanation`.
- `frontend/src/services/mappers.ts`
  - Mapped new DTO fields in `mapBNSCitation` and `mapBNSAskResponse`.
  - Added `formatBNSCitationCopyText()` and `partitionBNSCitations()` to format structured copy text and separate primary vs. related citations without duplication.
- `frontend/src/lib/bnsMarkdown.ts` *(new)*
  - Added `sanitizeMarkdownInput()`, `unescapeMarkdownArtifacts()`, `parseMarkdownBlocks()`, `parseInlineTokens()`, and `deriveQuickAnswerFromText()` in pure TypeScript.
  - Strips dangerous `<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, `<svg>`, raw HTML tags, and `javascript:` URIs before block/inline tokenization (no HTML serialization or `dangerouslySetInnerHTML`).
- `frontend/src/components/bns/SafeMarkdown.tsx` *(new)*
  - Pure React renderer for headings (`h3`–`h5`), bullet lists, ordered lists, blockquotes, horizontal dividers, and inline bold/italic/code spans.
- `frontend/src/components/bns/BNSCitationCard.tsx` *(new)*
  - Distinct primary vs. related citation card featuring Act/Chapter/PDF page display, `BNSStatusBadge`, **Copy Citation**, **Open Section**, optional BM25 rank/score visibility, expandable provision preview for related hits, and expandable provenance drawer (Gazette ID, source file, chunk type/index, and full SHA-256 with **Copy SHA-256**).
- `frontend/src/components/bns/BNSAnswerView.tsx`
  - Redesigned into the 6-part legal document hierarchy using NyayaAI navy (`#142B42`), ivory (`#FAF8F2`), and muted bronze (`#B79A60` / `#8C7042`):
    - **A. Legal Answer Header:** Act/Chapter context, section heading, research query, `BNSStatusBadge`, section navigation chips, Section 106(2) `NOT IN FORCE` alert (`S.O. 850(E)`), and backend warnings.
    - **B. Quick Legal Answer:** Lead highlight box backed by `quickAnswer` or safe lead-sentence extraction (`deriveQuickAnswerFromText`).
    - **C. Understanding the Provision (AI-Assisted Explanation):** Subsection comparison cards (`subsectionBreakdown`), Markdown-rendered narrative (`SafeMarkdown`), key takeaways, commencement/scope notes, and honest abstention rendering when `hasSufficientContext` is false.
    - **D. Original Statutory Text:** Untruncated Gazette text (`statutoryText ?? excerpt`) with exact wording preservation, **Copy Statutory Text**, and automatic collapse toggle only when lengthy (`> 1800` chars).
    - **E. Sources & Gazette Verification:** Separated **Primary Citation** vs. **Related Provisions**, optional rank/score toggle, expandable provenance, and collapsed Retrieval Telemetry accordion.
    - **F. Legal Information Disclaimer:** Clean footer preserving `result.legalDisclaimer`.
- `frontend/tests/bns-markdown.test.ts` *(new)* & `frontend/tests/bns-service.test.ts`
  - Added unit regression tests covering Section 103 escaped Markdown cleanup, XSS/HTML sanitization, full untruncated `statutoryText`, `subsectionBreakdown` mapping, `partitionBNSCitations()`, `formatBNSCitationCopyText()`, and `deriveQuickAnswerFromText()`, and fixed the mismatched `total_results` mock expectation in `bns-service.test.ts`.

---

## 3. Verification Results (Latest Post-Edit Runs)

### Backend (`backend/.venv/Scripts/python.exe -m pytest ... -v`)
- Command: `tests/test_bns_rag_service.py tests/test_bns_api.py tests/test_bns_retriever.py tests/test_constitution_api.py tests/test_complaint_api.py -v`
- Result: **55 passed, 0 failed** in `10.46s` (with mocked LLM; zero live Gemini calls).

### Frontend
- `npx tsc --noEmit`: **PASS** (exit 0)
- `npm run lint` (`eslint`): **PASS** (exit 0)
- `node --experimental-strip-types --import ./tests/register-alias.mjs --test tests/*.test.ts`: **29 passed, 0 failed**
- `npm run build` (`next build`): **PASS** (exit 0; all 18 static/dynamic routes built cleanly, including `/bns`, `/constitution`, `/complaint`)

### Repository Hygiene & Safety Checks
- `git diff --check`: **PASS** (exit 0)
- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` verified in `backend/app/rag/indexing/v2_vector_indexer.py`.
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False` verified in `backend/scripts/index_constitution_v2.py`.
- No live Gemini or embedding API calls made; ChromaDB, PostgreSQL, `.env`/`.env.local`, Constitution UI/RAG, Complaint module, corpus files, and Git commit/push state left untouched.
- Previous Phase 9.6.1 background server daemons (`task-4386` uvicorn, `task-4393` next start) were stopped cleanly prior to rebuilding `.next`.
