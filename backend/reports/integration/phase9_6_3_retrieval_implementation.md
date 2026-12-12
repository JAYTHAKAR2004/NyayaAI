# NyayaAI — Phase 9.6.3: Section-Aware Retrieval & Legal Relevance Implementation Report

| Field | Value |
|---|---|
| **Branch Baseline** | `feature/bns-corpus-v1` (`132e7a7`) |
| **Audit Reference** | `backend/reports/integration/phase9_6_3_retrieval_audit.md` |
| **Corpus Tested** | `backend/data/legal_corpus/bns/bns_chunks.jsonl` (`450` chunks, `358` sections — unmodified) |
| **Offline Verification** | **86 passed, 0 failed** (`pytest`, `17.15s`; `20/20` scenarios passed; zero live Gemini calls) |
| **Execution Locks** | `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False` |

---

## 1. Files Created and Modified

### Modified
1. `backend/app/rag/retrieval/bns_retriever.py`
   - **Step 1 — Query Intent & Token Hygiene:**
     - Normalized possessives (`'s` / `’s` -> stripped before alphanumeric tokenization) and ignored single-character non-clause alphabetic tokens during query boilerplate stripping.
     - Added explicit query-intent detection in `_AnalyzedBNSQuery`: `wants_ingredients`, `wants_exact_text`, `wants_illustrations`, and `is_comparative` alongside `wants_punishment` and `wants_definition`.
     - Expanded `_GENERIC_BNS_QUERY_BOILERPLATE` for request directives (`retrieve`, `exact`, `statutory`, `text`, `cite`, `relevant`, `essential`, `ingredients`, `elements`, `explanation`, `explanations`, etc.) and added `_GENERIC_ENTITY_TITLE_WORDS` (`person`, `causing`, `owner`, `loss`, `damage`, `man`, `woman`, etc.) so generic entity nouns alone never trigger `title_partial_match`.
     - Added guarded statutory synonyms (`trespass`, `demolish`, `intimidation`, `threatens`, `rumours`, `house-breaking`) plus threat-context detection (`threatens to kill` -> `threatens`/`intimidation` without false homicide expansion) and homonym/unmentioned-offence guards (preventing `Section 353` `"public mischief"` from polluting property mischief and preventing `Section 305` `"Theft in a dwelling house"` from leading pure house-trespass queries).
   - **Step 2 — Section-Aware Primary Assembly (`_assemble_primary_section_chunks`):**
     - Replaced one-chunk-per-section Pass-1 exhaustion on non-comparative natural-language queries with complete primary-section assembly in statutory `chunk_index` order.
     - Co-retrieves opening definition/ingredient chunks (`c00`), continuations/punishments (`c02`), and adds `illustration_block` (`c01`) only when `wants_exact_text` or `wants_illustrations` applies (or when it is the primary hit), avoiding unnecessary illustrations on general queries and capping automatic expansion cleanly.
     - Preserves subsection-first ordering (`303(2)`) for punishment-specific queries without ingredients/exact-text intent, and preserves distinct multi-section top ranks (`309`, `310`) for `is_comparative` queries.
   - **Step 3 — Dual-Threshold Secondary Filtering (`_passes_secondary_relevance_gate`):**
     - Suppresses unrequested `related_sections` backfill on single explicit section lookups (`len(explicit_section_numbers) == 1`, e.g., Section `106(2)` and Section `329`).
     - Filters candidate secondary sections using BM25 floor (`>= 4.5` base, `>= 11.0–15.0` for unrequested partial/multi-offence hits), relative score ratio (`0.38–0.65` depending on comparative/tier/concept strength), and non-generic title/concept overlap.
2. `backend/app/schemas/bns.py`
   - Removed duplicate schema definitions (`BNSSearchResponse`, `BNSSubsectionCommencementInfo`, `BNSSectionDetailResponse`) while preserving all field names.
   - Added `primary_citations: list[BNSCitation]` and `related_citations: list[BNSCitation]` on `BNSRAGResponse` alongside `citations`, `primary_section`, and `related_sections` for backward compatibility.
