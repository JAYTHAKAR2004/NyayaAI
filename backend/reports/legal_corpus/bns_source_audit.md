# NyayaAI — Phase 9.1: Bharatiya Nyaya Sanhita (BNS), 2023 Source Verification & Legal Audit

| Field | Value |
|---|---|
| **Audit Date** | 2026-12-11 |
| **Legislation Audited** | The Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023) |
| **Gazette Identifier** | `CG-DL-E-25122023-250883` |
| **Audit Scope** | Official original binary acquisition, PDF forensic comparison, legal currency check, and 102-page structural/extraction audit |
| **Final Audit Verdict** | **PASS** *(original official signed Gazette binary acquired and verified; commencement/Section 106(2) caveats and margin-column extraction requirements documented for Phase 9.2)* |

---

## 1. Executive Summary

1. **Original Official Gazette Binary Obtained:** Successfully acquired the unmodified, digitally signed `iTextSharp™ 5.5.13.1` official Gazette PDF (`CG-DL-E-25122023-250883`, `102` pages, `1,382,923` bytes, signed `2023-12-25 21:11:37 +05'30'` by `Kshitiz Mohan`) from the **National Crime Records Bureau (NCRB), Ministry of Home Affairs (Sankalan Portal)** at `https://www.ncrb.mha.gov.in/uploads/SankalanPortal/DownloadPDF/GazetteBNS2023.pdf`.
2. **Non-Destructive Preservation:** Saved cleanly as a separate file at `backend/data/legal_docs/bns_2023_official_gazette_original.pdf`, leaving the existing browser-exported copy (`backend/data/legal_docs/Bharatiya Nyaya Sanhita (BNS), 2023.pdf`) untouched.
3. **Forensic Text Comparison:** After stripping running Gazette headers, underscore rules, and standalone page numbers, **101 of 102 pages** match character-for-character (ignoring whitespace); **Page 102** also matches identically except for the visual flattened signature stamp (`Digitally signed by Kshitiz Mohan`) in the Firefox copy, which in the original exists inside `/AcroForm` field `Signature2`.
4. **Legal Currency & Commencement:** BNS commenced on **1 July 2024** via MHA Notification **`S.O. 850(E)`** dated **23 February 2024**, **with the explicit statutory exclusion of Section 106(2)**, which remains **unnotified and NOT IN FORCE** as of `2026-12-11`. No enacted central amendments or published corrigenda to BNS exist as of `2026-12-11`; *The Bharatiya Nyaya Sanhita (Amendment) Bill, 2026* (Section 24A) is a **pending** Private Member's Bill, not enacted law.
5. **Structural & Extraction Audit:** Digital-native PDF (no OCR required). All **20 Chapters** (`CHAPTER I`–`CHAPTER XX`) and all **358 Sections** (`1`–`358`) are present sequentially with zero missing or blank pages, alongside important coordinate-layout requirements (side-margin section headings extracted at page bottoms under stream-order `pypdf`).

---

## 2. Source Authenticity Assessment

### A. Acquired Official Original Binary
- **Saved Path:** `backend/data/legal_docs/bns_2023_official_gazette_original.pdf`
- **Source Portal:** National Crime Records Bureau (NCRB), Ministry of Home Affairs, Government of India — Sankalan Portal
- **Download URL:** `https://www.ncrb.mha.gov.in/uploads/SankalanPortal/DownloadPDF/GazetteBNS2023.pdf`
- **Download Timestamp:** `2026-12-11T14:52:10Z` (`Last-Modified: Mon, 18 Mar 2024 04:37:50 GMT`)
- **Authenticity Indicators:**
  - `/Producer`: `iTextSharp™ 5.5.13.1 ©2000-2019 iText Group NV (AGPL-version)`
  - `/CreationDate`: `D:20231225210846+05'30'`
  - `/ModDate`: `D:20231225211137+05'30'`
  - `/AcroForm`: `True`, signature field `Signature2`:
    - `/Filter`: `/Adobe.PPKLite`
    - `/SubFilter`: `/adbe.pkcs7.detached`
    - `/Name`: `Kshitiz Mohan`
    - `/M`: `D:20231225211137+05'30'`
    - `/ByteRange`: `[0, 1286904, 1301730, 81193]` (covers all `1,382,923` bytes: `1301730 + 81193 = 1382923`).
  - *Signature Verification Caveat:* Structural presence of `/AcroForm` `Signature2` and full-file `/ByteRange` span are verified; offline X.509 certificate-chain cryptographic validation against CCA India root CAs was not performed in Python (`metadata_and_full_file_byterange_present_cryptographic_ca_chain_not_offline_verified`).

