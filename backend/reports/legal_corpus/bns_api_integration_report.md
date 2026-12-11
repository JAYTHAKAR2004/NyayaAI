# NyayaAI — Phase 9.5: BNS 2023 FastAPI Integration Report

| Field | Value |
|---|---|
| **Generated At (UTC)** | `2026-12-11T16:00:00Z` |
| **API Version Prefix** | `/api/v1` |
| **BNS Router Prefix / Tag** | `/bns` (`BNS 2023 Legal Assistant`) |
| **Authentication** | Existing `get_current_user` JWT dependency (`app.api.deps.get_current_user`) |
| **Database Persistence** | None (`0` PostgreSQL writes or migrations in this phase) |
| **Test Mode** | FastAPI `TestClient` with mocked `LLMProvider` (`MockLLM`) — **no live Gemini calls or real external HTTP server tests run** |

---

## 1. Files Created and Modified

### Created
1. `backend/app/api/v1/endpoints/bns.py` — Authenticated BNS endpoints (`POST /api/v1/bns/ask`, `GET /api/v1/bns/search`, `GET /api/v1/bns/sections/{section_number}`), lazy thread-safe cached retriever initialization (`@lru_cache(maxsize=1)` on `_load_shared_bns_retriever`), graceful missing-corpus `503` handling, sanitized error logging, and explicit Section 106 subsection-level commencement disclosure (`_build_subsection_commencement_breakdown`).
2. `backend/tests/test_bns_api.py` — FastAPI `TestClient` test suite (`10` test functions covering all `16` required scenarios) with offline `MockLLM`.
3. `backend/reports/legal_corpus/bns_api_integration_report.md` — This report.

### Modified
1. `backend/app/schemas/bns.py` — Added whitespace validation on `BNSQuestionRequest.question` (`@field_validator("question")`) returning HTTP `422` for whitespace-only inputs, plus `BNSSearchResponse`, `BNSSubsectionCommencementInfo`, and `BNSSectionDetailResponse`.
2. `backend/app/api/v1/router.py` — Registered `bns.router` cleanly alongside existing `health`, `auth`, `users`, `complaints`, `constitution`, and `legal_provisions` routers.

---

## 2. Exposed Endpoints & Architecture

OpenAPI schema verified cleanly with zero route collisions:
- **`POST /api/v1/bns/ask`** (`BNSQuestionRequest` -> `BNSRAGResponse`)
  - Authenticates via `get_current_user` (`401` when unauthenticated/invalid token).
  - Validates question length (`>= 2` non-whitespace chars, `<= 4000`), `top_k` (`1..20`), and `language` (`en | hi | gu`) with FastAPI `422`.
  - Uses shared `BNSRetriever` (not reloaded per request) via `get_bns_rag_service()`.
  - Returns honest abstention (`has_sufficient_context = False`, `citations = []`) with `0` LLM calls when retrieval is insufficient or external-statute-only (`IPC`/`CrPC`/`BNSS`).
  - Wraps `BNSRAGServiceError` into generic `503` while logging sanitized exception class chains via `sanitize_error_text(...)`.
- **`GET /api/v1/bns/search?q=...&limit=...`** (`BNSSearchResponse`)
  - Read-only offline BM25 search (`q`: `1..300` non-whitespace chars; `limit`: `1..25`).
  - Rejects empty/whitespace-only `q` with `422`.
  - Returns ranked `BNSCitation` hits with full Act, Chapter, Section/Subsection/Clause, Section title, PDF page, Chunk ID, `source_sha256`, and `commencement_status`.
- **`GET /api/v1/bns/sections/{section_number}`** (`BNSSectionDetailResponse`)
  - Exact offline lookup across Sections `1..358` (returning `404` for nonexistent or non-numeric sections like `999` or `bad`).
  - Reconstructs clean multi-chunk section text in `chunk_index` order (`chunks` retains individual `BNSCitation` metadata).
  - For **Section 106**, `subsection_commencement` explicitly shows:
    - `106(1)`: `"in_force"` (`effective_date: "2024-07-01"`, `notification: "S.O. 850(E)"`)
    - `106(2)`: `"not_in_force"` (`effective_date: null`, `notification: "S.O. 850(E)"`, marked **NOT IN FORCE**).

---

## 3. Request & Response Examples (Observed in Offline TestClient Runs)

