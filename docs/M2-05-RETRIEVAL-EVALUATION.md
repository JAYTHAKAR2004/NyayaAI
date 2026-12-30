# M2-05 Retrieval Evaluation & Human Governance (Updated M2-05.2)

## 1. Candidate Multilingual Dataset Governance Audit (**PASS Governance / PENDING Human Sign-Off**)
- Dataset: [m205_multilingual_eval_candidates.json](../backend/data/evaluation/m205_multilingual_eval_candidates.json) (`9` queries: `en=7`, `hi=1`, `gu=1`)
- Review checklist: [M205_HUMAN_REVIEW_CHECKLIST.md](../backend/data/evaluation/M205_HUMAN_REVIEW_CHECKLIST.md)
- **Automated M2-05.2 governance verification:**
  - `EVAL_COUNT=9` (`{'en': 7, 'hi': 1, 'gu': 1}`)
  - `EVAL_DATASET_STATUS=candidate_pending_human_review`
  - `EVAL_UNIQUE_IDS=True`, `EVAL_UNIQUE_QUERIES=True`
  - `EVAL_ALL_HAVE_STATUS=True`, `EVAL_NONE_APPROVED=True` (zero auto-approved queries)
  - `EVAL_ALL_TRACEABLE=True` (`constitution.pdf`, `bns_2023_official_gazette_original.pdf`, and `M205-Q09` explicitly labeled `SOURCE_NOT_AVAILABLE`)
  - `EVAL_CHECKLIST_MISSING_IDS=[]` (all 9 IDs present in checklist)
  - `EVAL_CHECKLIST_HAS_SIGNOFF=True` (`Reviewer Approval` column + explicit `Reviewer Sign-Off` block)
- **Caveat:** `backend/data/` is gitignored (`.gitignore:34:/backend/data/`), so both files exist locally on disk and are excluded from Git tracking.
- **Owner status:** **`candidate_pending_human_review`** — NOT authoritative legal ground truth until explicitly signed off by a qualified legal reviewer.

## 2. Offline BM25 Results (8 In-Corpus Queries + 1 IPC Guard Query)
- **`7/8` Hit@1 (`87.5%`), `7/8` Hit@5 (`87.5%`)** (`0–16 ms`):
  - `M205-Q01` (`en`, Art `21`): Hit@1 **PASS**
  - `M205-Q02` (`en`, Art `14`): Hit@1 **PASS**
  - `M205-Q03` (`en`, Art `32` paraphrase): **FAIL** under BM25-only (`["138","135","131","131A","140"]`)
  - `M205-Q04` (`en`, BNS `103`): Hit@1 **PASS**
  - `M205-Q05` (`en`, BNS `106(2)`): Hit@1 **PASS**
  - `M205-Q06` (`en`, BNS `303`): Hit@1 **PASS**
  - `M205-Q07` (`hi`, `अनुच्छेद २१`): Hit@1 **PASS**
  - `M205-Q08` (`gu`, `અનુચ્છેદ ૩૨`): Hit@1 **PASS**
  - `M205-Q09` (`en`, IPC `302`): `top5=[]`, `has_temp_warn=true` (**PASS** abstention)

## 3. Live Gemini `gemini-embedding-001` (3072-dim) + ChromaDB 1.5.9 Hybrid RRF Proof
Isolated 4-chunk Constitution v2 proof (Articles `14`, `21`, `32`, `138` — connectivity & ranking verification only, **NOT** full 801-chunk benchmark):

| Query | Mode | Top Ranked Results (`provision`, `channels`, `rrf`) | Vector Latency |
| :--- | :--- | :--- | :--- |
| `What does Article 21 protect?` | `hybrid` | `('21', ['bm25','vector'], 0.02889)` #1 | `515.0 ms` |
| `Constitutional remedies writ jurisdiction Supreme Court` (`M205-Q03`) | `hybrid` | `('138', ['bm25','vector'], 0.03252)` #1, **`('32', ['bm25','vector'], 0.03048)` #2** | `610.0 ms` |
| `अनुच्छेद २१ जीवन और व्यक्तिगत स्वतंत्रता` | `hybrid` | `('21', ['bm25','vector'], 0.02889)` #1 | `469.0 ms` |
| `અનુચ્છેદ ૩૨ બંધારણીય ઉપચાર` | `hybrid` | `('32', ['bm25','vector'], 0.02889)` #1 | `515.0 ms` |

## 4. Defect Found & Fixed During Live Hybrid Testing
- **Defect:** `Section 302 IPC punishment` returned `4` Constitution vector hits when the Constitution-only ChromaDB adapter was enabled (`GEMINI_IPC_GUARD hybrid candidates=4 temp_warn=True`).
- **Fix:** Added explicit `doc_type_filter in ("ipc","bns","statute")` and `processed.law_framework == "ipc" and not include_related_frameworks` guards inside `UnifiedHybridRAGEngine._run_vector()` ([unified_hybrid_engine.py](../backend/app/rag/retrieval/unified_hybrid_engine.py)) plus regression test in [test_m205_hybrid_rag.py](../backend/tests/test_m205_hybrid_rag.py).
