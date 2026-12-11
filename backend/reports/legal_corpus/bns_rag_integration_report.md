# NyayaAI — Phase 9.4: BNS 2023 RAG Generation Integration Report

| Field | Value |
|---|---|
| **Generated At (UTC)** | `2026-12-11T15:46:00Z` |
| **Retriever Backend** | `BNSRetriever` (`backend/data/legal_corpus/bns/bns_chunks.jsonl`, `450` chunks) |
| **LLM Abstraction** | Reuses `app.rag.generation.llm_provider` (`LLMProvider`, `create_llm_provider`, `normalize_llm_content`, `sanitize_error_text`) |
| **Database / Vector Operations** | None (`0` DB writes/migrations, `0` embeddings, `0` ChromaDB calls) |
| **Test Mode** | Offline with mocked `LLMProvider` (`MockBNSLLMProvider`) — **live Gemini generation not executed** |

---

## 1. Architecture Summary

```
User Question + Language + top_k
   │
   ▼
BNSRAGService.answer_question()   [backend/app/services/bns_rag_service.py]
   │
   ├─► 1. BNSRetriever.retrieve() [450 BNS chunks; isolated from Constitution]
   │       ├─► External Statute Guard (IPC/CrPC/BNSS/BSA/Constitution-only -> honest abstention)
   │       └─► Relevance Threshold & Context Check -> If insufficient: abstain with 0 LLM calls
   │
   ├─► 2. Context Assembly (_format_bns_chunk_context)
   │       └─► Injects Chunk ID, Act, Chapter, Section/Subsection/Clause, PDF Page, Gazette ID, SHA-256, Commencement Status
   │
   ├─► 3. Existing LLMProvider (via create_llm_provider -> GeminiLLMProvider or injected mock)
   │       └─► System grounding rules + passive statutory reference framing
   │
   └─► 4. Output Normalization, Metadata Lock & Safeguards
           ├─► Structured JSON or clean prose parser (_parse_bns_llm_output)
           ├─► Deterministic commencement enforcement (_enforce_commencement_disclosure)
           └─► Returns BNSRAGResponse [backend/app/schemas/bns.py]
```

---

## 2. Files Created and Modified

### Created
1. `backend/app/schemas/bns.py` — Independent Pydantic v2 schemas: `BNSQuestionRequest`, `BNSCitation`, `BNSRetrievalMetadata`, `BNSStructuredExplanation`, and `BNSRAGResponse`.
2. `backend/app/services/bns_rag_service.py` — `BNSRAGService` and `BNSRAGServiceError`, integrating `BNSRetriever` with `LLMProvider` (`create_llm_provider`), relevance thresholding, legal grounding prompts, commencement enforcement, IPC/CrPC abstention safeguards, and sanitized error handling.
3. `backend/tests/test_bns_rag_service.py` — `17` offline tests using `MockBNSLLMProvider` (zero live Gemini calls).
4. `backend/reports/legal_corpus/bns_rag_integration_report.md` — This report.

### Modified
1. `backend/app/services/__init__.py` — Added service layer exports (`BNSRAGService`, `BNSRAGServiceError`, `BNS_LEGAL_DISCLAIMER`).
2. `backend/app/rag/retrieval/bns_retriever.py` — Added cross-statute section isolation (`_NON_BNS_ADJACENT_SEC_RE` and `_NON_BNS_STATUTE_ONLY_RE`) so IPC/CrPC/BNSS/BSA/Constitution section numbers (such as `CrPC Section 154` or `IPC Section 302`) never resolve to unrelated BNS sections of the same number.
3. `backend/app/services/bns_rag_service.py` — Fixed closing-parenthesis boundary matching in `_BNS_106_2_IN_FORCE_CLAIM_RE` / `_BOTH_106_IN_FORCE_CLAIM_RE` to detect conflicting `106(2)` active claims cleanly.

---

## 3. Legal & Operational Safeguards Implemented

1. **Zero LLM Calls on Insufficient Context:** Abstains before touching the LLM when retrieval returns insufficient context, fails `relevance_threshold`, requests a missing section (`Section 999`, `Section 24A`), or queries non-BNS statutes (`IPC`, `CrPC`, `BNSS`, `Constitution`).
2. **No IPC/BNS Conflation:** Even on mixed comparative queries (e.g., `"Compare BNS Section 103 with IPC Section 302."`), `BNSRetriever` strips `IPC 302` from BNS exact-section matching so unrelated BNS Section `302` (*Uttering words, etc., with deliberate intent to wound religious feelings...*) is never mistakenly retrieved.
3. **Immutable Metadata-Backed Commencement Status:**
   - `BNSRAGResponse.commencement_status` and `BNSCitation.commencement_status` come exclusively from `BNSRetriever` (`in_force`, `not_in_force`, `status_unverified`) backed by `bns_source_manifest.json`.
   - Even if a mocked LLM returns conflicting prose asserting Section `106(2)` is currently in force, `BNSRAGService` keeps `commencement_status = "not_in_force"`, logs a conflict warning, and appends an authoritative `Verified Commencement Notice (NOT IN FORCE)` citing MHA Notification `S.O. 850(E)`.
   - On Section `106(1)` queries, `BNSRAGService` retains `in_force` for `(1)` while disclosing co-located Section `106(2)`'s `NOT IN FORCE` status.
