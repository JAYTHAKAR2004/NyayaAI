# Indian Constitution PDF Structural Audit Report

- **Source PDF:** `data\legal_docs\constitution.pdf`
- **Total PDF Pages Processed:** 402
- **Parts Detected:** 26
- **Chapters Detected:** 23
- **Unique Articles Detected:** 505 (Total detections: 505)
- **Active Articles:** 471
- **Omitted Articles Detected:** 34
- **Repealed Articles Detected:** 0
- **Inserted Articles Detected:** 111
- **Substituted Original Articles Detected:** 22
- **Schedules Detected:** 12
- **Appendices Detected:** 3
- **Unclassified Pages:** 0

> **Validation Caveat:** Absence of duplicate Article numbers does not by itself guarantee 100% extraction accuracy. Inspect `manual_review_candidates.csv` and the validation findings below to verify uncertain headings, page boundaries, and editorial statuses.

---

## 1. Document Regions

| Region | PDF Start Page | PDF End Page | Page Count |
| :--- | ---: | ---: | ---: |
| Cover | 1 | 1 | 1 |
| Preface | 2 | 2 | 1 |
| Abbreviations | 3 | 3 | 1 |
| Contents | 4 | 31 | 28 |
| Preamble | 32 | 32 | 1 |
| Main Constitution | 33 | 283 | 251 |
| Schedules I–XII | 284 | 381 | 98 |
| Appendices I–III | 382 | 402 | 21 |

## 2. Constitutional Parts (I–XXII)

| Part | Title | PDF Pages | Omitted | Chapters | Articles Count |
| :--- | :--- | :--- | :---: | :--- | ---: |
| Part I | THE UNION AND ITS TERRITORY | 33–34 | No | — | 5 |
| Part II | CITIZENSHIP | 35–36 | No | — | 7 |
| Part III | FUNDAMENTAL RIGHTS | 37–51 | No | — | 30 |
| Part IV | DIRECTIVE PRINCIPLES OF STATE POLICY | 52–55 | No | — | 20 |
| Part IVA | FUNDAMENTAL DUTIES | 56–56 | No | — | 1 |
| Part V | THE UNION | 57–100 | No | I, II, III, IV, V | 107 |
| Part VI | THE STATES 1*** | 101–141 | No | I, II, III, IV, V, VI | 90 |
| Part VII | [The States in Part B of the First Schedule]. | 142–142 | Yes | — | 0 |
| Part VIII | 1[THE UNION TERRITORIES] | 143–149 | No | — | 8 |
| Part IX | THE PANCHAYATS | 150–157 | No | — | 16 |
| Part IXA | THE MUNICIPALITIES | 158–167 | No | — | 18 |
| Part IXB | THE CO-OPERATIVE SOCIETIES | 168–173 | No | — | 13 |
| Part X | THE SCHEDULED AND TRIBAL AREAS | 174–175 | No | — | 2 |
| Part XI | RELATIONS BETWEEN THE UNION AND THE STATES | 176–182 | No | I, II | 22 |
| Part XII | FINANCE, PROPERTY, CONTRACTS AND SUITS | 183–201 | No | I, II, III, IV | 42 |
| Part XIII | TRADE, COMMERCE AND INTERCOURSE WITHIN THE TERRITORY OF INDIA | 202–203 | No | — | 7 |
| Part XIV | SERVICES UNDER THE UNION AND THE STATES | 204–213 | No | I, II | 17 |
| Part XIVA | TRIBUNALS | 214–216 | No | — | 2 |
| Part XV | ELECTIONS | 217–219 | No | — | 7 |
| Part XVI | SPECIAL PROVISIONS RELATING TO CERTAIN CLASSES | 220–233 | No | — | 19 |
| Part XVII | OFFICIAL LANGUAGE | 234–238 | No | I, II, III, IV | 11 |
| Part XVIII | EMERGENCY PROVISIONS | 239–249 | No | — | 10 |
| Part XIX | MISCELLANEOUS | 250–258 | No | — | 10 |
| Part XX | AMENDMENT OF THE CONSTITUTION | 259–260 | No | — | 1 |
| Part XXI | 1[TEMPORARY, TRANSITIONAL AND SPECIAL PROVISIONS] | 261–282 | No | — | 36 |
| Part XXII | Part XXII | 283–283 | No | — | 4 |

## 3. Schedules (I–XII)

| Schedule | Referenced Articles | PDF Pages | Internal Sections Detected |
| :--- | :--- | :--- | ---: |
| First Schedule (I) | [Articles 1 and 4] | 284–293 | 4 |
| Second Schedule (II) | [Articles 59(3), 65(3), 75(6), 97, 125, 148(3), 158(3), 164 (5), 186 and 221] | 294–299 | 2 |
| Third Schedule (III) | [Articles 75(4), 99, 124(6), 148(2), 164(3), 188 and 219] | 300–303 | 0 |
| Fourth Schedule (IV) | [Articles 4(1) and 80(2)] | 304–306 | 1 |
| Fifth Schedule (V) | [Article 244(1)] | 307–310 | 6 |
| Sixth Schedule (VI) | [Articles 244(2) and 275(1)] | 311–340 | 17 |
| Seventh Schedule (VII) | (Article 246) | 341–355 | 13 |
| Eighth Schedule (VIII) | [Articles 344(1) and 351] | 356–357 | 0 |
| Ninth Schedule (IX) | (Article 31B) | 358–375 | 7 |
| Tenth Schedule (X) | [Articles 102(2) and 191(2)] | 376–379 | 6 |
| Eleventh Schedule (XI) | (Article 243G) | 380–380 | 2 |
| Twelfth Schedule (XII) | (Article 243W) | 381–381 | 2 |

