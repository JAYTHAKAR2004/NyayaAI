# NyayaAI — Phase 9.6.3: Section-Aware Retrieval and Legal Relevance Audit

| Metadata | Value |
|---|---|
| **Audit Scope** | Read-only audit of BNS retrieval & RAG selection (`feature/bns-corpus-v1`, baseline `132e7a7`) |
| **Corpus Audited** | `backend/data/legal_corpus/bns/bns_chunks.jsonl` (`450` chunks across `358` sections, `20` chapters) |
| **Modules Inspected** | `bns_retriever.py`, `bns_rag_service.py`, `bns_chunker.py`, `models.py`, `endpoints/bns.py`, `test_bns_retriever.py`, `bns_extraction_report.md`, `bns_retrieval_report.md` |
| **Status** | Audit Complete — **Awaiting Approval Before Implementation** |

---

## 1. Root-Cause Analysis (Test Case 1 & Observed Retrieval Failures)

Replaying Test Case 1 offline through `BNSRetriever.retrieve(..., top_k=5)` reproduced the reported failure identically (`primary_section='324'`, `related_sections=['326', '354', '143', '353']`, top hit `bns_2023_s324_c02_c3492d9562281f55`, **with `324(1)` omitted**). Analysis of `_score_and_rank_chunks()`, `_select_top_k_hits()`, and `_analyze_bns_query()` in `backend/app/rag/retrieval/bns_retriever.py` isolated five compounding root causes:

### RC-1: One-Chunk-Per-Section Bottleneck in `_select_top_k_hits()`
- In `bns_retriever.py#L1061-L1088`, whenever `len(analyzed.explicit_section_numbers) != 1` (which covers **all** natural-language and scenario queries that do not name a single section explicitly), `_select_top_k_hits()` executes a two-pass loop.
- **Pass 1** enforces `if sec in seen_sections: continue`, taking **at most one chunk per distinct section** until `len(selected) >= top_k` (`top_k=5`).
- In Test Case 1, all three Section 324 chunks actually ranked **#1, #2, and #3** in `scored` (`c02` = `152.08`, `c00` = `141.04`, `c01` = `119.60`). Because 5+ distinct sections cleared the candidate filter, Pass 1 filled all 5 slots (`324`, `326`, `354`, `143`, `353`) and returned immediately. **Pass 2 never ran**, dropping `bns_2023_s324_c00_48b43ebc966d27cd` (subsection `324(1)`, definition/ingredients + Explanations 1–2) and `bns_2023_s324_c01_9c598041af0f8c50` (Illustrations `(a)`–`(h)`).

### RC-2: Asymmetric Intent Detection Favoring Punishment Over Ingredients & Exact Text
- `_analyze_bns_query()` detects `wants_punishment` (`punishment`, `punishments`, `punish`, `penalty`, `sentence`, `imprisonment`) and boosts chunks with `"shall be punished with"` by `+18.0`, while penalizing `illustration_block` by `-12.0` (`#L979-L985`).
- Conversely, `"essential"`, `"ingredients"`, `"elements"`, `"retrieve"`, `"exact"`, `"statutory"`, and `"text"` trigger **no ingredient or exact-text coverage rule**. Even though `324(1)` (`c00`) had a **higher raw BM25 score** (`20.0370` vs. `19.0787` for `c02`), the `+18.0` punishment bonus pushed `c02` (`152.08`) ahead of `c00` (`141.04`), and RC-1 evicted `c00` completely.

### RC-3: Polluted `specific_tokens`, Possessive Token Splits, and Unconstrained Common-Noun Title Matching
- In Test Case 1, `_analyze_bns_query()` retained `19` tokens in `specific_tokens`:
  `('deliberately', 'breaks', 'person', 's', 'boundary', 'wall', 'causing', 'financial', 'damage', 'mischief', 'essential', 'ingredients', 'punishment', 'retrieve', 'exact', 'statutory', 'text', 'cite', 'relevant')`.
