# NyayaAI — Phase 9.3: BNS 2023 Offline BM25 Retrieval Report

| Field | Value |
|---|---|
| **Generated At (UTC)** | `2026-12-11T15:37:00Z` |
| **Corpus Source** | `backend/data/legal_corpus/bns/bns_chunks.jsonl` (`450` deterministic chunks, `358` sections, `20` chapters) |
| **Commencement Audit Source** | `backend/data/legal_sources/bns/bns_source_manifest.json` (`CG-DL-E-25122023-250883`, SHA-256 `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b`) |
| **Retrieval Mode** | Offline `BM25Okapi` + deterministic section/title/subsection/concept re-ranking & relevance gating |
| **Constitution Corpus Status** | Untouched (`801` chunks verified; zero shared chunks or retrieval mutations) |

---

## 1. Files Created and Modified

### Created
1. `backend/app/rag/retrieval/bns_retriever.py` — Independent offline `BNSRetriever`, typed dataclasses (`BNSRetrievalResult`, `BNSChunkHit`, `BNSCommencementRegistry`, `BNSExcludedProvision`), JSONL loader (`load_bns_chunks`), manifest commencement loader (`load_bns_commencement_registry`), query analyzer, multi-tier BM25 ranking engine, Section 106(2) commencement guard, and relevance abstention gate.
2. `backend/tests/test_bns_retriever.py` — Offline test suite (9 tests) covering exact section/subsection/title matching, murder/theft/robbery/dacoity/culpable-homicide/hit-and-run queries, Section 106(2) `not_in_force` safeguards, `status_unverified` fail-closed manifest checks, invalid-section & unrelated-query abstention, reproducibility, source metadata preservation, and malformed-corpus error handling.
3. `backend/reports/legal_corpus/bns_retrieval_report.md` — This report.

### Modified
1. `backend/app/rag/retrieval/__init__.py` — Added lazy `_EXPORT_MAP` entries for `BNSRetriever`, `BNSRetrievalResult`, `BNSChunkHit`, and `load_bns_chunks` without modifying any Constitution retrieval export.

---

## 2. Retrieval Architecture

`BNSRetriever` is strictly isolated from `ConstitutionV2Retriever` and performs zero external API, embedding, ChromaDB, or PostgreSQL calls:

1. **Corpus & Hash-Anchored Commencement Loading:**
   - Loads `450` BNS chunks from `bns_chunks.jsonl`, validates all required provenance fields (`chunk_id`, `section_number`, `content`, `act_name`, `act_number`, `chapter_number`, `chapter_title`, `source_file`, `source_page_start`, `source_sha256`), checks uniqueness, and sorts deterministically by section and chunk index.
   - Loads `bns_source_manifest.json` separately to build `BNSCommencementRegistry`. Legal commencement status is never inferred from section numbers alone: every hit must verify its `source_sha256` against the manifest's `original_official_binary.sha256` and valid Section range `1..358`. Otherwise `commencement_status` is set to `"status_unverified"`.
2. **Deterministic Tokenization & Query Understanding:**
   - Filters English stopwords and generic conversational boilerplate (`bns`, `section`, `explain`, `difference`, `concerns`, `status`, etc.) while preserving legal intent terms (`punishment`, `punished`, `definitions`, `means`) and separating substantive offence terms (`murder`, `theft`, `conspiracy`, `robbery`, `dacoity`, `culpable`, `homicide`) from structural modifiers.
   - Parses explicit section/subsection/clause references (`Section 103`, `Section 106(2)`, `Section 303(2)`, `Section 2(28)`, `Sections 309 and 310`, `u/s 61`, bare `"103"`) and applies deterministic legal synonyms grounded in statutory wording (e.g., `hit and run` -> `rash`, `negligent`, `driving`, `vehicle`, `escapes`, `reporting`; `self defense` -> `private`, `defence`).
