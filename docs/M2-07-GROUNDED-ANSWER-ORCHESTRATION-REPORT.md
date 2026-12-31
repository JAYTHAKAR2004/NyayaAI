# M2-07 — Production Grounded Answer Orchestration Report

| Field | Value |
| :--- | :--- |
| **Milestone** | M2-07 Production Grounded Answer Orchestration |
| **Repository** | `D:\Downloads\BEST AI PROJECTS\NyayaAI` |
| **Branch / HEAD** | `feature/redis-rate-limiter` @ `905d3110b1072c40fcc9f32e8d285447fc1a72c6` |
| **Date** | 2026-12-31 |
| **Full Backend Suite** | **`479 passed, 7 skipped, 0 failed`** (`6` pre-existing warnings, `179.91s`) |
| **Gemini API Calls / ChromaDB Mutations** | **`0` / `0`** |
| **Safety Flags** | **ALL UNCHANGED (`False` / unset)** |

---

## 1. Architecture & Data Flow
`GroundedLegalAnswerOrchestrator` layers cleanly on top of the verified M2-05/M2-06 retrieval engine with zero redesign and zero duplicate abstractions:

```text
User Question (+ optional filters / language / top_k)
  └─▶ UnifiedHybridRAGEngine.search()
        └─▶ Pre-LLM Abstention Gates (0 LLM calls on: retrieval_error,
            corpus_unavailable, ipc_source_unavailable, no_relevant_evidence,
            unverified_sources_only)
              └─▶ format_document_context()
                    ├─ Constitution v2 & BNS 2023 metadata + commencement_status
                    ├─ [NOT IN FORCE] warning (when corpus metadata confirms)
                    └─ frame_untrusted_passage(..., trust="untrusted_data")
                       + detect_prompt_injection_patterns()
                          └─▶ LLMProvider.generate() (lazy Gemini or injected fake)
                                └─▶ Strict JSON + Pydantic v2 parsing (_RawLLMAnswer)
                                      └─▶ validate_generated_citations()
                                            ├─ chunk_id existence & corpus check
                                            ├─ Article/Section check (explicit + inline)
                                            ├─ Cross-corpus & IPC→BNS rejection
                                            └─ Metadata-enforced [NOT IN FORCE] status
                                                  └─▶ GroundedAnswerResponse
                                                      (verbatim_sources vs explanation/claims)
```

---

## 2. Implemented Components

### 2.1 `backend/app/rag/generation/answer_generator.py` (Extended, Backward-Compatible)
- Preserves existing `format_document_context()` and `LegalAnswerGenerator.generate_answer()` contracts.
- **Constitution formatting:** Article number/title, Part number/title, Schedule/Appendix, Source ID, Source, Page, Provision Status.
- **BNS formatting:** Act name, Section number/title, Chapter number/title, `Effective From`, `Commencement Status`, and verbatim `commencement_note` when present (never invented).
- **Legal status:** Emits `Legal Status Warning: [NOT IN FORCE]` strictly when `commencement_status == "not_in_force"` (e.g., BNS Section `106(2)` metadata).
- **Prompt injection protection:** Reuses `detect_prompt_injection_patterns()` and wraps all passage text using `frame_untrusted_passage(..., trust="untrusted_data")`, neutralizing embedded `</retrieved_source>` breakout tags.

### 2.2 `backend/app/rag/generation/grounded_orchestrator.py` (New)
- **Strict Pydantic v2 models (`extra="forbid"`):**
  - `VerifiedSourceBlock`: verbatim retrieved text, corpus, provision metadata, `effective_from`, `commencement_status`, `not_in_force`, `source_authority`, `source_reference`, `source_sha256`, `citation_label`, `verified`, `injection_warning`.
  - `GroundedClaim`: AI plain-language claim with strictly validated `cited_chunk_ids`, metadata-derived `cited_provisions`, and metadata-derived `not_in_force`.
  - `CitationValidationResult`: `is_valid`, `accepted_chunk_ids`, `rejected_citations` (typed reason codes), and `warnings`.
  - `GroundedAnswerResponse`: separates `verbatim_sources`, `explanation`, `claims`, `verified_citations`, `legal_status_warnings`, `temporal_warnings`, `missing_source_warnings`, `prompt_injection_warnings`, `abstained`, `abstention_reason`, and mandatory `LEGAL_DISCLAIMER`.
