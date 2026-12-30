# M2-05 IPC (1860) Source Verification & Acquisition Readiness (Updated M2-05.2)

| Field | Value |
| :--- | :--- |
| **Statute** | The Indian Penal Code, 1860 (Act No. 45 of 1860) |
| **Owner-Approved Source** | India Code — Government of India (`https://www.indiacode.nic.in/`) |
| **Enactment / Commencement** | Enacted 6 October 1860; commenced 1 January 1862 |
| **Repeal / Replacement** | Repealed & replaced by BNS 2023 (Act No. 45 of 2023) generally w.e.f. **1 July 2024** (`S.O. 850(E)`), subject to savings/transitional provisions for pre-July-2024 conduct and non-commencement of BNS Section 106(2) |
| **Repository Ingestion Status** | **`BLOCKED — PORTAL HTML GATE (PDF NOT DOWNLOADED; INGESTION NOT ACTIVATED)`** |
| **BNSS 2023 Status** | **Deferred** by owner decision (existing PDF in `backend/data/legal_docs/` left untouched) |

## 1. Automated Official Acquisition Probe Results (M2-05.1)
Probed official Government of India URLs via `httpx` (no anti-bot bypass attempted; zero provisions fabricated):

| Probe Target | HTTP Status | Content-Type | Bytes | Is PDF |
| :--- | :--- | :--- | ---: | :--- |
| `https://www.indiacode.nic.in/bitstream/123456789/2263/1/AA1860-45.pdf` | `200` | `text/html; charset=UTF-8` | `6,818` | `False` |
| `https://www.indiacode.nic.in/bitstream/123456789/2263/1/a1860-45.pdf` | `200` | `text/html; charset=UTF-8` | `6,818` | `False` |
| `https://www.indiacode.nic.in/handle/123456789/2263` | `200` | `text/html; charset=UTF-8` | `6,818` | `False` |
| `https://www.mha.gov.in/sites/default/files/IPC_186045.pdf` | `404` | `text/html; charset=UTF-8` | `54,855` | `False` |

- `ipc_1860` remains registered in [source_registry.py](../backend/app/rag/corpus/source_registry.py) as `ingestion_status="source_missing"` (`chunk_count=0`).
- IPC queries emit an explicit historical temporal notice and **never** substitute BNS 2023 provisions automatically (IPC vector-channel leak also fixed & regression-tested).

## 2. Prepared Source Acquisition & Validation Workflow (When Owner Supplies PDF)
Do **not** activate IPC ingestion until every gate below passes against the owner-supplied official India Code PDF saved to `backend/data/legal_docs/ipc_1860_official.pdf`:

| Step | Check | Repository Tool / Gap | Gate Status |
| :--- | :--- | :--- | :--- |
| 1 | Save official India Code PDF (Act 45 of 1860) with portal URL & download date | Manual browser download by owner | **Waiting on owner** |
| 2 | Verify PDF integrity (valid `%PDF-` header, unencrypted, page count within limit, readable pages) | `ingest_pdf_document()` in [source_registry.py](../backend/app/rag/corpus/source_registry.py) checks existence, encryption, `max_pages`, and rejects `private_storage` paths | Ready (after PDF supplied) |
| 3 | Compute & record SHA-256 checksum | `compute_file_sha256()` in [source_registry.py](../backend/app/rag/corpus/source_registry.py) | Ready |
| 4 | Extract raw text preserving original legal wording | `pypdf` extraction + NFC conservative whitespace cleanup (`normalize_legal_text()`, zero paraphrasing) | Ready |
| 5 | Validate IPC section boundaries (Chapters I–XXIII, Sections 1–511 incl. inserted `A`/`B` sections, Repealed/Omitted markers, Illustrations, Explanations, Provisos) | **Dedicated IPC section parser NOT yet implemented** (model after `backend/app/rag/chunking/bns/` once official PDF layout is inspected) | Pending PDF inspection |
| 6 | Record immutable source manifest (`ipc_source_manifest.json`) & provenance metadata | Mirror `backend/data/legal_sources/bns/bns_source_manifest.json` (`source_url`, `download_timestamp_utc`, `sha256`, `file_size_bytes`, `page_count`, `effective_from="1862-01-01"`, `effective_to="2024-06-30"`) | Pending PDF supplied |
| 7 | Register separate historical corpus (`document_type="ipc"`, never merged into `bns_2023`) & verify retrieval tests | `LegalCorpusRegistry` + `legal_sources` / `retrieval_index_versions` tables | Pending owner approval |

- **Prohibited:** Do not fabricate a PDF, do not substitute unofficial scraped text as authoritative, do not infer IPC sections from BNS 2023, and do not enable IPC ingestion until Steps 1–7 pass.