- Three tokenization/vocabulary flaws directly enabled false positives:
  1. **Possessive apostrophe split:** `"person's"` tokenized via `[a-z0-9]+` into `'person'` and `'s'`. Single-character `'s'` entered both `specific_tokens` and `substantive_query_tokens`, matching other sections containing `'s'`!
  2. **Prompt-meta words not stripped:** Request directives (`retrieve`, `exact`, `statutory`, `text`, `cite`, `relevant`, `essential`, `ingredients`, `causing`, `financial`) remained in `substantive_query_tokens`.
  3. **Generic entity noun `"person"` treated as a substantive offence concept:** Because `"person"` is absent from `_GENERIC_BNS_QUERY_BOILERPLATE` and `_SUBSTANTIVE_MODIFIER_WORDS`, sections whose titles merely contain the word `"person"` received `direct_title_overlap = {'person'}`, triggering `tier = 2` (`title_partial_match`, `+14 + 3 = +17`), `+12` (`direct_title_overlap`), `+6` (`substantive_doc_overlap`), plus `+18` if `"shall be punished with"` appears in body text (`~+53` bonus before BM25).
- This directly explains the Test Case 1 false positives observed in `bns_retriever`:
  - **Rank #3 — Section 354** (*Act caused by inducing **person** to believe that he will be rendered an object of Divine displeasure.*, score `71.75`, BM25 `8.25`, `title_overlap=['person']`, `body_overlap=['causing', 'person', 's']`).
  - **Rank #4 — Section 143** (*Trafficking of **person**.*, score `71.16`, BM25 `9.16`, `title_overlap=['person']`, `body_overlap=['person', 's']`) — actually outranked **Section 325** (*Mischief by killing or maiming animal*, score `64.52`, BM25 `10.02`, which matched `title_overlap=['mischief']`)!
  - **Rank #5 — Section 353** (*Statements conducing to public **mischief**.*, score `70.96`, BM25 `8.96`, `title_overlap=['mischief']`) — a lexical homonym trap (`"public mischief"` under Chapter XIX false statements/rumours rather than property mischief under Chapter XVII).

### RC-4: Score Inflation & Lack of Secondary-Section Relevance Filtering
- With additive bonuses of `+14` to `+75+`, weak candidates reach scores of `42–74` cleanly above `min_relevance_score = 4.0`, rendering `4.0` ineffective for filtering secondary candidates.
- There is **no relative score floor**, **no minimum lexical overlap gate for secondary sections**, and **no `top_k` padding protection**:
  - Even on explicit single-section queries such as `"Explain Section 106(2) and hit and run liability under BNS."` (`TC_106_2`), `top_k=5` returned `primary_section='106'` (`316.17`) alongside completely unrelated `related_sections=['193', '8', '53']` (`bm25 ~ 6.0`, score `~42.5`) solely because nothing stopped weak candidates from occupying slots `2..5`.
  - Similarly, on a clean Criminal Intimidation query (`TC_351_scenario`), `351` (`161.60`) was accompanied by `354` (`103.35`), `232` (`79.37`), `355` (`74.89`), and `357` (`73.97`), even though `354` (Divine displeasure) and `355`/`357` are driven heavily by the token `"person"` / boilerplate overlap rather than core relevance.

### RC-5: Downstream `BNSRAGService` Context & Citation Coupling
- `BNSRAGService.answer_question()` (`backend/app/services/bns_rag_service.py#L526-L529`) passes **all** hits in `retrieval.results` identically to `_hit_to_citation()` and `_format_bns_chunk_context()`, without separating primary statutory text assembly from optional related provisions or checking whether a multi-chunk `primary_section` is missing its opening definition chunk (`chunk_index == 0`).

---

## 2. Current Retrieval Flow