### Example 1: `POST /api/v1/bns/ask` (Murder under BNS)
**Request:**
```json
{
  "question": "What is the punishment for murder under BNS?",
  "top_k": 5,
  "language": "en"
}
```
**Observed Response Fields (`200 OK`, mocked LLM):**
- `has_sufficient_context`: `true`
- `primary_section`: `"103"`
- `commencement_status`: `"in_force"`
- `citations[0]`: `act_name = "THE BHARATIYA NYAYA SANHITA, 2023"`, `act_number = "No. 45 of 2023"`, `chapter_number = "VI"`, `section_number = "103"`, `section_title = "Punishment for murder."`, `source_page = 34`, `chunk_id` starting `bns_2023_s103_c00_`, `source_sha256 = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"`.

### Example 2: `GET /api/v1/bns/sections/106` (Subsection Commencement Visibility)
**Observed Response Fields (`200 OK`):**
- `section_number`: `"106"`
- `commencement_status`: `"not_in_force"`
- `subsection_commencement`:
  - `{"subsection": "106(1)", "commencement_status": "in_force", "effective_date": "2024-07-01", "notification": "S.O. 850(E)"}`
  - `{"subsection": "106(2)", "commencement_status": "not_in_force", "effective_date": null, "notification": "S.O. 850(E)"}`

---

## 4. Lifecycle, Auth & Error Handling Guarantees

- **Startup & Corpus Isolation:** `app.main` makes zero corpus loads and zero Gemini calls at import time. `@lru_cache(maxsize=1)` caches `BNSRetriever` cleanly across requests once loaded and never touches `ConstitutionV2Retriever`.
- **Missing/Corrupt Corpus Resilience:** When `BNSRetriever()` raises `(FileNotFoundError, ValueError, OSError)`, BNS routes return `503` (`"BNS statutory corpus is currently unavailable."`) while `/api/v1/health` and `/api/v1/auth/*` continue returning `200 OK`.
- **Secret Hygiene:** Provider failures log sanitized messages through `sanitize_error_text` and return generic `"BNS legal information service is temporarily unavailable."` with zero API keys, Bearer tokens, or prompt strings exposed.

---

## 5. Offline Verification Results (`223` Passed, `0` Failed)

Executed inside `backend/.venv` with `OPENBLAS_NUM_THREADS=1`:

1. **BNS + API Suites (`63` tests, `8.71s`):**
   - `tests/test_bns_api.py`: `10/10` test functions covering all `16` scenarios (`TestClient` + `MockLLM`)
   - `tests/test_bns_rag_service.py`: `17/17` *(mocked `LLMProvider`)*
   - `tests/test_bns_retriever.py`: `9/9`
   - `tests/test_bns_chunker.py`: `9/9`
   - `tests/test_constitution_api.py`: `14/14`
   - `tests/test_complaint_api.py`: `4/4`
2. **Core Auth, Health, Persistence, RAG & Constitution V2 Suites (`78` tests, `13.51s`):**
   - `tests/test_auth.py` (`7`), `tests/test_health.py` (`3`), `tests/test_database_persistence.py` (`7`), `tests/test_rag_integration.py` (`23`), `tests/test_constitution_chunker_v2.py` (`19`), `tests/test_audit_constitution.py` (`11`), `tests/test_retrieval_evaluation_v2.py` (`8`).
3. **Constitution V2 Indexer Safety Suite (`82` tests, `21.36s`):**
   - `tests/test_v2_vector_indexer.py`: `82/82`

---

## 6. Limitations & Mocked vs. Live Distinction

1. **Mocked TestClient vs. Live HTTP / Live Gemini Validation:** All API tests ran in-process via FastAPI `TestClient` with `MockLLM`. Live uvicorn HTTP deployment against PostgreSQL and real `gemini-3.8-flash` generation has not yet been executed for BNS.
2. **No Conversation Persistence in Phase 9.5:** BNS requests are intentionally stateless (`0` conversation tables or rows written). Future conversation history integration requires separate design and persistence work.
3. **No External API, Vector, or Schema Changes:** Zero Gemini calls, zero embeddings, zero ChromaDB operations, zero PostgreSQL migrations, `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, and `CLI_LIVE_CLIENT_WIRING_ENABLED = False` preserved.