- **Re-exported** via `backend/app/rag/generation/__init__.py`.
- **Lazy LLM instantiation:** Does not construct `GeminiLLMProvider` unless generation is actually invoked and no provider is injected.

### 2.3 Post-Generation Citation Validation & Abstention
- **Pre-LLM abstention (strictly `0` LLM calls):** `retrieval_error`, `corpus_unavailable`, `ipc_source_unavailable` (both query text and `document_type="ipc"` filter), `no_relevant_evidence`, and `unverified_sources_only` (missing checksum/source reference).
- **Validation checks:** Rejects `fabricated_chunk_id`, `fabricated_article`, `fabricated_section`, `cross_corpus_substitution`, `bns_to_constitution_substitution`, `ipc_to_bns_substitution`, and claims without valid `cited_chunk_ids` — checking both structured JSON arrays **and** inline `Article <N>` / `Section <N>` references in `statement` and `explanation`.
- **Metadata authority:** Never trusts LLM-supplied source metadata or commencement status; `[NOT IN FORCE]` warnings and labels are derived strictly from verified corpus metadata even when omitted by the LLM.
- **Provider & JSON safety:** Malformed JSON/schema errors and provider exceptions return `status="provider_error"` with sanitized diagnostics (`sanitize_error_text()`), zero API-key/prompt leakage, zero fabricated fallback law, and verified `verbatim_sources` preserved.

### 2.4 `RetrievalHealthResponse` Schema Sync
- Updated [backend/app/schemas/retrieval.py](../backend/app/schemas/retrieval.py) and [backend/app/api/v1/endpoints/retrieval.py](../backend/app/api/v1/endpoints/retrieval.py) to expose optional backward-compatible fields from `engine.health_snapshot()`:
  - `constitution_vector_enabled` (default `False`)
  - `constitution_vector_collection` (default `None`)
  - `bns_vector_enabled` (default `False`)
  - `bns_vector_collection` (default `None`)
  - `vector_coverage` (default `{}`)
- Zero credentials, API keys, or internal filesystem paths exposed.

### 2.5 `_query_term_coverage()` Optimization
- In [backend/app/rag/retrieval/unified_hybrid_engine.py](../backend/app/rag/retrieval/unified_hybrid_engine.py): extracted `_tokenize_query_terms()` so `_merge_per_corpus_bm25()` tokenizes the query **once** instead of once per candidate row, and switched candidate matching to early-exit once all query terms are covered.
- Verified **100% identical** ranking and metrics vs M2-06.3 while cutting offline latency nearly in half (see §4).

---

## 3. Files Created & Modified in M2-07
### Modified
- [backend/app/rag/generation/answer_generator.py](../backend/app/rag/generation/answer_generator.py) (`+64 / -6`)
- [backend/app/rag/generation/__init__.py](../backend/app/rag/generation/__init__.py) (`+14`)
- [backend/app/schemas/retrieval.py](../backend/app/schemas/retrieval.py) (`+5`)
- [backend/app/api/v1/endpoints/retrieval.py](../backend/app/api/v1/endpoints/retrieval.py) (`+5`)
- [backend/app/rag/retrieval/unified_hybrid_engine.py](../backend/app/rag/retrieval/unified_hybrid_engine.py) (`+42 / -19` in M2-07; cumulative diff vs HEAD `905d311` also includes M2-06.1 & M2-06.3)

### Created
- [backend/app/rag/generation/grounded_orchestrator.py](../backend/app/rag/generation/grounded_orchestrator.py)
- [backend/tests/test_m207_grounded_orchestrator.py](../backend/tests/test_m207_grounded_orchestrator.py) (`13` collected test cases across all 17+ requirements)
- [backend/reports/m207_hybrid_rag_eval_results.json](../backend/reports/m207_hybrid_rag_eval_results.json) *(preserves `m2062` and `m2063` reports untouched)*
- [docs/M2-07-GROUNDED-ANSWER-ORCHESTRATION-REPORT.md](M2-07-GROUNDED-ANSWER-ORCHESTRATION-REPORT.md) (this report)

