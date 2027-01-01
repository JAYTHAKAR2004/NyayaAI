# NyayaAI — M2-12 Centralized Legal Source Registry

**Milestone:** M2-12 — Legal Corpus Governance & Expansion Preparation  
**Date:** 2027-01-01  
**Source of Truth:** Generated read-only via [validate_corpus_governance.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/validate_corpus_governance.py) (zero Gemini calls, zero DB/ChromaDB writes).

## 18-Field Legal Source Registry

| Field | `constitution_of_india_v2` | `bns_2023` | `bnss_2023` | `ipc_1860` | `bsa_2023` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `source_name` | The Constitution of India (Pocket 6th Ed. 2026) | The Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023) | The Bharatiya Nagarik Suraksha Sanhita, 2023 | The Indian Penal Code, 1860 (Act No. 45 of 1860) | The Bharatiya Sakshya Adhiniyam, 2023 |
| `issuing_authority` | Legislative Department, Ministry of Law and Justice, GoI | Ministry of Law and Justice (Legislative Dept), GoI | Ministry of Law and Justice, GoI | Government of India (Historical Statute) | Ministry of Law and Justice, GoI |
| `official_source_url` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` | `https://www.ncrb.mha.gov.in/uploads/SankalanPortal/DownloadPDF/GazetteBNS2023.pdf` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` |
| `local_filename` | `backend/data/legal_docs/constitution.pdf` | `backend/data/legal_docs/bns_2023_official_gazette_original.pdf` | `backend/data/legal_docs/Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf` | `None` | `None` |
| `sha256_checksum` | `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608` | `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b` | `5e60e2afe30d0fe7eca4f8126301146b76c86a444e690581f81eb564843517fe` | `None` | `None` |
| `retrieval_timestamp` | `None` (unrecorded) | `2026-12-11T14:52:10Z` | `None` | `None` | `None` |
| `publication_date` | `None` (unrecorded) | `2023-12-25` | `None` | `1860-10-06` | `None` |
| `commencement_date` | `1950-01-26` | `2024-07-01` (`S.O. 850(E)`, excl. `s.106(2)`) | `None` | `1862-01-01` | `None` |
| `effective_date` | `1950-01-26` | `2024-07-01` | `None` | `1862-01-01` (repealed `2024-07-01` w/ savings) | `None` |
| `amendment_version` | `constitution_2026_pocket_6th_ed` | `official_gazette_enacted_2023_12_25` | `unextracted_deferred` | `source_missing` | `source_missing` |
| `language` | `en` | `en` | `en` | `en` | `en` |
| `jurisdiction` | India (Central / Constitutional) | India (Central / Criminal Substantive) | India (Central / Criminal Procedure) | India (Historical / Pre-2024-07-01) | India (Central / Evidence) |
| `legal_status` | `in_force` | `partially_in_force` | `unknown_unverified` | `repealed` | `unknown_unverified` |
| `supersedes_version` | `None` | `ipc_1860` (subject to `s.358` & `s.106(2)`) | CrPC 1973 (not ingested) | `None` | Indian Evidence Act 1872 (not ingested) |
| `source_format` | `pdf` | `pdf` | `pdf` | `None` | `None` |
| `provenance_status` | `LOCAL_ARTIFACT_PRESENT_URL_UNVERIFIED` | `OFFICIAL_GAZETTE_CAPTURED_CA_CHAIN_NOT_OFFLINE_VERIFIED` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` | `UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED` |
| `legal_review_status` | **`PENDING`** | **`PENDING`** | **`NEEDS_SOURCE_VERIFICATION`** | **`NEEDS_SOURCE_VERIFICATION`** | **`NEEDS_SOURCE_VERIFICATION`** |

## Versioning & Non-Overwrite Rules
1. Stable `source_id` identity per legal instrument; each version carries an immutable SHA-256 checksum.
2. `LegalCorpusRegistry.register()` raises `CorpusVersionConflictError` rather than silently overwriting a conflicting version.
3. Publication dates and commencement dates are tracked separately and never conflated.
4. Valid `legal_status` values: `in_force`, `partially_in_force`, `repealed`, `superseded`, `not_yet_effective`, `unknown_unverified`.
5. PostgreSQL tables `legal_sources` and `retrieval_index_versions` currently contain **`0` rows** (verified read-only `2027-01-01`).
