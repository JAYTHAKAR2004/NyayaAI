# NyayaAI Phase 2C.3 — Independent Read-Only Audit of Appendix I Split & V2 Corpus

- **Audit Scope:** Phase 2C.2 legal-aware Appendix I split (`const_v2_0d042a88bafa3438bd05eed7` -> `4` children) and regenerated `801`-chunk Constitution v2 corpus
- **Audit Mode:** Strictly read-only inspection, offline script verification against committed Git `HEAD` (`a1a8fa7`), and offline regression test execution
- **Final Verdict:** **`APPROVED FOR LIVE INDEXING APPROVAL REVIEW`**
  *(Note: Approval for live-indexing review is **not** permission to execute live indexing or call external APIs.)*

---

## 1. Inspected Artifacts
- [schedule_appendix_chunker.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/chunking/v2/schedule_appendix_chunker.py) (lines 1–135, 570–654)
- [chunks.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunks.jsonl) & committed Git `HEAD:backend/reports/constitution_chunks_v2/chunks.jsonl` (`a1a8fa7`)
- [chunk_stats.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunk_stats.json)
- [chunk_audit_report.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunk_audit_report.md)
- [test_constitution_chunker_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_constitution_chunker_v2.py), [test_retrieval_evaluation_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_retrieval_evaluation_v2.py), [test_v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_v2_vector_indexer.py)
- [live_indexing_design.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_design.md) & [live_indexing_approval_checklist.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md)

---

## 2. Independent Verification of All 11 Audit Criteria

Verified directly against committed Git `HEAD` (`a1a8fa7`) and live on-disk `chunks.jsonl`:

| # | Criterion | Independent Result | Evidence / Measured Output |
|---|---|---|---|
| 1 | Original Appendix I parent absent; replaced by 4 children | **PASS** | `GIT_HEAD_COUNT: 798`, `CUR_COUNT: 801`, `PARENT_IN_CUR: False`, `CHILDREN_COUNT: 4` |
| 2 | Child IDs deterministic & unique | **PASS** | `UNIQUE_IDS: 801` (`0` duplicates); IDs match `test_appendix_i_part_iii_legal_aware_split_integrity` across consecutive runs |
| 3 | Child text reconstructs original parent body identically | **PASS** | `EXACT_RECON_VS_GIT_HEAD: True` (`"\n".join(child_bodies) == head_body`, exact `8,413` chars after header) |
| 4 | Source spans & page ranges monotonic & non-overlapping | **PASS** | `SPAN_OVERLAPS: 0` across `10` child spans; child `body_len == last_span_end` (`1676`, `3012`, `3301`, `421`); pages `384-385`, `385-387`, `387-390`, `390-390` |
| 5 | Legal hierarchy & parent-lineage metadata preserved | **PASS** | All 4 children carry `unit_type="appendix_section"`, `appendix_number="I"`, `appendix_title="THE CONSTITUTION (ONE HUNDREDTH AMENDMENT)"`, `appendix_part="PART III"`, `appendix_schedule="THE THIRD SCHEDULE"`, `parent_section_breadcrumb`, `parent_chunk_id="const_v2_0d042a88bafa3438bd05eed7"`, `parent_chunk_index=4`, `child_index=0..3`, `child_total=4`, `is_synthetic=False` |
| 6 | Other `797` chunks unchanged (incl. synthetic Art. `238`) | **PASS** | `EXACT_797_EQUAL_TO_GIT_HEAD: True`, `SYNTH_IDENTICAL: True COUNT: 1` |
| 7 | `chunk_stats.json` & `chunk_audit_report.md` accurate | **PASS** | Both report `801` total (`800` source-derived, `1` synthetic), `Appendix I: 16`, `max: 6276` chars, `zero_loss=505/505`, `0` leaks, `0` duplicates |
| 8 | Existing Article/Schedule/Appendix & audit checks pass | **PASS** | `505/505` Articles zero-text-loss, all `12` Schedules & `3` Appendices intact; all chunker & audit tests pass |
| 9 | BGE-M3 proxy token counts reproducible & labeled estimates | **PASS** | Reproduced locally via cached `models--BAAI--bge-m3/.../tokenizer.json`: children = `468`, `888`, `1052`, `174`; corpus total = `165,120`, max = `1,596` (Schedule I), `GT_1800: 0`, `GT_2048: 0` |
| 10 | Indexer offline dry-run validates `801` chunks & `17` batches | **PASS** | `V2VectorIndexer().dry_run(...)` -> `801` input, `801` unique, `800` source-derived, `1` synthetic, `17` batches, `[]` validation errors |
| 11 | No hidden regressions in Phase 2A eval or Phase 2B indexing | **PASS (with Low note L-2)** | In-memory BM25 eval keeps Slice A MRR = `0.893162`, Slice B MRR = `0.8500`, Slice C synth MRR = `1.0000`; see L-2 for minor lower-rank tie shifts |

### Measured Four Child Chunks (Independently Reproduced)

| `child_index` | Child ID | Title / Breadcrumb Suffix | Proxy Tokens (`BAAI/bge-m3` est.) | PDF Pages | Spans (`last_span_end` == `body_len`) |
|---|---|---|---:|---|---|
| `0` | `const_v2_ab8347cdd007e748085682ce` | `Agreement extracts — 16 May 1974` | `468` | `384–385` | `2` (`1676`) |
| `1` | `const_v2_1b3af71daf3c979e25624932` | `Protocol extracts — West Bengal` | `888` | `385–387` | `3` (`3012`) |
| `2` | `const_v2_fad39b894b1eadd449695c6e` | `Protocol extracts — Meghalaya and Assam` | `1,052` | `387–390` | `4` (`3301`) |
| `3` | `const_v2_2940c1456a8abe865a1933e1` | `Exchangeable enclaves list` | `174` | `390–390` | `1` (`421`) |