3. **Ranked Hierarchy & Relevance Gate:**
   - **Priority tiers:** (1) Exact requested section & subsection/clause, (2) exact section title, (3) direct title concept overlap + punishment/definition subsection preference (e.g., `303(2)` for `"punishment for theft"`), (4) lexical BM25 overlap over substantive terms.
   - **Whole-section vs multi-section selection:** Single-section lookups (e.g., `"What does Section 2 define?"`) preserve sequential document order (`chunk_index` `0..4`); multi-topic/comparative queries select the highest-scoring chunk per distinct matching section first so paired offences (e.g., `309 Robbery` and `310 Dacoity`) both appear at top ranks.
   - **Honest Abstention:** Missing BNS section requests (`Section 999`, `Section 24A`, `Section 0`), unrelated non-legal queries, Constitution/tax-only queries, and weak below-threshold matches abstain cleanly with `has_sufficient_context = False`, `results = []`, `primary_section = None`, `relevance_score = 0.0`, and `retrieval_method = "bns_offline_bm25_abstained"`.

---

## 3. Section 106(2) Status Handling

Per Phase 9.1 audit (`S.O. 850(E)`, dated `2024-02-23`; general commencement `2024-07-01`), Section `106(2)` (rash and negligent driving causing death and escaping without reporting) is enacted Gazette text (`page 34`) that remains **NOT IN FORCE** as of `2026-12-11`. Because Phase 9.2 stores Section 106 as a single `section_full` chunk (`bns_2023_s106_c00_0eb0b03de9b98f43`) containing both `(1)` and `(2)`:

- Querying `"Explain Section 106(2) and its commencement status."` or `"hit and run driving without reporting"` sets `commencement_status = "not_in_force"` on both `BNSChunkHit` and `BNSRetrievalResult`, includes `excluded_subsections = ["106(2)"]`, and attaches an explicit warning citing MHA Notification `S.O. 850(E)`.
- Querying `"Explain Section 106(1)."` sets `commencement_status = "in_force"` strictly for `(1)` while still retaining `excluded_subsections = ["106(2)"]` and emitting a mandatory warning that co-located Section `106(2)` in the same chunk is **NOT IN FORCE**.
- Tampered `source_sha256` chunks or missing/unverified manifests fail closed with `commencement_status = "status_unverified"`.

---

## 4. Verified Query Examples & Rankings

Observed directly against the 450-chunk BNS corpus (`top_k=5`):

| Query | Sufficient Context | Primary Section | Related Sections | Top Hit(s) & Score | Commencement Status |
|---|---:|---|---|---|---|
| `"What is the punishment for murder under BNS?"` | `True` | `103` | `101, 109, 104, 105` | `#1` `103` (*Punishment for murder.*, `148.76448`, `exact_title`), `#2` `101` (*Murder.*, `103.475651`) | `in_force` |
| `"Explain Section 103."` | `True` | `103` | `[]` | `#1` `103` (*Punishment for murder.*, `207.518676`, `exact_section`) | `in_force` |
| `"What does Section 2 define?"` | `True` | `2` | `[]` | `#1–#5` `bns_2023_s002_c00..c04` sequential (`chunk_index` `0..4`, scores `220.0..218.0`) | `in_force` |
| `"What is public servant under Section 2?"` | `True` | `2` | `[]` | `#1` `2(28)` (`bns_2023_s002_c07`, `217.701229`), `#2` `2(28)` (`bns_2023_s002_c06`, `217.166112`) | `in_force` |
| `"Explain criminal conspiracy."` | `True` | `61` | `148, 49, 54, 46` | `#1` `61` (*Criminal conspiracy.*, `131.031057`, `exact_title`), `#2` `148` (`46.055722`) | `in_force` |
| `"What is the punishment for theft?"` | `True` | `303` | `328, 306, 134, 307` | `#1` `303(2)` (*Theft.* punishment, `133.189538`, `exact_title`), `#2` `328` (`84.587211`) | `in_force` |
| `"Explain the difference between robbery and dacoity."` | `True` | `310` | `309, 312, 311, 254` | `#1` `310` (*Dacoity.*, `87.784003`, `exact_title`), `#2` `309` (*Robbery.*, `81.353731`, `exact_title`) | `in_force` |
| `"Which BNS section concerns culpable homicide?"` | `True` | `100` | `102, 92, 110, 105` | `#1` `100` (*Culpable homicide.*, `138.559936`, `exact_title`), `#2` `102` (`76.04583`) | `in_force` |
| `"Explain Section 106(2) and its commencement status."` | `True` | `106` | `[]` | `#1` `106` (*Causing death by negligence.*, `296.26173`, `exact_section_subsection`) | `not_in_force` |
| `"hit and run driving without reporting"` | `True` | `106` | `281, 282, 286, 291` | `#1` `106` (*Causing death by negligence.*, `80.616812`), `#2` `281` (*Rash driving...*, `74.467643`) | `not_in_force` |
| `"What is Section 24A?"` / `"Explain Section 999."` | `False` | `None` | `[]` | Abstained (`requested_section_not_found`, `0.0`) | `status_unverified` |
| `"How to bake chocolate chip cookies?"` / `"Explain Article 21 of the Constitution"` | `False` | `None` | `[]` | Abstained (`insufficient_bns_relevance`, `0.0`) | `status_unverified` |