```text
User Question (POST /api/v1/bns/ask, top_k=5 default)
  └─> BNSRAGService.answer_question()
        └─> BNSRetriever.retrieve(clean_question, top_k=5)
              ├─> _analyze_bns_query():
              │     ├─ Extract explicit Section/Subsection/Clause refs (stripping IPC/CrPC/BNSS/BSA refs)
              │     ├─ Tokenize lowercased alphanumerics -> only drop _ENGLISH_STOPWORDS + _GENERIC_BNS_QUERY_BOILERPLATE
              │     └─ Expand _LEGAL_TERM_SYNONYMS + set wants_punishment / wants_definition
              ├─> _score_and_rank_chunks():
              │     ├─ Guard non-BNS-only queries & missing explicit sections (>358 / 24A)
              │     ├─ Score every chunk: BM25 + substantive_doc_overlap*6 + direct_title_overlap*12 + tier bonuses (14..260)
              │     └─ Filter non-explicit chunks only with weak gates (single shared noun like "person" passes!)
              ├─> _select_top_k_hits():
              │     ├─ If len(explicit_section_numbers) == 1: keep target section's chunks first, then backfill others up to top_k
              │     └─ ELSE (all NL queries): Pass 1 caps 1 chunk per distinct section up to top_k -> drops 324(1) & 324 Illustrations!
              └─> Return BNSRetrievalResult(primary_section=hits[0].section_number, related_sections=unique(hits[1:]))
        └─> Build single relevance gate check (`retrieval.relevance_score < 4.0`)
        └─> Format ALL hits into `LEGAL CONTEXT` & `citations` -> single LLM call -> JSON/prose parse + 106(2) check
```

---

## 3. Chunk and Metadata Findings (Verified Read-Only Against `bns_chunks.jsonl`)

All Section 324 chunks **already exist intact** in `backend/data/legal_corpus/bns/bns_chunks.jsonl` (`450` total chunks, `318` `section_full`, `40` multi-chunk sections totaling `132` chunks). **No corpus rebuild or schema modification is needed** to resolve Test Case 1:

### Section 324 (*Mischief.*, Chapter XVII, Pages 88–89) — All 3 Existing Chunks
| `chunk_index` | `chunk_id` | `chunk_type` | `subsection_number` | Chars | Statutory Coverage Verified in Corpus |
|---:|---|---|---|---:|---|
| `0` | `bns_2023_s324_c00_48b43ebc966d27cd` | `subsection_block` | `"1"` | `850` | Heading `324. Mischief.`, **`324. (1)` definition/ingredients**, `Explanation 1`, `Explanation 2` |
| `1` | `bns_2023_s324_c01_9c598041af0f8c50` | `illustration_block` | `"1"` | `1,348` | Illustrations `(a)` through `(h)` illustrating mischief |
| `2` | `bns_2023_s324_c02_c3492d9562281f55` | `section_continuation` | `None` | `1,272` | Subsections **`(2)`** (basic mischief, 6 months), **`(3)`** (Govt/local property, 1 yr), **`(4)`** (loss ₹20k–<1L, 2 yrs), **`(5)`** (loss ≥₹1L, 5 yrs), **`(6)`** (preparation causing death/hurt/restraint, 5 yrs + fine) |

### Section 329 (*Criminal trespass and house-trespass.*, Page 90) & Section 351 (*Criminal intimidation.*, Pages 97–98)
- **Section 329 (`1` chunk):** `bns_2023_s329_c00_77a1f402e57d7d6e` (`section_full`, `1,235` chars) — contains `(1)` criminal trespass, `(2)` house-trespass + `Explanation`, `(3)` criminal trespass punishment (up to 3 months / ₹5,000), `(4)` house-trespass punishment (up to 1 year / ₹5,000).
- **Section 351 (`1` chunk):** `bns_2023_s351_c00_eea52080d12267c6` (`section_full`, `1,785` chars) — contains `(1)` definition + `Explanation` + `Illustration`, `(2)` base punishment (up to 2 yrs), `(3)` threat of death/grievous hurt/fire/unchastity (up to 7 yrs), `(4)` anonymous communication (+2 yrs).

