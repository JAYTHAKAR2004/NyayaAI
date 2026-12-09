# NyayaAI — Phase 8: Legal Retrieval Precision and Relevance Audit Report

| Field | Value |
|---|---|
| **Branch** | `feature/constitution-audit-v2` |
| **Scope** | Constitution v2 lexical precision, legal relevance gate, statutory abstention, and regression scenarios A–E |
| **Live Indexing Locks** | `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False` |
| **External API / ChromaDB Operations** | None (0 embedding calls, 0 live Gemini calls, 0 ChromaDB writes) |

---

## 1. Root-Cause Diagnosis

Offline diagnostic runs against the 801-chunk `ConstitutionV2Retriever` corpus revealed why non-constitutional criminal-procedure and everyday property queries returned irrelevant provisions:

1. **Unfiltered Stopwords & Generic Legal Boilerplate in Runtime BM25:**
   `BM25Retriever.tokenize()` extracted raw `\w+` tokens without removing English function words (`without`, `to`, `but`, `or`) or downweighting high-frequency boilerplate (`law`, `protect`, `service`, `authority`, `officer`, `house`, `order`).
   - Ceremonial oath provisions (**Article 60**, **Article 159**, **Third Schedule**) contain phrases such as *"preserve, protect and defend the Constitution and the law"*, *"service and well-being of the people"*, and *"House of the People"* / *"without fear or favour"*.
   - **Appendix I** (enclaves) and **Seventh Schedule** entries (List I / List II) contain broad administrative terms (`police`, `court`, `public order`) that outscored substantive fundamental-rights provisions on long narrative queries.
2. **Absent Out-of-Corpus Statutory Terms:**
   Exact corpus term checks confirmed **0 occurrences** of `fir`, `theft`, `bnss`, `crpc`, and `demolish` in the 801-chunk Constitution corpus, while `magistrate` appeared only in **Article 22** (arrested/detained person rights) and **Article 236** (District Judge definitions), and `police` appeared only in **Article 312** / **Schedules VI–VII** / **Appendix I**.
3. **Lack of a Legal Relevance Gate & Statutory Abstention Path:**
   Any positive BM25 score returned up to `k` hits unconditionally, and `LegalRAGService.answer_question()` treated any non-empty hit list as `has_sufficient_context = True`.

---

## 2. Implemented Changes

### Retrieval Precision & Relevance Gate (`backend/app/rag/retrieval/constitution_v2_retriever.py`)
- Preserved the legacy `BM25Retriever` class untouched (protecting historical Phase 2A benchmark behavior) and introduced `_ConstitutionPrecisionBM25` for runtime Constitution v2 retrieval, removing English stopwords (`_ENGLISH_STOPWORDS`) and indexing chunk content alongside title metadata (`article_title`, `part_title`, `schedule_title`).
- Added `_build_precision_query()` in `ConstitutionV2Retriever` to separate specific legal content terms from generic legal boilerplate (`_GENERIC_LEGAL_BOILERPLATE`) and align everyday property-demolition/eviction concepts (`demolish`, `house`, `compensation`, `without notice`) with the constitutional vocabulary of **Article 300A**, **Article 14**, and **Article 21**.
- Added `_evaluate_candidate_relevance()` as an explicit relevance gate inside `ConstitutionV2Retriever._run_bm25()`:
  - **Oath & Third Schedule Guard:** Rejects oath provisions (`Articles 60, 69, 99, 124, 148, 159, 188, 219` and `Third Schedule`) unless the user asks about oaths/affirmations or explicitly cites those provisions.
  - **Appendix & Procedural Schedule Guard:** Rejects `Appendix I–III`, `Schedules V–VIII`, `Articles 312, 236`, and `Part XVII` official-language articles (`343–351, 394A`) unless relevant query topics or explicit article numbers match.
  - **Statutory Criminal-Procedure Specificity Check:** Detects out-of-corpus statutory terms (`detect_missing_statutory_scope()` covering `BNSS`, `BNS`, `CrPC`, `IPC`, `FIR`, `theft`, senior police escalation, approaching a Magistrate) and rejects single-word procedural hits (such as `Article 22` on `"magistrate"` or `Article 312` on `"police"`) that do not address FIR refusal.
- Extended `RetrievalResult` (with default-initialized fields) to carry `low_relevance_candidates`, `relevance_gate_reason`, and `missing_statutory_domains`, distinguishing excluded low-relevance candidates from verified primary sources (`is_relevant_primary` / `relevance_tier`).

### Abstention & Grounding Safeguards (`backend/app/services/rag_service.py`)
- Added `_build_insufficient_context_answer()` to handle zero-hit and post-gate empty retrievals without invoking the LLM, clearly stating which statutory/procedural questions (`BNSS`/`CrPC` FIR registration rules, `BNS`/`IPC` offences, senior police escalation, Magistrate complaint procedures) cannot be answered from the Constitution-only corpus and never inventing sections or presenting oath provisions as remedies.
- Updated `_build_retrieval_metadata()`, `_select_focused_hits()`, and `_extract_relevant_articles()` to exclude `is_relevant_primary == False` candidates from `relevant_articles` and LLM prompt context, preserve `concept_match` multi-article provisions (such as `300A`, `14`, and `21` for demolition queries), and expose `primary_relevant_count`, `gated_out_candidate_count`, `low_relevance_candidates`, and `missing_statutory_domains` in `retrieval_metadata`.
- Updated `_RAG_SYSTEM_PROMPT` and `_STRUCTURED_CONSTITUTION_SYSTEM_PROMPT` with explicit prohibitions against inventing `BNSS`/`BNS`/`CrPC`/`IPC` sections or presenting constitutional oaths as legal remedies.

---

## 3. Regression Tests & Verification Results

### Scenarios A–E Coverage
- **`backend/tests/test_rag_integration.py`** (`test_phase8_retrieval_precision_gate_and_scenarios_a_to_e`)
  - **Scenario A (Police refuse FIR / BNSS / Magistrate escalation + short oath-bait variant):** Verified `has_sufficient_context is False`, `citations == []`, `relevant_articles == []`, `verbatim_excerpts == []`, `0` LLM calls, Articles `60`/`159`/Third Schedule excluded, `gated_out_candidate_count >= 1`, and honest `BNSS` / statutory abstention messaging.
  - **Scenario B (Municipal house demolition without notice or compensation):** Verified `has_sufficient_context is True` with both property (`300A`) and equality (`14`) provisions in `relevant_articles` and zero oath/Third Schedule leakage.
  - **Scenario C (Explicit Article 21 in simple language):** Verified `21` preserved in `relevant_articles` and unrelated language/oath articles (`60, 159, 343–349, 394A`) excluded.
  - **Scenario D (Explicit Article 300A):** Verified `300A` ranked first and preserved.
  - **Scenario E (Presidential oath under Article 60):** Verified `60` retrieved at rank 1 when explicitly requested.
- **`backend/tests/test_constitution_api.py`** (`test_constitution_api_fir_abstention_and_demolition_and_article60_precision`)
  - Verified Scenarios A, B, and E end-to-end through `POST /api/v1/constitution/ask`.

### Command Results
- `Set-Location backend; .\.venv\Scripts\pytest.exe tests -q`: **178 passed** (`0` failed, `0` skipped, `75.24s`).
- `git diff --check`: **PASS** (exit code `0`).
- `git diff --exit-code` on indexing scripts, indexer locks, embeddings, and backups: Verified unchanged.
- Execution locks confirmed `False`: `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`), `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`).