---

## 5. Offline Test Results

Executed inside `backend/.venv` with `OPENBLAS_NUM_THREADS=1` (Windows sandbox OpenBLAS virtual-memory workaround when loading `numpy` via `rank_bm25`):

- **BNS & Constitution RAG suites (`test_bns_retriever.py`, `test_bns_chunker.py`, `test_constitution_chunker_v2.py`, `test_audit_constitution.py`, `test_retrieval_evaluation_v2.py`, `test_rag_integration.py`):** **79 passed** in `26.81s` (`9/9` in `test_bns_retriever.py`).
- **Constitution V2 Indexer & Safety Gate suite (`test_v2_vector_indexer.py`):** **82 passed** in `33.18s`.
- **Combined offline verification count:** **161 passed, 0 failed**.

---

## 6. Known Limitations & Evaluation Caveat

1. **Automated Unit Tests vs. Benchmark Evaluation:** Passing all 9 unit/integration tests in `test_bns_retriever.py` verifies correctness on targeted legal queries and edge cases, **not** production-wide recall/MRR evaluation across a large adjudicated criminal-law query benchmark. A dedicated multi-query BNS IR evaluation dataset (with advocate/legal ground-truth judgments and dense hybrid benchmarks) has not yet been constructed.
2. **Enacted Original Text Baseline:** The corpus indexes the original enacted Gazette text (`CG-DL-E-25122023-250883`) as verified on `2026-12-11` (`S.O. 850(E)` excluding Section 106(2)); future enacted central amendments or state-level Presidential-assented modifications would require manifest and corpus updates before treating new sections as operative law.
3. **Lexical BM25 Boundaries:** Queries phrased purely with colloquial metaphors lacking any statutory term or covered synonym (or cross-statute procedural questions requiring BNSS/BSA, which are not yet indexed) will either abstain cleanly or require downstream RAG/API routing rather than cross-corpus guessing.
4. **Shared `section_full` Packing of Section 106:** Because Section 106(1) and Section 106(2) occupy a single `section_full` chunk in Phase 9.2, downstream prompt generation must continue reading `excluded_subsections` and `warnings` even when answering Section 106(1) questions.

---

## 7. Safety Restrictions & Git State Confirmation

- **External APIs, Embeddings, ChromaDB & PostgreSQL:** Zero Gemini/LLM calls, zero embeddings generated, zero ChromaDB reads/writes/collection edits, zero PostgreSQL queries or migrations.
- **Execution Locks:** Both `PHASE_2B_LIVE_EXECUTION_ENABLED` (`backend/app/rag/indexing/v2_vector_indexer.py#L48`) and `CLI_LIVE_CLIENT_WIRING_ENABLED` (`backend/scripts/index_constitution_v2.py#L57`) remain `False`.
- **Protected Corpora & Source Artifacts:** Constitution `801`-chunk corpus, BNSS source PDF, backups, Phase 9.1 `bns_source_manifest.json`, and `.env`/`.env.local` remain completely untouched.
- **Git Status:** No commits, pushes, or staging performed; `git diff --check` exited with code `0`; modified `backend/app/rag/retrieval/__init__.py` and created untracked `backend/app/rag/retrieval/bns_retriever.py`, `backend/tests/test_bns_retriever.py`, and `backend/reports/legal_corpus/bns_retrieval_report.md`.
