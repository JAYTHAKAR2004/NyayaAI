# NyayaAI — M2-12 Legal Corpus Governance & Expansion Preparation Report

**Milestone:** M2-12 — Legal Corpus Governance & Expansion Preparation  
**Date:** 2026-12-31  
**Branch:** `feature/redis-rate-limiter`  
**Status:** **PREPARATION COMPLETE — FULL INDEXING & LEGAL APPROVAL GATED**  
*(Zero Gemini embedding calls, zero ChromaDB mutations, and zero feature-flag activations were executed.)*

---

## 1. Governance Separation Model

NyayaAI strictly separates seven distinct stages so unreviewed or unverified text is never misrepresented as authoritative law:
1. **Source acquisition** (official Gazette / India Code / Legislative Dept binary PDF)
2. **Source verification** (SHA-256, portal provenance, signature metadata, publication date)
3. **Legal review** (`Pending` → `Under Review` → `Approved` / `Rejected` — **human reviewer required**)
4. **Data processing** (coordinate-aware extraction, chunking, commencement tagging)
5. **Embedding generation** (**GATED** — requires explicit billing & owner authorization)
6. **Indexing** (**GATED** — requires collection isolation & backup check)
7. **Retrieval evaluation** (offline BM25 vs live dense/hybrid benchmarks separated)

---

## 2. Source Inventory & Legal Review Registry

| Source | Official Source / Portal | Local Artifact & SHA-256 | Publication / Commencement | Corpus Chunks | Canary Indexed (ChromaDB) | Review Status | Ingestion Status |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| **Indian Constitution** (`constitution_of_india_v2`) | Legislative Department, Ministry of Law and Justice, GoI | `backend/data/legal_docs/constitution.pdf` (`3,389,876` B, `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608`) | Effective `1950-01-26`; Pocket 6th Ed. (2026) | `801` | `50` (`751` remaining) | **Pending** (human legal review required) | `indexed_bm25` |
| **BNS 2023** (`bns_2023`) | NCRB Sankalan Portal (`https://www.ncrb.mha.gov.in/uploads/SankalanPortal/DownloadPDF/GazetteBNS2023.pdf`, retrieved `2026-12-11T14:52:10Z`) | `bns_2023_official_gazette_original.pdf` (`1,382,923` B, `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b`); Gazette `CG-DL-E-25122023-250883` | Enacted `2023-12-25`; `S.O. 850(E)` effective `2024-07-01`; **Section 106(2) `NOT_IN_FORCE`** | `450` (`358` distinct sections) | `50` (`400` remaining) | **Pending** (human legal review required) | `indexed_bm25` |
| **IPC 1860** (`ipc_1860`) | Not yet acquired (prefer India Code / Legislative Dept) | None | Historical (`1862-01-01` to `2024-06-30`) | `0` | `0` | **Pending** | **`source_missing`** |
| **BNSS 2023** (`bnss_2023`) | Official PDF present locally (`source_url` audit pending) | `Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf` (`2,033,181` B, `5e60e2afe30d0fe7eca4f8126301146b76c86a444e690581f81eb564843517fe`) | Pending manifest audit | `0` | `0` | **Pending** | `deferred` |
| **BSA 2023** (`bsa_2023`) | Not yet acquired (prefer India Code / e-Gazette) | None | Pending acquisition | `0` | `0` | **Pending** | `source_missing` |

> **Important BNS Note (from `bns_source_manifest.json`):** The local BNS PDF is the **original enacted Gazette Act (unamended as on `2023-12-25`)**, not a consolidated compilation. Alternate official portals probed earlier: e-Gazette (`503`), India Code (timeout), legacy MHA URL (`404`). Pending/unassented bills (e.g., Bill No. I of 2026; Maharashtra Amendment Bill, 2026 awaiting confirmed assent) are **not** present in the corpus and must not be presented as enacted law.

---

## 3. Automated Read-Only Corpus Validation Results

Executed `backend/scripts/validate_corpus_governance.py` (`exit 0`, **0** errors, strictly offline/read-only):

| Check | `constitution_of_india_v2` | `bns_2023` |
| :--- | :--- | :--- |
| File path | `reports/constitution_chunks_v2/chunks.jsonl` | `data/legal_corpus/bns/bns_chunks.jsonl` |
| JSONL SHA-256 | `2a96f1ca41c060387468f43408e8a9c5c4850f77305c6d11cdf62f0448e34a58` | `523a4040a133a2ccb599c2d52e8c7a28b4cdbdcb575383ddbb821def18de628c` |
| Total chunks | `801` | `450` (`358` distinct sections, 1–358) |
| Duplicate or blank IDs | `0` | `0` |
| Empty content rows | `0` | `0` |
| Missing metadata / SHA-256 | `0` missing metadata (`1` missing `source_spans` flagged for review) | `0` missing `source_sha256`, `0` manifest SHA-256 mismatches |
| Cross-corpus ID leaks | `0` | `0` |
| Excluded `NOT_IN_FORCE` | N/A | `["106(2)"]` |
| Character length range (mean) | `64`–`6,276` (`862.3`) | `101`–`4,181` (`822.2`) |

> **Governance Finding:** One Constitution v2 chunk has missing `source_spans`; verify that chunk during human legal review prior to full vector indexing.

---

## 4. Dry-Run Indexing Manifest & Live Infrastructure Preflight

