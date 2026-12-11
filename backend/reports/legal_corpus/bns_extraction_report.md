# NyayaAI — Phase 9.2: BNS Extraction, Parsing & Deterministic Chunking Report

| Field | Value |
|---|---|
| **Generated At (UTC)** | `2026-12-11T15:18:51Z` |
| **Source PDF** | `backend/data/legal_docs/bns_2023_official_gazette_original.pdf` |
| **Source SHA-256** | `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b` |
| **Source Manifest Verified** | `backend/data/legal_sources/bns/bns_source_manifest.json` (`exact match`) |
| **Extraction Method** | `pypdf_coordinate_layout_v1` (`pypdf==7.2.0` matrix coordinate extraction) |
| **Chunker Configuration** | `target_chunk_size = 1400`, `max_chunk_size = 1800` |
| **Final Validation Status** | **PASS** *(all 12 validation gates passed; two-run byte-identical reproducibility confirmed)* |

---

## 1. Pipeline Architecture

Dedicated, Constitution-isolated BNS modules under `backend/app/rag/chunking/bns/`:

1. `models.py` — Strict SHA-256 verification against `bns_source_manifest.json`, deterministic `bns_2023_s{sec}_c{idx}_{hash16}` chunk IDs, and explicit `null`-nullable 22-field `BnsChunkRecord` schema.
2. `pdf_extractor.py` — Coordinate-aware extraction (`visitor_text` `x, y` transforms) separating:
   - Running Gazette headers and off-page underscore rules (`y < 10.0` or `y > 760.0`)
   - Page-1 KrutiDev bilingual banner / enacting formula (`y > 295.0` and lines above `CHAPTER I`)
   - Page-102 closing Government Press / `Kshitiz Mohan` footer (`y < 265.0`)
   - Main body column (`110.0 <= x <= 480.0`)
   - Outer side-margin section titles (`x < 110.0` on even pages; `x > 480.0` on odd pages)
   - Inner side-margin statutory Act citations (`x > 480.0` on even pages; `x < 110.0` on odd pages)
3. `section_parser.py` — Sequential Chapter (`I`–`XX`) and Section (`1`–`358`) reconstruction across page breaks, `y`-band pairing of marginal titles to sections, `Of ...` centered subheading extraction, whitespace-free `(6)“death”`/`(8)“document”` subsection parsing, and clause/explanation/illustration/proviso accounting.
4. `bns_chunker.py` — Dedicated BNS chunker preserving short sections whole (`section_full`) and splitting long sections cleanly at subsection, clause, proviso, explanation, and illustration boundaries without bisecting explanations or illustrations.
5. `validator.py` & `backend/scripts/build_bns_corpus.py` — Offline generator running two full passes, validating all 12 checks, and writing outputs strictly under `backend/data/legal_corpus/bns/`.

---

## 2. Corpus & Chunking Counts

| Metric | Value |
|---|---:|
| PDF Pages Processed | 102 |
| Chapters Extracted (`CHAPTER I`–`CHAPTER XX`) | 20 |
| Sections Extracted (`1`–`358`) | 358 |
| Missing / Duplicate Sections | 0 / 0 |
| Sections Missing Marginal Title | 0 |
| Total Chunks Generated | 450 |
| Single-Chunk Full Sections (`section_full`) | 318 |
| Multi-Chunk Sections | 40 *(accounting for 132 chunks)* |
| Explanations / Illustrations / Provisos Preserved | 111 / 98 / 23 |
| Section 2 Definitions Parsed (`(1)`–`(39)`) | 39 |
| Chunk Length (Min / Median / Mean / Max chars) | 101 / 724 / 822.2 / 4,181 |

### Chunk Type Breakdown
- `section_full`: 318
- `section_continuation`: 45
- `subsection_block`: 32
- `section_intro`: 27
- `illustration_block`: 21
- `explanation_block`: 4
- `clause_block`: 3

---

## 3. Audit Warnings & Legal/Technical Review Notes

Total entries in `backend/data/legal_corpus/bns/bns_extraction_warnings.json`: **10** (all `severity = "info"`, **0 errors**, **0 orphan lines**):

1. `PAGE1_ENACTING_PREAMBLE_SKIPPED` (1) — Excluded Page-1 Gazette banner/enacting formula before `CHAPTER I` (including 6 KrutiDev banner fragments).
2. `SECTION_106_2_NOT_IN_FORCE` (1) — Flags Section `106(2)` (`page 34`) as enacted text excluded from commencement under MHA Notification `S.O. 850(E)` (`2024-02-23`), remaining non-operative as of `2026-12-11`.
3. `CHAPTER_HEADING_NORMALIZED` (2) — Normalized `NAV Y` → `NAVY` in Chapter VIII (`page 49`) and wrapped two-line Chapter XV title (`page 73`).
4. `ATOMIC_EXPLANATION_OR_ILLUSTRATION_KEPT_INTACT` (6) — Preserved oversized `illustration_block` units intact without mid-illustration splits in Sections **101** (2,037 chars), **129** (3,116 chars), **303** (4,148 chars), **316** (1,844 chars), **318** (2,209 chars), and **335** (3,225 chars).

---

## 4. Validation Results & Checksums

All **12 validation checks** in `validator.py` passed (`valid: true`, `errors: []`, `text_mismatch_sections: []`, `unique_chunk_ids: true`, `reproducible: true`):

| Output Artifact | Path | SHA-256 |
|---|---|---|
| `bns_sections.jsonl` | `backend/data/legal_corpus/bns/bns_sections.jsonl` | `115d32081c3bf993fb59d35d0ba11bd4172d35b58c530cdff8fed412f1635534` |
| `bns_chunks.jsonl` | `backend/data/legal_corpus/bns/bns_chunks.jsonl` | `523a4040a133a2ccb599c2d52e8c7a28b4cdbdcb575383ddbb821def18de628c` |
| `bns_extraction_warnings.json` | `backend/data/legal_corpus/bns/bns_extraction_warnings.json` | `47de7a5098aef60d9454208de1607dc645285c8f59831a63479195aafa93b2c2` |
| `bns_extraction_manifest.json` | `backend/data/legal_corpus/bns/bns_extraction_manifest.json` | Generated manifest describing hashes & validation |

- **Constitution 801-chunk corpus & BNSS source PDF:** Untouched.
- **External APIs, Embeddings, ChromaDB, PostgreSQL & Execution Locks:** Zero operations performed; both `PHASE_2B_LIVE_EXECUTION_ENABLED` and `CLI_LIVE_CLIENT_WIRING_ENABLED` remain `False`.