### B. Other Official Endpoints Checked
| Portal | URL Tested | Observed Outcome |
|---|---|---|
| **e-Gazette of India** | `https://egazette.gov.in/WriteReadData/2023/250883.pdf` | `HTTP 503 Service Unavailable` (`X-Forwarded-Host: eGazette`) |
| **India Code** | `https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf` & `/handle/123456789/21175` | Read timeout at 30–60s from host network |
| **MHA Legacy URL** | `https://www.mha.gov.in/sites/default/files/250883_english_01042024.pdf` | `HTTP 404 Not Found` |
| **Legislative Department** | `https://www.legislative.gov.in/bharatiya-nyaya-sanhita-2023` | `HTTP 200 OK` (Next.js client SPA HTML shell rather than direct PDF) |

---

## 3. Original Official Binary vs. Browser-Exported PDF Comparison

| Property | Original Official Binary (`bns_2023_official_gazette_original.pdf`) | Browser-Exported Copy (`Bharatiya Nyaya Sanhita (BNS), 2023.pdf`) |
|---|---|---|
| **File Size** | `1,382,923` bytes | `1,324,200` bytes |
| **SHA-256** | `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b` | `c9da896e7a16c481a46235789f74f545b7a9ed7f3a5c8049d0b1b9252c6731f4` |
| **Page Count** | `102` pages | `102` pages |
| **PDF Producer / Creator** | `iTextSharp™ 5.5.13.1` | `cairo 1.17.4` / `Mozilla Firefox 124.0.1` |
| **Creation Date** | `2023-12-25 21:08:46 +05'30'` (`ModDate: 21:11:37`) | `2024-04-01 12:07:18 +05'30'` |
| **Digital Signature (`AcroForm`)** | Present (`Signature2` by `Kshitiz Mohan`) | Absent (`AcroForm: False`; visual stamp flattened on Page 102) |
| **Document Title (Page 1)** | `THE BHARATIYA NYAYA SANHITA, 2023` | `THE BHARATIYA NYAYA SANHITA, 2023` |
| **Act Number (Page 1)** | `NO. 45 OF 2023` | `NO. 45 OF 2023` |
| **Gazette ID (Page 1)** | `CG-DL-E-25122023-250883` | `CG-DL-E-25122023-250883` |
| **First Page Heading** | Gazette Issue No. 53 banner + `CHAPTER I` / Sec. `1.(1)-(2)` | Identical statutory body; banner & text re-ordered at bottom of PDF stream |
| **Last Page (Page 102)** | Sec. `357` (part) + `CHAPTER XX` Sec. `358(1)-(4)` + Government Press imprint | Identical statutory body + flattened `Kshitiz Mohan` signature text |
| **Section / Chapter Counts** | `20` Chapters, `358` Sections | `20` Chapters, `358` Sections |
| **Extracted Prose Equivalence** | **101 / 102 pages non-whitespace character-identical** after stripping running headers & underscore lines; Page 102 differs only by the flattened signature block. | Baseline comparison source (preserved untouched) |

**Conclusion:** Both PDFs hold identical statutory wording (`Sections 1–358`), while `bns_2023_official_gazette_original.pdf` is the authoritative original signed Gazette master and should be used as the canonical raw source document going forward.

---

## 4. Legal Currency, Commencement & Amendment Findings