| Metric | Verified Value |
| :--- | :--- |
| Constitution remaining chunks | `751` (`801` total − `50` canary) |
| BNS 2023 remaining chunks | `400` (`450` total − `50` canary) |
| **Total remaining chunks** | **`1,151`** |
| Embedding model / dims | `gemini-embedding-001` / `3,072` (`l2` distance metric) |
| Existing live ChromaDB collections | `nyayaai_constitution_v2` (50 canary), `nyayaai_bns_2023_v1` (50 canary) — **untouched** |
| Disk free space | `C:\`: **`9.15 GB`** free (`209.50 GB` total); `D:\`: **`148.59 GB`** free (`367.00 GB` total) |
| Pre-relocation backup dir | `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` — **exists, 13 files, 42.91 MB** |
| Gemini account billing tier | **NOT VERIFIED** (must be confirmed manually by owner; no tier assumed) |
| Safety lock flags | `PHASE_2B_LIVE_EXECUTION_ENABLED=False`, `CLI_LIVE_CLIENT_WIRING_ENABLED=False`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED=False`, `NYAYAAI_ENABLE_V2_INDEXING` unset |

---

## 5. Human Approval Gate Checklist (Required Before Full Indexing)

Do **NOT** enable indexing flags or call Gemini embedding APIs until every item below is explicitly signed off by the project owner:

- [ ] Confirm Gemini API billing status, rate limits, and spend cap for `1,151` `gemini-embedding-001` embeddings (`~3,072` dims).
- [ ] Confirm legal review completion (`Under Review` → `Approved`) for Constitution v2 (including the `1` chunk missing `source_spans`) and BNS 2023 (`Section 106(2)` `NOT_IN_FORCE` preservation).
- [ ] Verify fresh backup of `nyayaai-m205-verify_m205_chroma_data` volume prior to write operations.
- [ ] Confirm rollback plan (restore pre-index ChromaDB volume archive or drop only newly appended IDs outside the original 50+50 canary manifest).
- [ ] Confirm separate explicit authorization for `PHASE_2B_LIVE_EXECUTION_ENABLED=True`, `CLI_LIVE_CLIENT_WIRING_ENABLED=True`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED=True`, and `NYAYAAI_ENABLE_V2_INDEXING`.
- [ ] Confirm source acquisition plan for IPC 1860, BNSS 2023 extraction manifest, and BSA 2023.

## 6. M2-12 Detailed Governance Suite & Verification Update (2027-01-01)

Rather than duplicating this master report, the detailed M2-12 deliverables are organized into:
- [M2-12-SOURCE-REGISTRY.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-12-SOURCE-REGISTRY.md) — 18-field centralized source registry (`Constitution v2`, `BNS 2023`, `BNSS 2023`, `IPC 1860`, `BSA 2023`).
- [M2-12-CORPUS-QUALITY-AUDIT.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-12-CORPUS-QUALITY-AUDIT.md) — SHA-256, duplicate/near-duplicate, missing-section (`0` missing in BNS `1–358`), contamination (`0`), and synthetic Art `238` (`const_v2_a32e6ae2c2fe8aea7d7041cd`) findings.
- [M2-12-LEGAL-REVIEW-MATRIX.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-12-LEGAL-REVIEW-MATRIX.md) — `M205-Q01..Q09` (`Q09` = `NEEDS_SOURCE_VERIFICATION`) and `GEN-Q01..Q03`; zero items marked `APPROVED`.
- [M2-12-INDEXING-PREFLIGHT-PLAN.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-12-INDEXING-PREFLIGHT-PLAN.md) — strictly offline dry-run (`24` batches, `1,151` remaining chunks, `223,731–325,483` heuristic tokens, `$0.0336–$0.0488` estimate only, `13.49 MiB` raw `float32` vectors).
- [M2-12-ROLLBACK-AND-RECOVERY-PLAN.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/docs/M2-12-ROLLBACK-AND-RECOVERY-PLAN.md) — 12-step future safe indexing & rollback protocol.

### Infrastructure Note
- PostgreSQL `legal_sources` and `retrieval_index_versions` tables currently contain **`0` rows** (read-only verified `2027-01-01`).
- Live ChromaDB (`127.0.0.1:18002`) was unreachable because Docker Desktop is stopped; the `50+50` canary counts remain **previously recorded values** (verified `2026-12-30`–`2026-12-31`).
- Disk space (`2027-01-01`): `C:` **`12.73 GB`** free, `D:` **`138.38 GB`** free.
### Verification Results (2027-01-01)
- `backend/scripts/validate_corpus_governance.py`: exit `0`, `valid: true`, `errors: []` (`16s`).
- `pytest tests/test_m212_corpus_governance.py tests/test_m205_hybrid_rag.py tests/test_m2061_bns_integration.py tests/test_m2063_retrieval_quality_fixes.py -q`: **`29 passed, 0 failed, 1 SAWarning`** (`ix_users_email_lower` reflection warning on SQLite migration test).
- `git diff --check`: exit `0` (LF→CRLF warnings only).
- **Stop Gate:** Zero Gemini API calls, zero ChromaDB mutations, zero DB writes, zero Docker restarts, zero indexing flag activations, zero commits/pushes. **Stopped cleanly at M2-12 — M2-13 not started.**