---

## 4. Verification, Tests & Performance Comparison

### 4.1 Test Counts
| Suite | Result | Duration | Notes |
| :--- | :--- | ---: | :--- |
| Focused M2-07 + RAG/eval suite (`6` files, `64` tests) | **`64 passed, 0 failed, 1 warning`** | `27.80s` | Covers all `13` M2-07 tests (incl. 5 parameterized citation-rejection cases), `test_rag_integration.py`, M2-06.3, M2-06.2, M2-06.1, and M2-05. |
| Full backend regression suite (`backend/tests/`) | **`479 passed, 7 skipped, 0 failed, 6 warnings`** | `179.91s` | `+13` tests vs M2-06.3's `466`. Same `6` pre-existing `SAWarning` / `StarletteDeprecationWarning` warnings. Zero unresolved failures. |
| `git diff --check` | **Exit `0`** | — | Clean. |

### 4.2 Offline Benchmark Comparison (`run_m2062_eval.py`: M2-06.3 vs M2-07)
| Metric | M2-06.3 | M2-07 | Exact Match |
| :--- | ---: | ---: | :--- |
| `Recall@1 / @5 / @10` | `0.745098 / 1.0 / 1.0` | `0.745098 / 1.0 / 1.0` | **`MATCH=True`** |
| `Precision@1 / @5 / @10` | `0.941176 / 0.305882 / 0.152941` | `0.941176 / 0.305882 / 0.152941` | **`MATCH=True`** |
| `nDCG@1 / @5 / @10` | `0.901961 / 0.942097 / 0.942097` | `0.901961 / 0.942097 / 0.942097` | **`MATCH=True`** |
| `MRR` | `0.970588` | `0.970588` | **`MATCH=True`** |
| `citation / attribution / contam / dup / abstention` | `1.0 / 1.0 / 0.0 / 0.0 / 1.0` | `1.0 / 1.0 / 0.0 / 0.0 / 1.0` | **`MATCH=True`** |
| `error_counts` | `{'weak_retrieval_ranking': 1}` | `{'weak_retrieval_ranking': 1}` | **`MATCH=True`** |
| **Latency `mean / p50 / p95 / max` (ms)** | `57.115 / 47.0 / 109.0 / 141.0` | **`31.231 / 31.0 / 78.0 / 78.0`** | **`-45.3%` mean / `-34.0%` p50 / `-28.4%` p95 / `-44.7%` max** |

---

## 5. Known Limitations
1. **No live Gemini end-to-end generation run:** All M2-07 tests use deterministic fake `LLMProvider` implementations; live Gemini structured-JSON adherence has not yet been tested (requires separate authorization).
2. **Inline citation heuristic:** `_INLINE_ARTICLE_RE` / `_INLINE_SECTION_RE` catch standard `Article N` / `Section N` forms; exotic formatting (e.g., Roman numerals or implicit references) should still be treated as plain-language explanation rather than legal authority.
3. **Orchestrator not yet exposed via a new FastAPI route:** Deferred cleanly to **M2-08**.
4. **Full `1,151`-chunk indexing, live dense/hybrid benchmarks, human legal review (`M205-Q01..Q09`), and IPC `1860` corpus:** Still pending/unavailable.

---

## 6. Safety Flags & Boundaries Confirmed
- `PHASE_2B_LIVE_EXECUTION_ENABLED = False`
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False`
- `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False`
- `NYAYAAI_ENABLE_V2_INDEXING`: unset
- Zero full indexing, zero Gemini API calls, zero ChromaDB mutations, zero production routing activation, zero DB/Docker/backup changes, zero Git commits or pushes.

---

## 7. Next Milestone
**M2-08 — Unified Legal Answering API** (authenticated `POST /api/v1/retrieval/answer` endpoint exposing `GroundedLegalAnswerOrchestrator` with Pydantic v2 schemas, rate limiting, correlation IDs, conversation context support, and API security tests), followed by **M2-10** frontend `retrievalService.ts` integration.