4. **Sanitized Failure Handling & Secret Protection:** Retrieval errors, timeouts (`TimeoutError`), `LLMGenerationError`, provider initialization errors, empty/non-textual outputs, and malformed/incomplete structured JSON all wrap cleanly into `BNSRAGServiceError` through `sanitize_error_text(...)`, preventing API keys, bearer tokens, prompt blocks, or stack traces from leaking.
5. **Non-Overwriting Citation Provenance:** Preserves `act_name`, `act_number`, `chapter_number`, `chapter_title`, `section_number`, `subsection_number`, `clause_number`, `section_title`, `source_page`, `chunk_id`, `source_sha256`, and `commencement_status` without fabricating missing values (`None` preserved when absent).

---

## 4. Test Results (Offline / Mocked LLM)

Executed in `backend/.venv` with `OPENBLAS_NUM_THREADS=1`:

- **BNS RAG, BNS Retriever, BNS Chunker & Constitution/RAG Offline Suites (`96` tests):** **96 passed** in `14.07s`
  - `tests/test_bns_rag_service.py`: `17/17 passed` *(mocked `LLMProvider`)*
  - `tests/test_bns_retriever.py`: `9/9 passed`
  - `tests/test_bns_chunker.py`: `9/9 passed`
  - `tests/test_constitution_chunker_v2.py`: `19/19 passed`
  - `tests/test_audit_constitution.py`: `11/11 passed`
  - `tests/test_retrieval_evaluation_v2.py`: `8/8 passed`
  - `tests/test_rag_integration.py`: `23/23 passed`
- **Constitution & Complaint API Suites (`18` tests):** **18 passed** in `11.19s` (`14` Constitution + `4` Complaint)
- **Constitution V2 Indexer Safety Suite (`82` tests):** **82 passed** in `20.48s`
- **Combined offline verification count:** **196 passed, 0 failed**

---

## 5. Sample Mocked Responses Observed in Automated Tests

1. **Murder (`"What is the punishment for murder under BNS?"`):**
   - `primary_section = "103"`, `commencement_status = "in_force"`, prompt contains Section `103` (*"Punishment for murder."*) and strict grounding rules; `citations[0]` retains `chunk_id` starting `bns_2023_s103_c00_`, `source_page = 34`, `source_sha256`.
2. **Criminal Conspiracy Structured JSON (`"Explain criminal conspiracy."`):**
   - Returns `primary_section = "61"`, validates `BNSStructuredExplanation`, separates `"Statutory Basis"` from `"Plain-Language Explanation"`, key points, commencement notice, and limitations.
3. **Adversarial Section 106(2) Override Check (`"Explain Section 106(2) and its commencement status."`):**
   - Even when mock LLM emitted `"Section 106(2) is currently in force..."`, output returned `commencement_status = "not_in_force"`, conflict warning in `warnings`, and appended `"Verified Commencement Notice (NOT IN FORCE): ... excluded under MHA Notification S.O. 850(E) dated 2024-02-23"`.
4. **IPC/CrPC Abstention (`"What does CrPC Section 154 say about FIR?"`):**
   - `has_sufficient_context = False`, `citations = []`, `mock_llm.calls == []` (`0` LLM calls), explicitly stating IPC/CrPC/BNSS/BSA/Constitution provisions are outside the BNS corpus and never silently substituted.

---

## 6. Known Limitations & Mocked vs. Live Validation Distinction

1. **Mocked LLM Tests Only — Not Live Gemini Validation:** Every automated test in `test_bns_rag_service.py` used `MockBNSLLMProvider`. Live Gemini (`gemini-3.8-flash`) response quality, Hindi/Gujarati output adherence, latency, and real prompt edge behavior have **not** been evaluated in this phase.
2. **Not Claiming Production Readiness:** Because live Gemini generation, HTTP API routing, conversation persistence, and human legal review of generated answers have not been run for BNS, `BNSRAGService` is verified at offline unit/integration level only and is not yet production-validated end-to-end.
3. **BNS Statute-Only Scope:** Cross-statute criminal procedure queries requiring BNSS (`2023`) or BSA (`2023`) intentionally abstain until those corpora are processed and integrated.

---

## 7. Safety & Git State Confirmation

- **No External Operations Executed:** Zero live Gemini calls, zero embeddings generated, zero ChromaDB reads/writes, zero PostgreSQL writes or migrations.
- **Execution Locks Untouched:** Both `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py#L48`) and `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py#L57`).
- **Protected Assets Untouched:** Constitution `801`-chunk corpus, BNSS source PDF, backups, `.env`/`.env.local`, and database models remain untouched. Zero Git staging, commits, or pushes performed.