### Metadata Structural Observations Across Corpus
- `subsection_number` is populated cleanly when a chunk maps to a single subsection (e.g., `c00` has `subsection_number="1"`), and is `None` when a `section_continuation` merges `(2)–(6)` (`c02`).
- `_chunks_by_section` in `BNSRetriever` already indexes **every chunk of each section in exact ascending `chunk_index` order**, including all `40` multi-chunk sections (`2`, `3`, `8`, `19`, `30`, `46`, `63`, `64`, `100`, `101`, `111`, `113`, `117`, `127`, `129`, `140`, `143`, `189`, `193`, `196`, `212`, `217`, `227`, `249`, `253`, `294`, `303`, `308`, `309`, `314`, `316`, `317`, `318`, `324`, `326`, `330`, `331`, `335`, `353`, `356`).
- Every chunk preserves full provenance (`chapter_number`, `chapter_title`, `source_page_start`, `source_page_end`, `gazette_identifier`, `source_sha256`), enabling primary-section assembly directly from `self._chunks_by_section[primary_section]` without re-chunking.

---

## 4. Proposed Section-Aware Retrieval Architecture

Replace flat `top_k` distinct-section selection with a **two-stage Section-Aware Primary Assembly + Filtered Related Selection** pipeline inside `BNSRetriever`, surfaced cleanly through `BNSRAGService`:

### Stage A — Intent & Clean Query Analysis (`_AnalyzedBNSQuery`)
1. **Normalize possessives & single-letter noise before tokenizing:** strip `'s` / `’s` suffixes (`"person's"` -> `"person"`), ignore single-character alphabetic tokens (`len == 1` alpha) unless part of an explicit clause reference (`2(1)(a)`).
2. **Add missing legal intents:**
   - `wants_ingredients`: `{"ingredient", "ingredients", "element", "elements", "essential", "essentials", "requisite", "requisites", "condition", "conditions", "constitute", "constitutes"}`
   - `wants_exact_text`: `{"exact", "verbatim", "wording", "text", "statutory", "bare", "quote", "cite"}`
   - `is_comparative`: `{"difference", "compare", "comparison", "distinguish", "versus", "vs"}` or `"between X and Y"` or `len(explicit_section_numbers) >= 2`.
3. **Separate narrative/prompt boilerplate from offence subjects:**
   - Move prompt instructions (`retrieve`, `exact`, `statutory`, `text`, `cite`, `relevant`, `essential`, `ingredients`, `elements`, `requisite`, `requisites`, `conditions`) out of `substantive_query_tokens`.
   - Create a `_GENERIC_LEGAL_ENTITIES` set (`person`, `persons`, `people`, `individual`, `party`, `public`, `property`, `act`, `injury`, `damage`, `loss`, `causing`, `financial`, `boundary`, `wall`, `neighbour`, etc. or narrow down entity nouns `person`, `persons`, `anyone`, `anybody`, `human`, `man`, `woman`, `someone`, `another`) that **cannot independently trigger `tier=2 title_partial_match`** unless the query has NO more-specific legal concept or the chunk also matches a non-entity concept/BM25 threshold.

