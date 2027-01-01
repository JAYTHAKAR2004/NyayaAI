# NyayaAI — M2-14 Legal AI & Grounding Validation

**Status:** **OFFLINE VERIFIED — HUMAN LEGAL REVIEW & LIVE GEMINI EVAL PENDING**  
**Date:** 2027-01-01  
**Zero live Gemini calls or ChromaDB mutations were performed in M2-14.**

## 1. Corpus Governance & Legal Source Status

*(Verified on disk via M2-12 governance artifacts and `backend/scripts/validate_corpus_governance.py`)*

| Source ID | Status | Chunks | Temporal / Legal Notes |
| :--- | :--- | ---: | :--- |
| `constitution_of_india_v2` | Loaded (BM25 + 50-chunk Chroma canary) | `801` | Effective `1950-01-26`; `1` synthetic Article `238` chunk missing `source_spans`; `official_source_url` unverified |
| `bns_2023` | Loaded (BM25 + 50-chunk Chroma canary) | `450` | `358` distinct sections, `0` missing in `1–358`; effective `2024-07-01`; `s.106(2)` explicitly marked `NOT_IN_FORCE` |
| `bnss_2023` | Deferred (raw PDF on disk) | `0` | SHA-256 `5e60e2af...`; outside current milestone scope |
| `ipc_1860` | **`source_missing`** | `0` | Never fabricated; never substituted with BNS 2023; deterministic abstention (`0` LLM calls) |
| `bsa_2023` | **`source_missing`** | `0` | Not yet acquired or chunked |

## 2. Historical & Offline Evaluation Evidence

### M2-07 Real-Corpus BM25 Baseline (`backend/reports/m207_hybrid_rag_eval_results.json`)
- Dataset: `26` queries (`17` scorable IR, `5` abstention expected, `4` unavailable ground truth; `24 en`, `1 hi`, `1 gu`).
- Human review status: **`candidate_pending_human_review`**.
- **BM25-only metrics:**
  - `Recall@1`: `0.745098` · `Recall@5`: **`1.0`** · `Recall@10`: **`1.0`**
  - `Precision@1`: `0.941176` · `Precision@5`: `0.305882` · `Precision@10`: `0.152941`
  - `nDCG@1`: `0.901961` · `nDCG@5`: `0.942097` · `nDCG@10`: `0.942097`
  - `MRR`: **`0.970588`**
  - `Citation accuracy`: **`1.0`** · `Source attribution accuracy`: **`1.0`**
  - `Corpus contamination rate`: **`0.0`** · `Duplicate result rate`: **`0.0`**
  - `Abstention accuracy`: **`1.0`**
  - Latency: mean `31.231 ms`, p50 `31.0 ms`, p95 `78.0 ms`, max `78.0 ms`
- **Dense-only & Hybrid RRF live evaluation:** `unavailable` (only `50` Constitution + `50` BNS canary chunks indexed; remaining `1,151` chunks locked behind owner authorization).

### M2-13 Advanced Capabilities (`backend/reports/m213_advanced_eval_results.json`)
- Offline deterministic tier:
  - Multilingual detection (`en`, `hi`, `gu`, `mixed`): **`4/4` (`1.0`)**
  - Contextual follow-up resolution & ambiguous clarification: **`4/4` (`1.0`)**
  - IPC missing-source abstention: **`true`**
- Mocked LLM tier: covered by `pytest` (`test_m213_advanced_legal_ai.py`).
- Live Gemini provider tier: **`NOT_RUN`** (not authorized).

## 3. Mandatory Legal Safety Controls Verified

- Non-advocate preliminary-information disclaimer enforced in orchestrator & UI banners.
- Emergency `112` detection remains rule-based and independent of LLM calls.
- IPC 1860 vs BNS 2023 temporal separation preserved; no silent substitution.
- Untrusted source/history XML-style framing protects against prompt injection.
- Remaining legal gates before production: qualified advocate review of candidate ground-truth answers, official source URL/CA verification, and explicit owner billing authorization for full `1,151`-chunk vector indexing.
