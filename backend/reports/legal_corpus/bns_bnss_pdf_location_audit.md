# NyayaAI — BNS and BNSS PDF Location & Provenance Audit

| Field | Value |
|---|---|
| **Audit Date** | 2026-12-11 |
| **Scope** | Read-only repository scan and PDF content/metadata verification |
| **Target Directory** | `backend/data/legal_docs` |
| **Status** | **PASS** *(all 3 PDFs co-located and content-verified; see BNS container provenance note in Section 4)* |

---

## 1. Constitution PDF Location

- **Directory:** `backend/data/legal_docs/`
- **Filename:** `constitution.pdf`
- **Reference Verified in Source:** `backend/scripts/audit_constitution.py` (`default=Path("data/legal_docs/constitution.pdf")`)
- **File Size:** `3,389,876` bytes
- **SHA-256:** `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608`
- **Page Count:** `402` pages
- **Verified Title (Page 1):** `THE CONSTITUTION OF INDIA [As on 10th September, 2026]` (`GOVERNMENT OF INDIA · MINISTRY OF LAW AND JUSTICE · LEGISLATIVE DEPARTMENT`, sixth pocket size diglot edition per Page 2 Preface)

---

## 2. Repository-Wide PDF Inventory & Co-Location Check

A recursive scan for `*.pdf` across the entire NyayaAI workspace found **exactly 3 PDF files**, all residing in `backend/data/legal_docs/`:

| Document | Filename | Same Directory? | File Size (bytes) | Page Count | SHA-256 |
|---|---|---|---:|---:|---|
| Constitution of India | `constitution.pdf` | Baseline | 3,389,876 | 402 | `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608` |
| Bharatiya Nyaya Sanhita, 2023 (BNS) | `Bharatiya Nyaya Sanhita (BNS), 2023.pdf` | **Yes** | 1,324,200 | 102 | `c9da896e7a16c481a46235789f74f545b7a9ed7f3a5c8049d0b1b9252c6731f4` |
| Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS) | `Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf` | **Yes** | 2,033,181 | 249 | `5e60e2afe30d0fe7eca4f8126301146b76c86a444e690581f81eb564843517fe` |

- **Missing files:** None
- **Duplicate or ambiguous files:** None (`datasets/` contains zero files)

---

## 3. Content Verification (Extracted Text Inspection)

Verification was performed directly via `pypdf` against the extracted text of each PDF (not by filename).

### A. Bharatiya Nyaya Sanhita, 2023 (BNS)
- **Exact Path:** `backend/data/legal_docs/Bharatiya Nyaya Sanhita (BNS), 2023.pdf`
- **Page Count:** `102` pages (matches expected `102` pages)
- **Verified Document Title (Page 1):** `THE BHARATIYA NYAYA SANHITA, 2023`
- **Verified Act Number (Page 1):** `NO. 45 OF 2023` (`[25th December, 2023.]`)
- **Verified Gazette Identifier (Page 1):** `CG-DL-E-25122023-250883` (`PART II — Section 1`, `No. 53] NEW DELHI, MONDAY, DECEMBER 25, 2023/PAUSHA 4, 1945 (SAKA)`, `REGISTERED NO. DL—(N)04/0007/2003—23`)
- **Verified Closing Imprint (Page 102):** Section `358. Repeal and savings`, `DIWAKAR SINGH, Joint Secretary & Legislative Counsel to the Govt. of India`, `MGIPMRND—531GI(S3)—25-12-2023`, `UPLOADED BY THE MANAGER, GOVERNMENT OF INDIA PRESS, MINTO ROAD, NEW DELHI–110002 AND PUBLISHED BY THE CONTROLLER OF PUBLICATIONS, DELHI–110054`, accompanied by flattened signature block text (`Digitally signed by Kshitiz Mohan`, `Date: 2023.12.25 21:11:37 +05'30'`).

### B. Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)
- **Exact Path:** `backend/data/legal_docs/Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf`
- **Page Count:** `249` pages (matches expected `249` pages)
- **Verified Document Title (Page 1):** `THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023`
- **Verified Act Number (Page 1):** `NO. 46 OF 2023` (`[25th December, 2023.]`)
- **Verified Gazette Identifier (Page 1):** `CG-DL-E-25122023-250884` (`PART II — Section 1`, `No. 54] NEW DELHI, MONDAY, DECEMBER 25, 2023/PAUSHA 4, 1945 (SAKA)`, `REGISTERED NO. DL—(N)04/0007/2003—23`)
- **Verified Closing Imprint (Page 249):** `FORM No. 58`, `DIWAKAR SINGH, Joint Secretary & Legislative Counsel to the Govt. of India`, `MGIPMRND—532GI(S3)—25-12-2023`, `UPLOADED BY THE MANAGER, GOVERNMENT OF INDIA PRESS, MINTO ROAD, NEW DELHI–110002 AND PUBLISHED BY THE CONTROLLER OF PUBLICATIONS, DELHI–110054`.

---

## 4. Original Gazette Document vs. Re-Saved Copy Analysis

| PDF | PDF Producer / Creator | Creation / Mod Timestamps | AcroForm / Digital Signature | Classification |
|---|---|---|---|---|
| `Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf` | `iTextSharp™ 5.5.13.1 ©2000-2019 iText Group NV (AGPL-version)` | Created `2023-12-25 21:46:27 +05'30'`, Modified `2023-12-25 21:48:28 +05'30'` | `AcroForm: True`, field `['Signature2']` | **Original Official Gazette Binary** |
| `Bharatiya Nyaya Sanhita (BNS), 2023.pdf` | Producer: `cairo 1.17.4`; Creator: `Mozilla Firefox 124.0.1` | Created `2024-04-01 12:07:18 +05'30'` | `AcroForm: False`, fields `[]` *(Kshitiz Mohan signature block flattened on page 102)* | **Browser-Exported Copy of Official Gazette PDF** *(text, layout, page count, Act No., and Gazette ID match `CG-DL-E-25122023-250883`, but cryptographic PDF signature container was stripped during Firefox PDF export)* |

> [!NOTE]
> `Bharatiya Nyaya Sanhita (BNS), 2023.pdf` is usable for text extraction and Gazette-text verification (`THE BHARATIYA NYAYA SANHITA, 2023`, Act `NO. 45 OF 2023`, `CG-DL-E-25122023-250883`, `102` pages), whereas if strict cryptographic DSC signature validation of the raw file is ever required, re-downloading the raw `iTextSharp`-signed PDF directly from eGazette rather than printing/saving through Firefox would preserve `/AcroForm` signature `Signature2`.

---

## 5. Safety & Non-Modification Confirmation

- Zero PDFs moved, copied, renamed, or deleted.
- Zero changes to Constitution corpus files, vector index, PostgreSQL, ChromaDB, `.env`, `.env.local`, or Git staging/history.
- Zero external AI/Gemini/embedding API calls performed.