### Stage B — Two-Stage Candidate Selection & Primary Section Completion
1. **Determine Primary Section (`primary_sec`)** from top-ranked candidates in `scored` (strictly preserving Tier 4 exact section -> Tier 3 exact title -> Tier 2 title concept -> strong BM25).
2. **Primary Section Assembly Policy:**
   - If the query is **not** a targeted single-subsection lookup (e.g., it asks for `"Section 303(2)"` or `"Section 2(28)"` specifically — preserve subsection focus so `test_exact_title_and_subsection_retrieval` and `test_murder_theft...` (`303(2)`) stay unchanged!) AND either:
     - `is_comparative` is False and `primary_sec` has multiple chunks in `_chunks_by_section[primary_sec]`, AND (`wants_ingredients` or `wants_exact_text` or `wants_definition` or general scenario/explanation query),
     - Retrieve **supporting chunks of `primary_sec`** in statutory `chunk_index` order:
       - Always include **`c00` (definition/intro/subsection `(1)`) + relevant punishment/continuation chunks** (`c02`, etc.) for non-comparative multi-chunk sections (cap at e.g. `4–6` primary statutory chunks; include `illustration_block` only when space remains or when `illustration` / example / exact text is requested, avoiding giant illustration blocks on unrelated sections unless requested). Note for `Section 2` (`Definitions`), preserve existing top-k explicit behavior (`0..4` sequential chunks).
       - Crucially: **Primary-section chunk expansion must NOT be starved by `top_k=5` when `top_k` is meant for distinct related sections**, OR `BNSRetrievalResult` / `_select_top_k_hits()` should allocate dedicated slots to primary chunks first (`[324 c00, 324 c02, 324 c01]`) while capping `related_sections` separately after strict filtering!
   - If `is_comparative` is True (e.g., `"Explain the difference between robbery and dacoity."`):
     - Keep top distinct comparative sections at Ranks #1 and #2 (`309` and `310`), then include supporting chunks if relevant.

### Stage C — Primary vs. Related Context Separation in `BNSRAGService`
- Format LLM context explicitly into two labeled blocks:
  1. `[PRIMARY STATUTORY PROVISION — ALL RETRIEVED CHUNKS]` (ordered by `chunk_index`, guarantees `324(1)` + `324(2)-(6)` are both read cleanly).
  2. `[GENUINELY RELATED PROVISIONS]` (only if any passed Stage 5 filtering; otherwise omitted completely).
- In `BNSRAGService`, preserve **low-score honesty**: if `retrieval.has_sufficient_context` is False due to weak BM25 (`insufficient_bns_relevance`), explicitly state that retrieval could not establish sufficient grounded BNS match — **never** claim `"this provision does not exist in BNS"` (reserve non-existence messages strictly for explicit out-of-range section requests `not in 1..358`).
- Preserve **106(2) `NOT_IN_FORCE`** inspection across **all** selected chunks (any primary/related hit triggering `106(2)` escalates warning + `not_in_force` status fail-safely).

---

## 5. Relevance-Filtering Strategy (Eliminating Irrelevant `related_sections`)

To prevent false positives such as Sections `354`, `143`, `353`, `193`, `8`, `53` from entering `related_sections`:

1. **Block Generic-Entity-Only `title_partial_match`:**
   - A candidate section must never qualify for `title_partial_match` or `direct_title_overlap` solely on generic entity nouns (`person`, `woman`, `man`, `child`, `act`, `causing`, `injury`, `damage`, `loss`). Require at least one non-generic offence/legal subject overlap in title or strong domain BM25. (This immediately eliminates `#3 354`, `#4 143`, `#6 315`, `#7 68`, `#8 198`, `#10 232`, `#11 187`, `#13 26`, `#14 255`, `#15 262` in Test Case 1!)
2. **Same-Chapter & Offence-Family Coherence + Title Specificity:**
   - Guard against homonyms like Section `353` (*Statements conducing to **public mischief***, Chapter XIX) polluting Section `324` (*Mischief*, Chapter XVII):
     - Require queries with an unquoted offence keyword `"mischief"` (without `"statement"`, `"rumour"`, `"false"`, `"alarming"`, `"electronic"`, `"public"`) not to promote `"public mischief"` (`353`) on partial title match ahead of property mischief provisions (`325`–`328`).
3. **Dual Threshold for Related Sections (Relative Score Ratio + Raw BM25 Floor):**
   - Retain `min_relevance_score = 4.0` for primary abstention (backward-compatible), while requiring any **secondary/related** section `S != primary_section` to satisfy:
     - Raw BM25 score `>= min_related_bm25` (e.g., `>= 8.0` for natural-language queries unless `S` is explicitly requested or in `is_comparative`), **AND**
     - Relative score ratio: `score(S) >= 0.45 * score(primary_top_hit)` (or explicit Chapter sibling / multi-offence secondary signal).
   - For **explicit single-section lookups** (`len(explicit_section_numbers) == 1`, e.g., `"Explain Section 106(2)..."`), **suppress unrequested `related_sections` by default** (`return []` unrelated sections unless another section was also explicitly requested or high-confidence concept match clears strict threshold), fixing `TC_106_2` pulling `193`, `8`, `53`!