### A. Commencement (`S.O. 850(E)`)
- **Authority:** Ministry of Home Affairs Notification **`S.O. 850(E)`**, dated **23 February 2024**, issued under Section 1(2) of the Bharatiya Nyaya Sanhita, 2023 (45 of 2023) and published in the Gazette of India, Extraordinary, Part II, Section 3, Sub-section (ii).
- **Effective Date:** **1 July 2024** for all provisions of the Bharatiya Nyaya Sanhita, 2023 **EXCEPT sub-section (2) of Section 106**.

### B. Status of Section 106(2)
- **Statutory Text in Gazette PDF (Page 34):**
  - `106(1)` covers causing death by rash or negligent act not amounting to culpable homicide (up to 5 years imprisonment + fine; or up to 2 years + fine for registered medical practitioners performing medical procedures).
  - `106(2)` reads: *"Whoever causes death of any person by rash and negligent driving of vehicle not amounting to culpable homicide, and escapes without reporting it to a police officer or a Magistrate soon after the incident, shall be punished with imprisonment of either description of a term which may extend to ten years, and shall also be liable to fine."*
- **Current Operative Status (`2026-12-11`):** **NOT IN FORCE.** Following nationwide transport-sector objections in early 2024, Section 106(2) was expressly excluded by `S.O. 850(E)` and no subsequent commencement notification bringing Section 106(2) into effect was found across `egazette.gov.in`, `mha.gov.in`, `pib.gov.in`, or `indiacode.nic.in`.
- **Mandatory Legal Guardrail:** The BNS RAG index must explicitly flag `Section 106(2)` as **enacted text not yet commenced (`S.O. 850(E)` exception)** so NyayaAI never advises citizens or users that its 10-year hit-and-run penalty is currently operative.