---

## 3. Severity-Ranked Findings

### Critical
*None.*

### High
*None.*

### Medium
*None.*

### Low

#### L-1. Phase 2C Design & Checklist Documents Contain Pre-Split `798`-Chunk / `16`-Batch Figures
- **Files:** [live_indexing_design.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_design.md), [live_indexing_approval_checklist.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md)
- **Evidence:** Both Phase 2C docs were authored during Phase 2C/2C.1 prior to Phase 2C.2's rebuild. As a result, their baseline tables and Gate 1/2/6/7 checklists still reference `798` chunks, `16` batches (`748` remaining after Gate 5), and list `const_v2_0d042a88bafa3438bd05eed7` as an unmitigated active blocker (`164,986` pre-split proxy tokens vs. `165,120` post-split across `801` chunks / `17` batches / `751` post-canary chunks).
- **Recommendation:** Refresh the baseline numbers and clear the `const_v2_0d042a88bafa3438bd05eed7` blocker note in those two Phase 2C documents prior to Gate 1 manual sign-off.

#### L-2. Saved Phase 2A BM25 Evaluation Reports Pre-Date the `801`-Chunk Split (`2` Minor Tie-Order Shifts on `Q052` / `Q057`)
- **Files:** [eval_results_detailed.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/retrieval_eval_v1_vs_v2/eval_results_detailed.json), [q59_relevance_baseline.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/fixtures/q59_relevance_baseline.json)
- **Evidence:** Running `BenchmarkRunner(v1_chunks=..., v2_chunks=cur_chunks).run(..., modes=("bm25",))` in-memory on the `801`-chunk corpus keeps aggregate metrics unchanged (`Slice A MRR = 0.893162`, `Slice B MRR = 0.8500`, `Slice C synthetic MRR = 1.0`) and `57 / 59` queries hit-for-hit identical, while BM25 IDF shifts from `798 -> 801` documents alter two lower-rank tied Slice B rankings (`Q052` ranks `3..6` reordered with `rank 1` unchanged; `Q057` rank `5` shifted to rank `6` with ranks `2..4` unchanged).
- **Recommendation:** Be aware that regenerating `eval_results_detailed.json` later will require updating `q59_relevance_baseline.json` accordingly (all current tests pass as-is).

#### L-3. Hash-Targeted Split Trigger (`OVERSIZED_APPENDIX_I_PARENT_ID`) Is Corpus-Specific by Design
- **File & lines:** [schedule_appendix_chunker.py:21](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/chunking/v2/schedule_appendix_chunker.py#L21), [schedule_appendix_chunker.py:633](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/chunking/v2/schedule_appendix_chunker.py#L633)
- **Evidence:** `chunk_appendices()` triggers `_split_appendix_i_part_iii_chunk()` when `candidate.id == "const_v2_0d042a88bafa3438bd05eed7"`. This cleanly guaranteed `EXACT_797_EQUAL_TO_GIT_HEAD: True` for Phase 2C.2, though any future change to Appendix I text or `corpus_version` would change `candidate.id`. (Note also `SourceSpan.char_start`/`char_end` are body-relative after the contextual `[Appendix I ...]` header line, consistent with existing Schedule/Appendix chunks.)

---

## 4. Discrepancies vs. Phase 2C.2 Report
- No discrepancies in numerical chunk counts (`801` = `800` + `1`), child IDs, exact text reconstruction (`8,413` chars), page/span offsets, `797` unaffected chunks (`EXACT_797_EQUAL_TO_GIT_HEAD`), proxy token measurements (`468`, `888`, `1,052`, `174`), or `17`-batch indexer dry-run.
- The Phase 2C.2 report did not surface **L-1** (pre-split `798`/`16` counts remaining in the Phase 2C design/checklist docs) or **L-2** (BM25 tie-order change on `Q052`/`Q057` if Phase 2A reports are ever re-run on `801` chunks).

---

## 5. Independent Regression Test Results & Verification
- Offline regression suite executed read-only (`pytest --noconftest tests/test_constitution_chunker_v2.py tests/test_audit_constitution.py tests/test_retrieval_evaluation_v2.py tests/test_v2_vector_indexer.py -v`): **`75 passed` (`0` failed, `0` skipped)**:
  - `tests/test_constitution_chunker_v2.py`: `19 passed`
  - `tests/test_audit_constitution.py`: `11 passed`
  - `tests/test_retrieval_evaluation_v2.py`: `8 passed`
  - `tests/test_v2_vector_indexer.py`: `37 passed`
- `git diff --check`: zero issues on Phase 2C.2/2B/Chunker v2 files.

---

## 6. Remaining Limitations
1. **Exact Gemini server-side token counts remain unmeasured offline:** Offline measurements use the cached `BAAI/bge-m3` SentencePiece tokenizer (`250,002` vocab) as a proxy estimate. While the largest remaining chunk (`Schedule I`, `const_v2_06548f868809b3968e9521e2` at `1,596` proxy tokens / `6,276` chars) and all four Appendix I children (`<= 1,052` proxy tokens) sit well under the `1,800` proxy margin and `2,048` Gemini limit, `google-genai==3.7.0` in Developer API mode does not allow `auto_truncate=False`, so exact Gemini token counts can only be confirmed via `count_tokens` or live execution once explicitly approved.
2. **Live indexing remains locked:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, CLI `--execute` explicitly refuses execution without live client wiring, and no Gemini API or ChromaDB connections occurred during this audit.

---

**Final Verdict:** **`APPROVED FOR LIVE INDEXING APPROVAL REVIEW`**
*(Approval for live-indexing review does **not** authorize live indexing execution.)*
