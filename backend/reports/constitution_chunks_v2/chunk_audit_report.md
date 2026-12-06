# NyayaAI Constitution Chunker v2 — Stage 1 Audit Report

- **Reconstruction Version:** `v2.0`
- **Corpus Version:** `constitution_2026_pocket_6th_ed`
- **Source PDF:** `constitution.pdf`
- **Total Chunks Emitted:** 701 (Source-derived: 700, Synthetic explanatory: 1)
- **Deterministic ID Verified (Cross-Run Identical):** True
- **ChromaDB Scalar Metadata Valid:** True

---

## 1. Coverage Summary

### Chunks by Document Region

| Region | Chunk Count |
| :--- | ---: |
| preamble | 1 |
| main_constitution | 562 |
| synthetic_explanatory | 1 |
| schedule | 121 |
| appendix | 16 |

### Chunks by Unit Type

| Unit Type | Chunk Count |
| :--- | ---: |
| preamble | 1 |
| article | 562 |
| synthetic_explanatory_record | 1 |
| schedule_section | 121 |
| appendix_section | 16 |

### Article Coverage & Multi-Page Reconstruction

- **Audited Articles in `constitution_structure.json`:** 505
- **Reconstructed Articles:** 505
- **Unique Articles Chunked:** 505
- **Missing From Chunks:** None
- **Multi-Page Articles Reconstructed:** 142
- **Active Articles:** 471 | **Omitted Articles:** 34 | **Inserted:** 111 | **Substituted:** 22

### Schedule & Appendix Coverage

| Schedule | Chunks |
| :--- | ---: |
| Schedule I | 7 |
| Schedule II | 8 |
| Schedule III | 6 |
| Schedule IV | 2 |
| Schedule V | 6 |
| Schedule VI | 33 |
| Schedule VII | 23 |
| Schedule VIII | 1 |
| Schedule IX | 25 |
| Schedule X | 7 |
| Schedule XI | 2 |
| Schedule XII | 1 |

| Appendix | Chunks |
| :--- | ---: |
| Appendix I | 13 |
| Appendix II | 2 |
| Appendix III | 1 |

## 2. Chunk Size Distribution (Source-Derived Chunks)

- **Count:** 700
- **Min:** 5 chars | **Median:** 778 chars | **Mean:** 840.5 chars | **P95:** 1437 chars | **Max:** 8471 chars
- **Chunks > 1,200 chars (soft target):** 110
- **Chunks > 1,500 chars (soft max):** 31
- **Chunks < 150 chars:** 29

## 3. Contamination & Integrity Checks

- **Running Header Leaks (`THE CONSTITUTION OF INDIA`):** 0
- **Front-Matter / Contents Leaks (pp. 1–31):** 0
- **Raw Footnote Block Leaks:** 0
- **Duplicate Chunk IDs:** 0

## 4. Uncertain / Overlapping Boundaries

- **Count:** 0

## 5. Unresolved / Ambiguous Footnote Associations

- **Total Unresolved Marker Instances:** 46
  - `article` `80` (PDF p.67, marker `**`): Marker '**' on PDF p.67 not found in same-page footnote block (possible page wrap)
  - `article` `100` (PDF p.75, marker `1`): Marker '1' on PDF p.75 not found in same-page footnote block (possible page wrap)
  - `article` `119` (PDF p.86, marker ``): Marker '' on PDF p.86 not found in same-page footnote block (possible page wrap)
  - `article` `124` (PDF p.88, marker ``): Marker '' on PDF p.88 not found in same-page footnote block (possible page wrap)
  - `article` `124` (PDF p.88, marker `2`): Marker '2' on PDF p.88 not found in same-page footnote block (possible page wrap)
  - `article` `124` (PDF p.88, marker `3`): Marker '3' on PDF p.88 not found in same-page footnote block (possible page wrap)
  - `article` `168` (PDF p.106, marker `4`): Marker '4' on PDF p.106 not found in same-page footnote block (possible page wrap)
  - `article` `168` (PDF p.106, marker `9`): Marker '9' on PDF p.106 not found in same-page footnote block (possible page wrap)
  - `article` `208` (PDF p.126, marker ``): Marker '' on PDF p.126 not found in same-page footnote block (possible page wrap)
  - `article` `214` (PDF p.130, marker `1`): Marker '1' on PDF p.130 not found in same-page footnote block (possible page wrap)
  - `article` `217` (PDF p.131, marker `2`): Marker '2' on PDF p.131 not found in same-page footnote block (possible page wrap)
  - `article` `224` (PDF p.134, marker `2`): Marker '2' on PDF p.134 not found in same-page footnote block (possible page wrap)
  - `article` `264` (PDF p.183, marker `1`): Marker '1' on PDF p.183 not found in same-page footnote block (possible page wrap)
  - `article` `332A` (PDF p.223, marker `1`): Marker '1' on PDF p.223 not found in same-page footnote block (possible page wrap)
  - `article` `352` (PDF p.241, marker `1`): Marker '1' on PDF p.241 not found in same-page footnote block (possible page wrap)
  - `article` `370` (PDF p.262, marker ``): Marker '' on PDF p.262 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `I` (PDF p.289, marker `1`): Marker '1' on PDF p.289 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `I` (PDF p.289, marker `4`): Marker '4' on PDF p.289 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `I` (PDF p.289, marker `1`): Marker '1' on PDF p.289 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `I` (PDF p.289, marker `4`): Marker '4' on PDF p.289 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `II` (PDF p.299, marker `*`): Marker '*' on PDF p.299 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `IV` (PDF p.304, marker `1`): Marker '1' on PDF p.304 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `IV` (PDF p.304, marker `1`): Marker '1' on PDF p.304 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `IV` (PDF p.305, marker `14`): Marker '14' on PDF p.305 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.312, marker `1`): Marker '1' on PDF p.312 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.312, marker `1`): Marker '1' on PDF p.312 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.312, marker `1`): Marker '1' on PDF p.312 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.324, marker `1`): Marker '1' on PDF p.324 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.324, marker `4`): Marker '4' on PDF p.324 not found in same-page footnote block (possible page wrap)
  - `schedule_section` `VI` (PDF p.324, marker `1`): Marker '1' on PDF p.324 not found in same-page footnote block (possible page wrap)

## 6. Ambiguous Clause Markers Flagged

- **Count:** 1
  - Article `243ZL` path `(1)/(v)`: Ambiguous marker '(v)' without clear sibling sequence
