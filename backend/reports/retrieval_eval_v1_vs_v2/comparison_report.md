# NyayaAI Retrieval Evaluation Report — v1 vs. Constitution Chunker v2

- **Evaluation Scope:** `stage2_phase_2a_offline`
- **Modes Evaluated:** `bm25`
- **Queries Total:** 60 (Slice A Comparable: 39 source-derived | Slice B v2-Only: 20 | Slice C Synthetic/Omitted Provision Handling: 1)

> [!IMPORTANT]
> **Fair Evaluation Rule:** Slice B covers PDF pages 225–402 (`82` Articles, `12` Schedules, `3` Appendices) 
> that are **not indexed** in the truncated v1 corpus (v1 stops at page 224). Slice B therefore reports 
> **v1 as `N/A (not indexed in v1)`** and **never assigns v1 a zero retrieval score**.

---

## 1. Corpus Coverage Summary (Reported Separately from Retrieval Metrics)

| Metric | v1 (`rag_corpus.jsonl`) | v2 (`chunks.jsonl`) |
| :--- | ---: | ---: |
| Total Indexed Chunks | 800 | 798 |
| Source-Derived Body Chunks | 731 | 797 |
| Front-Matter / TOC Chunks (pp. 1–31) | 69 | 0 |
| Synthetic Explanatory Records (Art. 238) | 0 | 1 |
| PDF Page Coverage | pp. 1–224 | pp. 32–402 (+ Art. 238 notice) |
| Source-Level Benchmark Targets Covered | 40 / 60 (66.67%) | 59 / 60 (98.33%) |
| Synthetic Targets Covered (Art. 238 record) | N/A (no synthetic record in v1) | 1 / 1 |

## 2. Mode `bm25` — Slice A: Comparable Retrieval (`overlap_pp32_224`)

### 2A. Comparable Slice A — v2 Index Excluding Synthetic Record (39 Source-Derived Queries)

- **Win / Loss / Tie (v2 vs. v1):** 14 wins / 6 losses / 19 ties

| Metric | v1 | v2 (excl. synthetic) | Delta (v2 - v1) |
| :--- | ---: | ---: | ---: |
| MRR@10 | 0.7756 | 0.8932 | +0.1175 |
| Precision@1 | 0.6154 | 0.8205 | +0.2051 |
| Recall@1 (deduped) | 0.6154 | 0.8205 | +0.2051 |
| Exact Article Hit@1 | 0.6053 | 0.8158 | +0.2105 |
| Precision@3 | 0.3846 | 0.4530 | +0.0684 |
| Recall@3 (deduped) | 0.9487 | 0.9744 | +0.0256 |
| Exact Article Hit@3 | 0.9474 | 0.9737 | +0.0263 |
| Precision@5 | 0.2564 | 0.2872 | +0.0308 |
| Recall@5 (deduped) | 0.9744 | 0.9744 | 0.0000 |
| Exact Article Hit@5 | 0.9737 | 0.9737 | 0.0000 |
| Precision@10 | 0.1410 | 0.1538 | +0.0128 |
| Recall@10 (deduped) | 0.9744 | 0.9744 | 0.0000 |
| Exact Article Hit@10 | 0.9737 | 0.9737 | 0.0000 |
| Multi-Page Coverage@5 | 0.6111 | 0.9778 | +0.3667 |
| Front-Matter / TOC Leak@10 | 0.1564 | 0.0000 | -0.1564 |
| Running-Header Leak@10 | 0.0718 | 0.0000 | -0.0718 |
| Raw-Footnote Leak@10 | 0.0410 | 0.0000 | -0.0410 |

### 2B. Comparable Slice A — v2 Index Including Synthetic Record as Potential Distractor (39 Queries)

| Metric | v1 | v2 (incl. synthetic) | Delta (v2 - v1) |
| :--- | ---: | ---: | ---: |
| MRR@10 | 0.7756 | 0.8932 | +0.1175 |
| Precision@5 | 0.2564 | 0.2872 | +0.0308 |
| Recall@5 | 0.9744 | 0.9744 | 0.0000 |
| Exact Article Hit@5 | 0.9737 | 0.9737 | 0.0000 |

## 3. Mode `bm25` — Slice B: v2-Only Retrieval & Coverage (`v2_only_pp225_402`, 20 Queries)

*PDF pages 225-402 are not indexed in v1 (truncated corpus stops at page 224). Reported as unavailable (None), never assigned 0.*