### C. Corrigenda, Enacted Amendments & Pending Bills (Distinguished Strictly)
| Instrument | Type | Effective Legal Status (as of `2026-12-11`) | Impact on Audited Original PDF |
|---|---|---|---|
| **Act No. 45 of 2023 (`CG-DL-E-25122023-250883`)** | Enacted Central Act | In force from `2024-07-01` (except Section `106(2)`) | Canonical enacted text on date of assent (`2023-12-25`) |
| **Central Corrigenda to Act No. 45 of 2023** | Corrigendum | None identified on `egazette.gov.in`, `mha.gov.in`, or `indiacode.nic.in` | No official textual corrections published under central corrigendum |
| **Central Amendment Acts (2024–2026)** | Enacted Central Act | **None enacted** | Original text remains unamended at the Union level |
| **The Bharatiya Nyaya Sanhita (Amendment) Bill, 2026** *(Bill No. I of 2026; introduced in Rajya Sabha 13 Mar 2026 by MP Jebi Mather Hisham; proposes Section 24A on voluntary intoxication)* | **Pending Bill** (Private Member's Bill) | **NOT ENACTED LAW — Pending** (`sansad.in`, `prsindia.org`) | Section `24A` is absent from enacted BNS (`HAS_24A: False`) and must **not** be treated as operative law |
| **The Bharatiya Nyaya Sanhita (Maharashtra Amendment) Bill, 2026** *(passed Maharashtra Legislature Mar 2026; digital sexual harassment & acid-attack survivor identity provisions)* | **State Bill** | Passed state legislature; forwarded to Centre for Presidential assent under **Article 254(2)** Concurrent List procedure; Presidential assent/notification unconfirmed | Not part of central Gazette text; applicable only if/when Presidential assent is granted and notified in Maharashtra |

*(Because `CG-DL-E-25122023-250883` is the original 2023 Gazette publication, it is explicitly classified in the manifest as the original enacted text, NOT a live consolidated/amended compilation.)*

---

## 5. Chapter & Section Structural Validation (`bns_2023_official_gazette_original.pdf`)

- **Total Pages:** `102` (no empty, missing, or duplicated pages)
- **Schedules / Annexed Forms:** `0` (unlike BNSS, BNS contains no Schedules)
- **Internal Structural Markers Extracted:** `111` `Explanation` clauses, `98` `Illustration`/`Illustrations` blocks, `23` `Provided that` provisos
- **Sections `1` to `358` Coverage:** **358 / 358 verified** (`0` missing section numbers; Section `338` had one cross-reference occurrence alongside its section definition on page 95)

### Verified 20-Chapter Table

| Chapter | Title | Starting PDF Page |
|---|---|---:|
| `CHAPTER I` | PRELIMINARY | 1 |
| `CHAPTER II` | OF PUNISHMENTS | 8 |
| `CHAPTER III` | GENERAL EXCEPTIONS | 10 |
| `CHAPTER IV` | OF ABETMENT, CRIMINAL CONSPIRACY AND ATTEMPT | 17 |
| `CHAPTER V` | OF OFFENCES AGAINST WOMAN AND CHILD | 23 |
| `CHAPTER VI` | OF OFFENCES AFFECTING THE HUMAN BODY | 31 |
| `CHAPTER VII` | OF OFFENCES AGAINST THE STATE | 48 |
| `CHAPTER VIII` | OF OFFENCES RELATING TO THE ARMY, NAVY AND AIR FORCE *(extracted with kerning gap `NAV Y`)* | 49 |
| `CHAPTER IX` | OF OFFENCES RELATING TO ELECTIONS | 50 |
| `CHAPTER X` | OF OFFENCES RELATING TO COIN, CURRENCY-NOTES, BANK-NOTES, AND GOVERNMENT STAMPS | 52 |
| `CHAPTER XI` | OF OFFENCES AGAINST THE PUBLIC TRANQUILLITY | 54 |
| `CHAPTER XII` | OF OFFENCES BY OR RELATING TO PUBLIC SERVANTS | 57 |
| `CHAPTER XIII` | OF CONTEMPTS OF THE LAWFUL AUTHORITY OF PUBLIC SERVANTS | 59 |
| `CHAPTER XIV` | OF FALSE EVIDENCE AND OFFENCES AGAINST PUBLIC JUSTICE | 63 |
| `CHAPTER XV` | OF OFFENCES AFFECTING THE PUBLIC HEALTH, SAFETY, CONVENIENCE, DECENCY AND MORALS *(wrapped across 2 lines)* | 73 |
| `CHAPTER XVI` | OF OFFENCES RELATING TO RELIGION | 77 |
| `CHAPTER XVII` | OF OFFENCES AGAINST PROPERTY | 78 |
| `CHAPTER XVIII` | OF OFFENCES RELATING TO DOCUMENTS AND TO PROPERTY MARKS | 92 |
| `CHAPTER XIX` | OF CRIMINAL INTIMIDATION, INSULT, ANNOYANCE, DEFAMATION, ETC. | 97 |
| `CHAPTER XX` | REPEAL AND SAVINGS | 102 |

---

## 6. Text Extraction Quality Findings (Critical for Phase 9.2 Chunker Engineering)

1. **Digital-Native Extractability:** Text is cleanly embedded across all 102 pages (`408,038+` extracted characters in baseline); zero scanned-image pages or OCR errors exist.
2. **Side-Margin Section Heading Detachment (HIGH PRIORITY FOR CHUNKING):**
   - In official Gazette typography, each section's short title (e.g., `Short title, commencement and application.`, `Definitions.`, `Causing death by negligence.`) and statutory marginal cross-references (e.g., `21 of 2000.`, `45 of 1860.`) sit in an outer side margin drawn **after** the body column in the PDF content stream.
   - As a result, plain stream-order `pypdf` extraction groups **all marginal titles at the bottom of each page** (verified on Pages 2, 95, etc.), detached from their section numbers (`1.`, `2.`, `338.`).
   - **Requirement for Phase 9.2:** Use coordinate-aware PDF extraction (`x, y` bounding boxes via PyMuPDF `get_text("blocks")` / `pdfplumber`) to separate the outer marginal-note X-band and bind each marginal section heading cleanly to the section at its Y-coordinate before chunking.
3. **Page-1 Bilingual Masthead Legacy Font Encoding:**
   - Page 1 contains KrutiDev-encoded Hindi header glyphs (`vlk/kkj.k`, `Hkkx II — [k.M 1`, `izkf/kdkj ls izdkf'kr`, `xxxGIDHxxx`, `xxxGIDExxx`). Chunker ingestion must discard the Gazette masthead block cleanly and start statutory parsing cleanly at `THE BHARATIYA NYAYA SANHITA, 2023`.
4. **Running Gazette Headers & Rule Artifacts:**
   - Pages 2–101 include running footer/header lines (`THE GAZETTE OF INDIA EXTRAORDINARY`, `[Part II—`, `Sec. 1]`, `[PART II—SEC. 1]`, page numbers, and 6-line underscore strings `____`) interleaved in `pypdf` stream output; these must be stripped before cross-page section assembly.
5. **Minor Source PDF Typography / Spacing Artifacts:**
   - Isolated spacing artifacts in the Gazette PDF (`NAV Y` in Chapter VIII title on page 49; double spaces in `CHAPTER  X` / `XV`–`XIX`; multi-line Chapter XV title wrapping) require whitespace normalization and resilient regex normalization in the parser.

---

## 7. Known Limitations & Unresolved Questions

1. **Offline Cryptographic CA Chain Verification:** `Signature2` (`/adbe.pkcs7.detached`, `/ByteRange: [0, 1286904, 1301730, 81193]`, signer `Kshitiz Mohan`) is structurally intact in `bns_2023_official_gazette_original.pdf`, but cryptographic X.509 signature verification against CCA India trusted root certificates was not performed via an offline signature validator.
2. **Maharashtra State Amendment Assent Status:** As of `2026-12-11`, whether the *Bharatiya Nyaya Sanhita (Maharashtra Amendment) Bill, 2026* has received Presidential assent under Article 254(2) could not be confirmed from reachable government endpoints and remains flagged as non-operative in the central corpus manifest.
3. **India Code & e-Gazette Direct Connectivity:** `egazette.gov.in` (`HTTP 503`) and `indiacode.nic.in` (timeout) were unreachable for automated download during this session; official acquisition succeeded via **NCRB / MHA Sankalan Portal**.

---

## 8. Official Source URLs & Checksums

### Official URLs
- **Primary Downloaded Source (NCRB / MHA Sankalan Portal):** `https://www.ncrb.mha.gov.in/uploads/SankalanPortal/DownloadPDF/GazetteBNS2023.pdf`
- **India Code Reference Portals:** `https://www.indiacode.nic.in/handle/123456789/21019`, `https://www.indiacode.nic.in/handle/123456789/21175`
- **Legislative Department Portal:** `https://www.legislative.gov.in/bharatiya-nyaya-sanhita-2023`
- **e-Gazette Identifier Reference:** `CG-DL-E-25122023-250883` (`https://egazette.gov.in/WriteReadData/2023/250883.pdf`)
- **Parliamentary / Bill Tracking (2026 Pending Bill):** `https://sansad.in`, `https://prsindia.org`

### SHA-256 Checksums
- `backend/data/legal_docs/bns_2023_official_gazette_original.pdf`: `67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b` (`1,382,923` bytes)
- `backend/data/legal_docs/Bharatiya Nyaya Sanhita (BNS), 2023.pdf`: `c9da896e7a16c481a46235789f74f545b7a9ed7f3a5c8049d0b1b9252c6731f4` (`1,324,200` bytes)

---

## 9. Confirmation of Safety Constraints & Final Verdict

- **Constitution RAG & 801-Chunk Corpus:** Untouched (`0` changes to `constitution_chunks_v2`, `audit_constitution.py`, or retrieval/generation code).
- **ChromaDB, Embeddings & Gemini API:** Zero ChromaDB connections, zero chunks/embeddings created, zero Gemini calls, execution locks untouched (`False`).
- **PostgreSQL, `.env`, Existing PDFs & Git State:** Zero migrations or DB changes, zero edits to `.env`/`.env.local`, existing `Bharatiya Nyaya Sanhita (BNS), 2023.pdf` preserved verbatim, and zero Git staging/commits/pushes performed.
- **Final Decision:** **PASS** — Ready to proceed to Phase 9.2 (Coordinate-Aware BNS Extraction & Chunker Design) when authorized.
