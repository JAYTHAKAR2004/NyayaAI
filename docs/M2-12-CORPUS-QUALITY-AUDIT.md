# NyayaAI — M2-12 Corpus Quality Audit

**Milestone:** M2-12 — Legal Corpus Governance & Expansion Preparation  
**Date:** 2027-01-01  
**Tool:** [validate_corpus_governance.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/validate_corpus_governance.py) (exit `0`, `valid: true`, `errors: []`).

## Summary Matrix

| Metric | `constitution_of_india_v2` | `bns_2023` |
| :--- | :--- | :--- |
| Corpus file | `reports/constitution_chunks_v2/chunks.jsonl` | `data/legal_corpus/bns/bns_chunks.jsonl` |
| File SHA-256 | `2a96f1ca41c060387468f43408e8a9c5c4850f77305c6d11cdf62f0448e34a58` | `523a4040a133a2ccb599c2d52e8c7a28b4cdbdcb575383ddbb821def18de628c` |
| Total chunks inspected | **`801`** | **`450`** |
| Synthetic chunks | `1` (Article `238`, flagged `is_synthetic=True`) | `0` |
| Distinct sections (`1–358`) | N/A | **`358` (`missing_sections_1_to_358: []`)** |
| Missing `section_number` rows | N/A | `0` |
| Duplicate or blank IDs | **`0`** | **`0`** |
| Normalized duplicate text groups | **`0`** | **`0`** |
| Empty content chunks | **`0`** | **`0`** |
| Missing metadata / SHA-256 | `0` missing metadata; **`1` missing `source_spans`** (`const_v2_a32e6ae2c2fe8aea7d7041cd`) | `0` missing `source_sha256`; `0` manifest SHA-256 mismatches |
| Cross-corpus ID/label leaks | **`0`** | **`0`** |
| Excluded `NOT_IN_FORCE` | N/A | `["106(2)"]` (`S.O. 850(E)`, `2024-02-23`) |
| Character length (min / mean / max) | `64` / `862.3` / `6,276` | `101` / `822.2` / `4,181` |
| Total chars / words | `690,697` / `115,627` | `369,976` / `64,482` |

## Raw PDF Artifacts Verified on Disk (`backend/data/legal_docs/`)
| File | Size (Bytes) | SHA-256 |
| :--- | ---: | :--- |
| `constitution.pdf` | `3,389,876` | `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608` |
| `bns_2023_official_gazette_original.pdf` | `1,382,923` | `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b` |
| `Bharatiya Nyaya Sanhita (BNS), 2023.pdf` *(browser copy preserved)* | `1,324,200` | `c9da896e7a16c481a46235789f74f545b7a9ed7f3a5c8049d0b1b9252c6731f4` |
| `Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf` *(deferred)* | `2,033,181` | `5e60e2afe30d0fe7eca4f8126301146b76c86a444e690581f81eb564843517fe` |

## Audit Findings & Notes
- **No suspicious chunks were deleted or rewritten.**
- **Finding 1 (Low/Review):** `const_v2_a32e6ae2c2fe8aea7d7041cd` (synthetic Article `238` placeholder) lacks `source_spans`; verify during human legal review that it remains flagged `is_synthetic=True`.
- **Finding 2 (Live Infrastructure Note):** Live ChromaDB (`127.0.0.1:18002`) was unreachable during this run because Docker Desktop is stopped; the `50` Constitution + `50` BNS canary counts remain **previously recorded values** (verified on `2026-12-30`–`2026-12-31`).
- **Finding 3 (Absent Corpora):** `ipc_1860` (`0` chunks, `source_missing`), `bsa_2023` (`0` chunks, `source_missing`), `bnss_2023` (`0` chunks extracted, `deferred`).