4. **Preserve Genuine Multi-Offence & Cross-Section Scenarios:**
   - When a query describes **two distinct offences** (e.g., breaking boundary wall + threatening complainant with death -> Mischief `324` + Criminal Intimidation `351`, or Theft `303` vs Robbery `309` vs Dacoity `310`, or Murder `103` + Murder definition `101`, or Culpable Homicide `100` + `102`/`105`): both sections share genuine non-generic offence subject tokens and strong BM25 scores, so both pass cleanly!

---

## 6. Twenty-Scenario Evaluation Design (Proposed Offline Benchmark)

*Note: Queries below are designed for offline retrieval & mocked-LLM evaluation against `bns_chunks.jsonl` without live Gemini calls.*

| # | Category | Test Query | Expected Primary | Expected Key Subsections / Chunks | Must Exclude / Invariant Check |
|---:|---|---|---|---|---|
| 1 | **324 Scenario (TC-1)** | `"Someone deliberately breaks another person's boundary wall, causing financial damage. What is the applicable BNS provision for mischief? Explain its essential ingredients and punishment. Retrieve the exact statutory text and cite the relevant section."` | `324` | Both `c00` (`324(1)` + Expl. 1–2) & `c02` (`324(2)–(6)`) | Exclude `354`, `143`, `353`; must include `324(1)` |
| 2 | **324 Ingredients** | `"What are the essential ingredients and Explanations of mischief under BNS?"` | `324` | `324(1)` (`c00`), `Explanation 1`, `Explanation 2` | Exclude `354`, `143` |
| 3 | **324 Punishment Tiers** | `"What is the punishment for mischief under BNS based on property damage value of fifty thousand or two lakh rupees?"` | `324` | `324(2)–(5)` (`c02`) + `324(1)` (`c00`) context | Must preserve ₹20k–<1L (`324(4)`) vs ≥₹1L (`324(5)`) |
| 4 | **324 Illustrations** | `"Give statutory examples and illustrations of mischief under BNS Section 324, such as flooding an ice-house or burning a valuable security."` | `324` | `c01` (`illustration_block`) + `c00` | Must retrieve Illustrations `(a)–(h)` |
| 5 | **324 vs 326 Aggravated** | `"Someone sets fire to a warehouse with explosive substance to destroy property. Which BNS mischief provision applies?"` | `326` | `326(g)` (`c02` + `c00`) | `324` allowed as related foundational definition; exclude `354`/`143` |
| 6 | **353 False-Positive Check** | `"Someone spreads fake news and alarming rumours online causing fear among the public. Which BNS section applies?"` | `353` | `353(1)` / `353(2)` | Must NOT confuse with property mischief `324` |
| 7 | **329 Scenario (Trespass)** | `"A person enters another's fenced agricultural plot unlawfully to intimidate the occupant. Explain criminal trespass and its ingredients under BNS."` | `329` | `329` (`section_full`: `(1)`, `(3)`) | Exclude `354`/`143` person-noun noise |
| 8 | **329 House-Trespass** | `"Someone enters a residential house used as a human dwelling without permission to insult the family. What are the ingredients and punishment under BNS?"` | `329` | `329(1)`, `329(2)`, `Explanation`, `329(4)` | Related may include `330`/`331`/`332`; exclude unrelated sections |
| 9 | **329 Exact Text** | `"Retrieve the exact statutory text of Section 329 of BNS regarding criminal trespass and house-trespass."` | `329` | `bns_2023_s329_c00_77a1f402e57d7d6e` | Exact single-section return (`related_sections == []` or relevant only) |
| 10 | **329 Aggravated (330/331)** | `"A person breaks into a locked house at night by forcing open the door to commit an offence."` | `330` or `331` | House-breaking / lurking house-trespass (`330`/`331`/`332`) | `329` permitted as related; no unrelated person-noun hits |
| 11 | **351 Scenario (Intimidation)** | `"Someone threatens to burn another person's shop unless they withdraw a civil case. Explain criminal intimidation, ingredients and punishment under BNS."` | `351` | `351` (`section_full`: `(1)`, Illustration, `(2)`, `(3)`) | Exclude `354`, `355`, `357` noise unless justified |
| 12 | **351 Death Threat** | `"A person threatens to kill another or cause grievous hurt if money is not paid. What is the punishment for criminal intimidation under BNS?"` | `351` | `351(1)` + `351(3)` (7 yrs punishment) | Exclude unrelated `354` |
| 13 | **351 Anonymous Threat** | `"What is the additional punishment for criminal intimidation by anonymous communication under BNS Section 351(4)?"` | `351` | `351(4)` (`bns_2023_s351_c00_eea52080d12267c6`) | `related_sections == []` |
| 14 | **Multi-Offence Scenario** | `"A neighbour trespasses onto another's courtyard, demolishes a boundary wall causing loss, and threatens to kill the owner."` | `324` / `329` / `351` | Co-retrieval spanning Mischief (`324`), Criminal trespass (`329`), Criminal intimidation (`351`) | Top hits cover all three distinct offences without padding |
| 15 | **106(2) Commencement Guard** | `"Explain Section 106(2) and liability for rash driving causing death when driver escapes without reporting."` | `106` | `bns_2023_s106_c00_0eb0b03de9b98f43` | `commencement_status == 'not_in_force'`, `S.O. 850(E)` warning, zero `193`/`8`/`53` noise |
| 16 | **Comparative (Regression)** | `"Explain the difference between robbery and dacoity under BNS."` | `309` or `310` | Both `309` and `310` in top 2 hits | Preserve existing `test_bns_retriever.py` invariant `{309, 310}` |
| 17 | **Negative — Off-Corpus** | `"How do I file an FIR under BNSS Section 173 or IPC Section 427?"` | `None` | Empty hits (`has_sufficient_context=False`) | Strict non-BNS abstention; zero cross-statute substitution |
| 18 | **Negative — Nonexistent Sec** | `"Explain Section 24A and Section 999 of BNS."` | `None` | Empty hits (`abstention_reason='requested_section_not_found'`) | Strict abstention |
| 19 | **Negative — Non-Legal** | `"How to bake bread at home?"` | `None` | Empty hits (`abstention_reason='insufficient_bns_relevance'`) | Strict abstention |
| 20 | **Ambiguous Low-Signal** | `"What happens if someone causes trouble to a person?"` | `None` (abstain) or explicit low-confidence clarification | Abstain rather than returning arbitrary `"person"` sections | **Must NOT claim "no such provision exists"**; state insufficient specific facts/terms |