3. `backend/app/services/bns_rag_service.py`
   - Populates separate `primary_citations` and `related_citations` on `BNSRAGResponse`.
   - Formats `user_prompt` with explicit `=== PRIMARY STATUTORY PROVISION ===` and `=== SECONDARY / RELATED PROVISIONS ===` sections, instructing the LLM not to treat related provisions as equally applicable unless facts attract them.
   - Updated low-relevance abstention text (`_build_bns_abstention_answer`) to state that low retrieval relevance failed to match a provision rather than claiming no such BNS provision exists.
4. `backend/tests/test_bns_retriever.py`
   - Added `test_phase_9_6_3_section_aware_assembly_and_token_hygiene`.
5. `backend/tests/test_bns_rag_service.py`
   - Added `test_14_section_324_primary_assembly_and_primary_related_separation`.

### Created
6. `backend/tests/data/bns_eval_20_scenarios.json` — Deterministic 20-scenario offline evaluation dataset.
7. `backend/tests/test_bns_eval_20_scenarios.py` — Offline parameterized test harness evaluating all 20 scenarios across primary section, required chunks, retrieved chunks, forbidden sections, abstention behavior, and verbatim Gazette/SHA-256 provenance.
8. `backend/reports/integration/phase9_6_3_retrieval_implementation.md` — This report.

---

## 2. Before vs. After Comparison (Observed Offline Results)

### Reported Failure Cases (Before -> After)

| Case | Query / Topic | Before Phase 9.6.3 | After Phase 9.6.3 |
|---|---|---|---|
| **TC-1** (`S01`) | Boundary wall mischief (`ingredients + punishment + exact statutory text`) | `pri=324`, ONLY `c02` (`324(2)-(6)`); **`324(1)` (`c00`) & `c01` dropped**; `rel=['326', '354', '143', '353']` | `pri=324`, **`rel=[]`**, complete `[c00 (324(1)), c01, c02 (324(2)-(6))]`; `354`, `143`, `353`, `326` **100% excluded** |
| **Sec 106(2)** (`S15`) | `Section 106(2)` & hit-and-run liability (`top_k=5`) | `pri=106`, **`rel=['193', '8', '53']`** (`bm25 ~ 6.0` noise backfill) | `pri=106`, **`rel=[]`**, `[106 c00]`, `commencement_status='not_in_force'` |
| **Sec 329** (`S08`) | House-trespass residential dwelling without permission | `pri=305` (*Theft in a dwelling house*) risked outranking `329` due to `"house dwelling"` inflation | **`pri=329`**, **`rel=[]`**, `305` excluded |
| **Multi-Offence** (`S14`) | Neighbour trespasses, demolishes boundary wall, threatens to kill | Top 4 were unrelated `89`, `193`, `183`, `26` (`'s'`, `'causing'`, `'owner'`, `'loss'`) | Returns **`[330 c00, 330 c01, 324 c00, 351 c00]`**, covering house-trespass, mischief, and criminal intimidation with zero generic noise |

---

## 3. Twenty-Scenario Offline Evaluation Results (`top_k = 5`)

Measured directly via `backend/tests/test_bns_eval_20_scenarios.py` after final edits (**20/20 PASS**, **100% verbatim content & SHA-256 provenance preserved**):