| Metric | v1 (Not Indexed) | v2 | Delta |
| :--- | ---: | ---: | ---: |
| MRR@10 | N/A | 0.8500 | N/A |
| Precision@1 | N/A | 0.7500 | N/A |
| Recall@1 | N/A | 0.7500 | N/A |
| Precision@5 | N/A | 0.5700 | N/A |
| Recall@5 | N/A | 0.9500 | N/A |
| Exact Article Hit@5 | N/A | 1.0000 | N/A |
| Recall@10 | N/A | 0.9500 | N/A |

### Category Breakdown (Slice A Comparable — Excluding Synthetic, `bm25`)

| Category | Queries | v1 MRR@10 | v2 MRR@10 | Delta | v1 R@5 | v2 R@5 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| clause_proviso | 3 | 0.7778 | 1.0000 | +0.2222 | 1.0000 | 1.0000 |
| conceptual | 12 | 0.7500 | 0.7361 | -0.0139 | 0.9167 | 0.9167 |
| direct_citation | 10 | 0.8500 | 0.9500 | +0.1000 | 1.0000 | 1.0000 |
| multi_page_article | 8 | 0.8542 | 0.9375 | +0.0833 | 1.0000 | 1.0000 |
| omitted_inserted | 6 | 0.5972 | 1.0000 | +0.4028 | 1.0000 | 1.0000 |

### Top v2 Wins vs. Regressions on Slice A (`bm25`)

| Query ID | Category | v1 MRR | v2 MRR | MRR Delta | v1 R@5 | v2 R@5 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| Q037 | omitted_inserted | 0.2500 | 1.0000 | +0.7500 | 1.0000 | 1.0000 |
| Q027 | multi_page_article | 0.3333 | 1.0000 | +0.6667 | 1.0000 | 1.0000 |
| Q033 | clause_proviso | 0.3333 | 1.0000 | +0.6667 | 1.0000 | 1.0000 |
| Q038 | omitted_inserted | 0.3333 | 1.0000 | +0.6667 | 1.0000 | 1.0000 |
| Q013 | conceptual | 0.5000 | 1.0000 | +0.5000 | 1.0000 | 1.0000 |
| Q026 | multi_page_article | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 |
| Q029 | multi_page_article | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 |
| Q019 | conceptual | 1.0000 | 0.5000 | -0.5000 | 1.0000 | 1.0000 |
| Q028 | multi_page_article | 1.0000 | 0.5000 | -0.5000 | 1.0000 | 1.0000 |
| Q020 | conceptual | 1.0000 | 0.3333 | -0.6667 | 1.0000 | 1.0000 |

## 4. Mode `bm25` — Slice C: Synthetic / Omitted Provision Handling (1 query: Q040)

> [!NOTE]
> Two independent targets, never merged into one metric: (1) source-level part_omission_notice (PDF p.142, comparable with v1; no Article target so Exact Article Hit is N/A); (2) exact synthetic Article 238 record (v2 only).
> The two tracks below are **not** combined into a single metric and are **not** > included in Slice A or Slice B aggregates.

### 4A. Source-Level Part VII Omission Notice (PDF p.142) — Comparable with v1

v1 receives credit only for the Part-level notice; no Exact Article 238 hit is awarded (no Article target exists on this track, so Exact Article Hit is N/A). The synthetic record never qualifies as a source-level notice.

| Metric | v1 | v2 (excl. synthetic) | v2 (incl. synthetic in index) |
| :--- | ---: | ---: | ---: |
| MRR@10 | 1.0000 | 0.0000 | 0.0000 |
| Precision@1 | 1.0000 | 0.0000 | 0.0000 |
| Recall@5 | 1.0000 | 0.0000 | 0.0000 |
| Exact Article Hit@5 | N/A | N/A | N/A |

### 4B. Exact Synthetic Article 238 Record Retrieval — v2 Only

*v1 contains no synthetic Article 238 explanatory record (a Chunker v2 artifact). Exact synthetic-record retrieval is therefore unavailable for v1 (N/A), never scored.*

| Metric | v1 | v2 (excl. synthetic) | v2 (incl. synthetic) |
| :--- | ---: | ---: | ---: |
| MRR@10 | N/A | 0.0000 (record excluded by construction) | 1.0000 |
| Precision@1 | N/A | 0.0000 | 1.0000 |
| Recall@1 | N/A | 0.0000 | 1.0000 |

