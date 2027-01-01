# NyayaAI — M2-13 Advanced Legal AI Capabilities Report

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**Status:** **COMPLETE (Offline / API / Component Verification)** — Live multilingual Gemini generation not invoked per spend gate.

---

## 1. Capabilities Implemented

### 1.1 Multilingual Legal Assistant (`en`, `hi`, `gu`)
- **Language-aware generation hints (`backend/app/rag/generation/grounded_orchestrator.py`):** Explicitly instructs the LLM provider to respond in Hindi (Devanagari) or Gujarati when requested while keeping exact `Article` / `Section` numbers and `chunk_id` identifiers unchanged.
- **Explicit translation limitation notice:** Automatically appends a `temporal_warnings` disclosure stating that plain-language explanations are translated while the official English statutory text and provision identifiers remain authoritative.
- Existing query-time language detection in `LegalQueryProcessor` is preserved.

### 1.2 Contextual Follow-Up Questions (User-Isolated)
- Integrated in `POST /api/v1/retrieval/answer`: when `conversation_id` is supplied and ownership passes (`conversation.user_id == current_user.id`), loads up to the **6 most recent turns strictly from that user's own conversation** and frames them inside `<conversation_history trust="untrusted_context">`.
- Fresh retrieval is **always** executed for every turn; conversation history never bypasses citation validation or grounding rules.

### 1.3 Verified Related Legal Provisions (`GET /api/v1/retrieval/related`)
- Added authenticated endpoint `GET /api/v1/retrieval/related?chunk_id=<id>&top_k=<1..10>` in `backend/app/api/v1/endpoints/retrieval.py`.
- Extracts **only** explicit same-corpus cross-references (`Article X` in Constitution v2; `Section Y` in BNS 2023) found verbatim inside the source chunk's text, and verifies each referenced provision exists in the loaded corpus.
- Uses `bns_ret.get_section_detail()` for verified commencement status (`in_force` / `not_in_force` / `status_unverified`) — zero hardcoded section numbers.
- Tags every item with `"relationship_basis": "explicit_text_cross_reference"`. Returns `404` on unknown chunks and `401` when unauthenticated.

### 1.4 Source Explorer UI (`CitationCard.tsx`)
- Added full SHA-256 expand/collapse toggle (`Full` / `Hide`) directly on citation cards.
- Added interactive **"Explore verified cross-referenced provisions"** control backed by `legalAnswerService.getRelatedProvisions(source.chunkId, 5)`, displaying `[NOT IN FORCE]` badges when reported by the backend and honest empty-state messaging when no explicit cross-references exist.

### 1.5 Prompt-Injection Resistance & Legal Disclaimer
- Retrieved source text remains wrapped inside `<retrieved_source trust="untrusted_data">` blocks; `detect_prompt_injection_patterns()` flags suspicious patterns in `prompt_injection_warnings`.
- Fabricated citations (e.g., `Article 999` injected via adversarial instructions) are rejected by post-generation citation validation (`status: "validation_failed"`).
- Mandatory `LEGAL_DISCLAIMER` is emitted on every `GroundedAnswerResponse` and displayed via `DisclaimerBanner` / footer notices across `/assistant` and `/history`.

---

## 2. Retrieval Evaluation Baseline (Honest Separation)

- **Real BM25 offline evaluation (existing `m207_hybrid_rag_eval_results.json`, zero fabrication):** `Recall@1/5/10 = 0.7451 / 1.0000 / 1.0000`, `Precision@1/5/10 = 0.9412 / 0.3059 / 0.1529`, `MRR = 0.9706`, `nDCG@1/5/10 = 0.9020 / 0.9421 / 0.9421`, `abstention = 1.0`, `mean latency = 31.231 ms`.
- **Real Dense / Real Hybrid evaluation:** Remain **BLOCKED / NOT RUN** because live Gemini query embeddings and full `1,151`-chunk indexing are gated pending owner billing authorization.
- **No fabricated benchmark scores** were added in M2-13.

---

## 3. Files Created & Modified

- Modified: `backend/app/rag/generation/grounded_orchestrator.py`, `backend/app/api/v1/endpoints/retrieval.py`, `frontend/src/services/legalAnswerService.ts`, `frontend/src/components/legal-assistant/CitationCard.tsx`.
- Created: `backend/tests/test_m213_advanced_capabilities.py` (3 tests: multilingual hint + translation notice + preserved chunk IDs; verified explicit cross-references + `404`/`401`; prompt injection + fabricated `Article 999` rejection).