| ID | Category | Primary | Related | Retrieved Chunk ID(s) | Status / Abstention | Provenance OK |
|---|---|---:|---|---|---|---|
| `S01` | Sec 324 Combined (TC-1) | `324` | `[]` | `s324_c00`, `s324_c01`, `s324_c02` | `in_force` | Yes |
| `S02` | Sec 324 Ingredients | `324` | `[]` | `s324_c00`, `s324_c02` | `in_force` | Yes |
| `S03` | Sec 324 Punishment | `324` | `[]` | `s324_c02`, `s324_c00` | `in_force` | Yes |
| `S04` | Sec 324 Illustrations | `324` | `[]` | `s324_c01`, `s324_c00`, `s324_c02` | `in_force` | Yes |
| `S05` | Sec 326 Fire/Explosive | `326` | `['324', '327']` | `s326_c00..c02`, `s324_c00`, `s327_c00` | `in_force` | Yes |
| `S06` | Sec 353 Public Mischief | `353` | `[]` | `s353_c00`, `s353_c01` | `in_force` | Yes |
| `S07` | Sec 329 Criminal Trespass | `329` | `['330']` | `s329_c00`, `s330_c00` | `in_force` | Yes |
| `S08` | Sec 329 House-Trespass | `329` | `[]` | `s329_c00` | `in_force` | Yes |
| `S09` | Sec 329 Exact Text | `329` | `[]` | `s329_c00` | `in_force` | Yes |
| `S10` | Night House-Breaking | `330` | `['334', '331']` | `s330_c00..c02`, `s334_c00`, `s331_c02` | `in_force` | Yes |
| `S11` | Sec 351 Intimidation | `351` | `[]` | `s351_c00` | `in_force` | Yes |
| `S12` | Sec 351 Death/Grievous Hurt | `351` | `['116', '114', '124', '122']` | `s351_c00`, `s116_c00`, `s114_c00`, `s124_c00`, `s122_c00` | `in_force` | Yes |
| `S13` | Sec 351(4) Anonymous | `351` | `[]` | `s351_c00` | `in_force` | Yes |
| `S14` | Multi-Offence (324+329/330+351) | `330` | `['324', '351']` | `s330_c00..c01`, `s324_c00`, `s351_c00` | `in_force` | Yes |
| `S15` | Sec 106(2) Guard | `106` | `[]` | `s106_c00` | `not_in_force` | Yes |
| `S16` | Comparative 309 vs 310 | `310` | `['309', '312', '311']` | `s310_c00`, `s309_c02`, `s312_c00`, `s311_c00`, `s309_c00` | `in_force` | Yes |
| `S17` | Negative Off-Corpus (BNSS/IPC) | `None` | `[]` | `[]` | `insufficient_bns_relevance` | Yes |
| `S18` | Negative Nonexistent Sec | `None` | `[]` | `[]` | `requested_section_not_found` | Yes |
| `S19` | Negative Non-Legal | `None` | `[]` | `[]` | `insufficient_bns_relevance` | Yes |
| `S20` | Ambiguous Low-Signal | `None` | `[]` | `[]` | `insufficient_bns_relevance` | Yes |

### Summary Metrics (20 Scenarios)
- **Primary section accuracy:** `20 / 20` (`100%`)
- **Required statutory chunk recall:** `100%` (including all 3 chunks of Section `324` in `S01` and `324(1)` in `S02`/`S03`)
- **Irrelevant forbidden-section leakage:** `0 / 20` (`0%`)
- **Correct abstention on negative/ambiguous cases (`S17`–`S20`):** `4 / 4` (`100%`, zero LLM calls)
- **Exact Gazette content & SHA-256 provenance intact:** `20 / 20` (`100%`)

---

## 4. Test Results (`pytest`, Post-Final-Edit)

Command run inside `backend/` (`OPENBLAS_NUM_THREADS=1`):

```text
pytest tests/test_bns_eval_20_scenarios.py tests/test_bns_retriever.py tests/test_bns_rag_service.py tests/test_bns_api.py tests/test_bns_chunker.py tests/test_constitution_api.py tests/test_complaint_api.py -v
```

- **Total:** **86 passed, 0 failed, 0 skipped** in `17.15s`:
  - `test_bns_eval_20_scenarios.py`: `20 passed`
  - `test_bns_retriever.py`: `10 passed`
  - `test_bns_rag_service.py`: `19 passed` (including parameterized cases)
  - `test_bns_api.py`: `10 passed`
  - `test_bns_chunker.py`: `9 passed`
  - `test_constitution_api.py`: `14 passed`
  - `test_complaint_api.py`: `4 passed`

---

## 5. Remaining Limitations & Safety Status

- **Offline / Mocked Scope:** RAG generation checks ran against deterministic mocked `LLMProvider` responses per Phase 9.6.3 safety constraints (zero live Gemini or embedding calls).
- **Lexical BM25 Boundaries:** Scenario-based queries using completely unmapped colloquial phrasing outside statutory vocabulary or synonyms may abstain cleanly as `insufficient_bns_relevance`; `S14` selects `330` (*House-trespass and house-breaking*, which includes wall traversal) alongside `324` and `351` under `top_k=5`.
- **Protected Infrastructure & Locks Verified:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`, `git diff --check` exited `0`, and `bns_chunks.jsonl`, Constitution RAG, ChromaDB, PostgreSQL, `.env`/`.env.local`, and Git commit/push state were not modified.