## 4. Appendices (I–III)

| Appendix | Title | PDF Pages | Internal Headings |
| :--- | :--- | :--- | ---: |
| Appendix I | THE CONSTITUTION (ONE HUNDREDTH AMENDMENT) | 382–400 | 5 |
| Appendix II | 1THE CONSTITUTION (APPLICATION TO JAMMU AND KASHMIR) | 401–401 | 1 |
| Appendix III | 1DECLARATION UNDER ARTICLE 370(3) OF THE CONSTITUTION | 402–402 | 1 |

## 5. Missing, Omitted, Inserted & Substituted Breakdown

- **Expected Active Base Articles (1–395) Not Detected:** None
- **Known Omitted Base Articles Absent From PDF (no standalone heading):** 238
- **Omitted Articles Detected in PDF (34):** 2A, 31, 31D, 32A, 131A, 144A, 226A, 228A, 232, 242, 257A, 259, 268A, 272, 278, 291, 306, 314, 329A, 359A, 362, 379, 380, 381, 382, 383, 384, 385, 386, 387, 388, 389, 390, 391
- **Repealed Articles Detected in PDF (0):** None
- **Inserted Articles Detected (111):** 2A, 21A, 31A, 31B, 31C, 31D, 32A, 39A, 43A, 43B, 48A, 51A, 124A, 124B, 124C, 131A, 134A, 139A, 144A, 224A, 226A, 228A, 233A, 239A, 239AA, 239AB, 239B, 243A, 243B, 243C, 243D, 243E, 243F, 243G, 243H, 243I, 243J, 243K, 243L, 243M, 243N, 243O, 243P, 243Q, 243R, 243S, 243T, 243U, 243V, 243W, 243X, 243Y, 243Z, 243ZA, 243ZB, 243ZC, 243ZD, 243ZE, 243ZF, 243ZG, 243ZH, 243ZI, 243ZJ, 243ZK, 243ZL, 243ZM, 243ZN, 243ZO, 243ZP, 243ZQ, 243ZR, 243ZS, 243ZT, 244A, 246A, 257A, 258A, 268A, 269A, 279A, 290A, 300A, 312A, 323A, 323B, 329A, 330A, 332A, 334A, 338A, 338B, 342A, 350A, 350B, 359A, 361A, 361B, 363A, 371A, 371B, 371C, 371D, 371E, 371F, 371G, 371H, 371-I, 371J, 372A, 378A, 394A
- **Substituted Original Articles Detected (22):** 33, 45, 71, 81, 85, 103, 150, 170, 174, 192, 220, 224, 226, 230, 239, 240, 270, 297, 298, 305, 370, 371

## 6. Validation & Manual-Review Findings

- **Unexpected Omitted Detections (not in reference list):** None
- **Known Omitted Articles Marked Active:** None
- **Duplicate Article Detections:** None
- **Sequence Anomalies:** None
- **Impossible Part Associations:** None
- **Uncertain Detections / Boundaries (0):**
  - None
- **Verified Manual-Review Accepted Articles (6):**
  - Article `31D` (PDF page 49, glued_footnote_superscript_stripped): Verified against PDF p.49: prefix '731D' has footnote marker 7; Art. 31D omitted by Constitution (Forty-third Amendment) Act, 1977, s. 2.
  - Article `32A` (PDF page 50, glued_footnote_superscript_stripped): Verified against PDF p.50: prefix '132A' has footnote marker 1; Art. 32A omitted by Constitution (Forty-third Amendment) Act, 1977, s. 3.
  - Article `268A` (PDF page 184, glued_footnote_superscript_stripped): Verified against PDF p.184: prefix '4268A' has footnote marker 4; Art. 268A omitted by Constitution (One Hundred and First Amendment) Act, 2016, s. 7.
  - Article `329A` (PDF page 219, glued_footnote_superscript_stripped): Verified against PDF p.219: prefix '3329A' has footnote marker 3; Art. 329A omitted by Constitution (Forty-fourth Amendment) Act, 1978, s. 36.
  - Article `330A` (PDF page 221, ascii_dot_hyphen_delimiter): Verified against PDF p.221: prefix '1[330A' has footnote marker 1; uses ASCII '.-' delimiter; active Art. 330A inserted by 106th Amendment Act, 2023.
  - Article `359A` (PDF page 248, glued_footnote_superscript_stripped): Verified against PDF p.248: prefix '3359A' has footnote marker 3; Art. 359A omitted by Constitution (Sixty-third Amendment) Act, 1989, s. 3.
- **Verified Manual-Review Rejected Candidates (2):**
  - PDF Page 88 (candidate `3`): Verified against PDF p.88: '3. The first proviso was omitted by s. 2, ibid.' is a footnote explaining the omitted proviso to Article 124, not an Article.
  - PDF Page 187 (candidate `4`): Verified against PDF p.187: '4. (w.e.f. 9-6-2000).' is a continuation line of the amendment footnote for omitted Article 272, not an Article.
- **Unverified Rejected Ambiguous Candidates:** 0
- **Footnote-Zone Review Candidates (Main Constitution):** 470 (All regions footnote-zone lines: 698)
- **Total Rows in `manual_review_candidates.csv`:** 478

- **Total Chapters Extracted:** 23
- **Total Article Entries Extracted:** 505