---

## 4. M2-13 Full Implementation & Verification Update (2027-01-01)

### New Capabilities & Modules Added
- **Multilingual core:** [multilingual.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/multilingual.py) (`TranslationProvider`, `OfflineFallbackTranslationProvider`, `analyze_multilingual_query`, honest `translation_uncertainty` flagging).
- **Contextual follow-up & evidence labels:** [contextual_followup.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/contextual_followup.py) (`ContextualFollowUpResolver` resolving pronouns from user turns, `ambiguous_followup` clarification with `0` LLM calls, and qualitative `compute_evidence_quality_label()`).
- **Source Explorer & citation APIs:** [sources.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/sources.py) (`GET /api/v1/sources`, `/{source_id}`, `/{source_id}/provisions`, `GET /api/v1/citations/{citation_id}`), registered in `router.py`; alias `GET /api/v1/retrieval/related-provisions` added with structured `REFERENCES` metadata.
- **Frontend UI:** New [sources/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/sources/page.tsx), Sidebar link, `AssistantAnswerMessage.tsx` (detected language, qualitative evidence-quality badge, resolved follow-up chip, `/sources` link), `AbstentionMessage.tsx` (`ambiguous_followup` label).
- **Offline evaluator:** [run_m213_eval.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/run_m213_eval.py) → [m213_advanced_eval_results.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/m213_advanced_eval_results.json).
- **New test suites:** [test_m213_advanced_legal_ai.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_m213_advanced_legal_ai.py), [m213-advanced-assistant.test.ts](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/tests/m213-advanced-assistant.test.ts).

### Companion Documentation Suite
- [M2-13-MULTILINGUAL-ARCHITECTURE.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-MULTILINGUAL-ARCHITECTURE.md)
- [M2-13-CONTEXTUAL-RAG-DESIGN.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-CONTEXTUAL-RAG-DESIGN.md)
- [M2-13-RELATED-PROVISIONS.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-RELATED-PROVISIONS.md)
- [M2-13-SOURCE-EXPLORER.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-SOURCE-EXPLORER.md)
- [M2-13-EVALUATION-REPORT.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-EVALUATION-REPORT.md)
- [M2-13-SECURITY-AND-PROMPT-INJECTION.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-SECURITY-AND-PROMPT-INJECTION.md)
- [M2-13-API-REFERENCE.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-13-API-REFERENCE.md)

### Exact Verification Results
| Check / Command | Result | Duration |
| :--- | :--- | :--- |
| `backend/scripts/run_m213_eval.py` | **PASS** — `multilingual: 4/4 (1.0)`, `followup: 4/4 (1.0)`, `ipc_abstention: true`, `live_provider: NOT_RUN` | `< 5s` |
| `pytest tests/test_m213_advanced_legal_ai.py tests/test_m213_advanced_capabilities.py tests/test_m211_conversations.py tests/test_m210_e2e_integration.py tests/test_m208_legal_answer_api.py tests/test_m207_grounded_orchestrator.py -q` | **32 passed, 0 failed, 0 skipped** (exit `0`) | `96.43s` |
| `node --import tsx-loader.mjs --test tests/m213-advanced-assistant.test.ts tests/m211-conversations.test.ts tests/m210-e2e.test.ts tests/legal-assistant.test.ts tests/proxy-security.test.ts` | **22 passed, 0 failed, 0 skipped** (`FE_TEST_EXIT=0`) | `2.81s` |
| `npx eslint --max-warnings=0` (all 7 M2-13 frontend files) | **PASS** (`ESLINT_EXIT=0`, 0 errors, 0 warnings) | `41s` |
| `npm run build` (`next build`, Next.js `16.4.6`, Turbopack, Cache Components) | **PASS** (`BUILD_EXIT=0`, TypeScript `42s`, `20/20` pages incl. `○ /sources`) | `82s` |

### Remaining Limitations & Stop Gate
- **Live Gemini provider evaluation:** `NOT_RUN` (external API calls not authorized in M2-13).
- **Offline glossary coverage:** Unrecognized non-English terms set `translation_uncertainty=True` rather than fabricating translations.
- **Stop Gate:** Zero Gemini API calls, zero ChromaDB mutations, zero DB schema changes, zero Docker restarts, zero indexing flag activations, zero commits/pushes. **Stopped cleanly at M2-13 — M2-14 not started.**