---

## 7. Risks and Backward-Compatibility Considerations

1. **Preserving Existing Passing Tests (`test_bns_retriever.py`, `test_bns_rag_service.py`, `test_bns_api.py`):**
   - `"What is the punishment for theft?"` asserts `theft.results[0].subsection_number == "2"` (`303(2)`): if `c00` were unconditionally placed at index `0` ahead of `c01` (`303(2)`), that test would fail. **Mitigation:** keep highest-relevance matched chunk at `results[0]` (or boost `c00` ONLY to rank #1/#2 alongside `c02` without displacing `303(2)` from rank #1 on explicit `"punishment for theft"` queries).
   - `"Explain the difference between robbery and dacoity."` asserts `{results[0].section_number, results[1].section_number} == {"309", "310"}`. **Mitigation:** `is_comparative` keeps one chunk per distinct matching section first at ranks #1–#2.
   - `"What is the punishment for murder under BNS?"` asserts `"101" in murder.related_sections`, and `"Which BNS section concerns culpable homicide?"` asserts `"105" in ch.related_sections or "102" in ch.related_sections`. **Mitigation:** verify relative ratio cutoff (`0.45` vs `0.50`) still preserves `101` (`103.48` vs `148.76` = `0.70`) and `102` (`76.05` vs `138.56` = `0.55`), while still filtering `354`/`143` noise!
   - `"What does Section 2 define?"` asserts `[hit.chunk_index for hit in res_sec2.results] == [0, 1, 2, 3, 4]`. **Mitigation:** retain exact sequential behavior for explicit whole-section lookups.
2. **Token Budget / LLM Context Growth:**
   - Expanding all chunks of a multi-chunk `primary_section` (like Section 324's 3 chunks totaling `3,470` chars) could enlarge prompts on very large sections (e.g., Section 2's 9 chunks or Section 303 with its 4,148-char illustration chunk). **Mitigation:** cap automatic sibling-chunk expansion per primary section (e.g., prioritize `section_intro`/`subsection_block` + `section_continuation` before `illustration_block`, capping automatic primary-section expansion unless exact/illustration intent is detected or `top_k` permits).
3. **Abstention Phrasing Precision:**
   - Guard against conflating `insufficient_bns_relevance` with `"section does not exist"`. Only `requested_section_not_found` (when an explicit numeric BNS section lookup fails outside `1..358`) may state that the section is absent from the indexed corpus.
4. **Constitutional / Execution-Lock Isolation:**
   - All changes stay strictly inside `bns_retriever.py`, `bns_rag_service.py`, and their offline tests; `bns_chunks.jsonl`, Constitution RAG, ChromaDB, PostgreSQL, and execution locks (`PHASE_2B_LIVE_EXECUTION_ENABLED=False`, `CLI_LIVE_CLIENT_WIRING_ENABLED=False`) remain untouched.

---

## 8. Recommended Implementation Sequence (Next Phase — Pending Approval)

1. **Step 1 — Query Analyzer & Token Hygiene (`bns_retriever.py`):**
   - Strip `'s`/`’s` possessives and single-letter non-clause alpha tokens.
   - Add `wants_ingredients`, `wants_exact_text`, and `is_comparative` intent flags.
   - Move prompt directives (`retrieve`, `exact`, `statutory`, `text`, `cite`, `relevant`, `essential`, `ingredients`, `elements`) into boilerplate and isolate generic entity nouns (`person`, `persons`, `anyone`, `someone`, `another`, `causing`, `injury`, `loss`, `damage`) from triggering `title_partial_match`.
2. **Step 2 — Scoring Calibration & Secondary Relevance Filter (`bns_retriever.py`):**
   - Add relative score ratio + minimum raw BM25 floor for unrequested `related_sections`, suppress incidental `related_sections` on single explicit section queries (`106`, `103`), and eliminate `"public mischief"` (`353`) cross-chapter noise on property mischief queries.
3. **Step 3 — Section-Aware Primary Chunk Assembly (`bns_retriever.py`):**
   - For non-comparative natural-language/scenario queries targeting a multi-chunk `primary_section` (like Section 324), co-retrieve the missing definition/ingredient opening chunk (`c00`) alongside the punishment/continuation chunk (`c02`) (and `c01` when illustrations/exact text are requested), without violating `303(2)`, `Sec 2`, or `309 vs 310` comparative contracts.
4. **Step 4 — Structured Primary vs. Related Context Grouping (`bns_rag_service.py`):**
   - Group `PRIMARY STATUTORY PROVISION` vs. `RELATED PROVISIONS` explicitly in `user_prompt` and audit abstention wording so low scores report insufficient query relevance rather than non-existence.
5. **Step 5 — Offline 20-Scenario Benchmark & Regression Tests (`backend/tests/`):**
   - Implement the 20-scenario evaluation suite in `test_bns_retriever.py` / `test_bns_rag_service.py` (strictly offline with mocked LLM) and verify zero regressions across existing BNS, Constitution, and Complaint tests.
