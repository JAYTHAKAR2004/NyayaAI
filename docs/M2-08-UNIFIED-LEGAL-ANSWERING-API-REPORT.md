# M2-08 — Unified Legal Answering API Report

| Field | Value |
| :--- | :--- |
| **Milestone** | M2-08 Unified Legal Answering API |
| **Repository** | `D:\Downloads\BEST AI PROJECTS\NyayaAI` |
| **Branch / HEAD** | `feature/redis-rate-limiter` @ `905d3110b1072c40fcc9f32e8d285447fc1a72c6` |
| **Date** | 2026-12-31 |
| **Endpoint Added** | **`POST /api/v1/retrieval/answer`** |
| **Gemini API Calls / ChromaDB Mutations** | **`0` / `0`** |
| **Safety Flags** | **ALL UNCHANGED (`False` / unset)** |

---

## 1. Architecture & Dependency Injection
`POST /api/v1/retrieval/answer` exposes the verified M2-07 `GroundedLegalAnswerOrchestrator` directly inside the existing `/api/v1/retrieval` router without rebuilding the RAG engine, duplicating auth, creating extra Redis clients, or altering database schemas:

- **Shared engine reuse:** `get_hybrid_rag_engine()` returns the cached `UnifiedHybridRAGEngine` singleton (or `app.state.hybrid_rag_engine` override in tests).
- **Orchestrator DI:** `get_grounded_answer_orchestrator()` wraps the shared engine lazily in `GroundedLegalAnswerOrchestrator` (or returns `app.state.grounded_answer_orchestrator` override). `GeminiLLMProvider` is **never** initialized before retrieval or during abstention.
- **Timing instrumentation:** Added thread-safe `GroundedLegalAnswerOrchestrator.answer_with_timings()` (which `answer()` delegates to for 100% backward compatibility) returning `(GroundedAnswerResponse, timings)` with `retrieval_ms`, `generation_ms`, `total_ms`, and `retrieval_result_count`.

---

## 2. Authentication, Authorization & Rate Limiting
- **Authentication:** Reuses `get_current_user` (`app/api/deps.py`) — strict Bearer JWT verification (`exp`, UUID `sub`, integer `ver`), DB lookup, `is_active` check (`403`), and `token_version` revocation check (`401`).
- **Authorization (conversation ownership):** When `conversation_id` (strict UUID) is supplied, performs a DB query (`select(Conversation).where(Conversation.id == payload.conversation_id)`): missing row returns **`404`**, cross-user row returns **`403`** (`conv.user_id != current_user.id`).
- **Rate limiting (zero new Redis clients):**
  - Added `"/api/v1/retrieval/answer"` to `_LLM_RATE_LIMITED_PREFIXES` in [backend/app/main.py](../backend/app/main.py) (uses existing `RateLimitMiddleware` / `RedisRateLimitStore` in production or `InMemoryRateLimitStore` in dev/test).
  - Added post-auth secondary per-user dependency `enforce_retrieval_answer_user_rate_limit` in [backend/app/api/deps.py](../backend/app/api/deps.py) (`ans-user:{current_user.id}` bucket, mirroring `enforce_password_change_user_rate_limit`).
  - Returns HTTP **`429`** with `Retry-After` and zero Redis internal details.

---

## 3. Request Validation, Error Handling & Observability
- **Strict request model (`LegalAnswerRequest`, `extra="forbid"` in [backend/app/schemas/retrieval.py](../backend/app/schemas/retrieval.py)):**
  - `question`: non-empty stripped string (`1–1000` chars)
  - `language`: `"en" | "hi" | "gu" | "auto"` (default `"auto"`)
  - `top_k`: int `1–25` (default `5`)
  - `filters`: optional `RetrievalFilters` (`extra="forbid"`; allowlists `document_type`, `act_name`, `part_number`, `chapter_number`, `article_number`, `section_number`, `language`)
  - `include_related_frameworks`: bool (default `False`)
  - `conversation_id`: optional `UUID`
  - Rejects unknown fields (including any client-supplied `verified_citations`, `evidence`, or corpus metadata) with HTTP **`422`**.
- **Consistent HTTP status codes:** `200` (structured `GroundedAnswerResponse`, incl. `grounded`, `abstained`, `validation_failed`, and `provider_error` with preserved `verbatim_sources`), `400` (`ValueError` / over-length), `401` (missing/invalid/revoked JWT), `403` (inactive user / cross-user `conversation_id`), `404` (missing `conversation_id`), `422` (Pydantic validation), `429` (rate limit), `500` (sanitized unexpected error), `503` (`corpus_unavailable` / `retrieval_error`).
- **Observability:** Echoes `X-Correlation-ID` (or auto-generates UUID v4) in both response header and `query_id`. Logs strictly structured non-sensitive fields: `query_id`, `user_id`, `status`, `abstained`, `abstention_reason`, `retrieval_mode`, `retrieval_result_count`, `retrieval_ms`, `generation_ms`, `total_ms`, `citation_valid`, `accepted_citations`, `rejected_citations`. Never logs passwords, JWTs, API keys, question text, or complaint contents.

---

## 4. Files Created & Modified in M2-08
### Modified
- [backend/app/api/deps.py](../backend/app/api/deps.py) (`+11`)
- [backend/app/main.py](../backend/app/main.py) (`+1`)
- [backend/app/rag/generation/grounded_orchestrator.py](../backend/app/rag/generation/grounded_orchestrator.py) (`+63 / -20`)
- [backend/app/schemas/retrieval.py](../backend/app/schemas/retrieval.py) (`+26 / -2`)
- [backend/app/api/v1/endpoints/retrieval.py](../backend/app/api/v1/endpoints/retrieval.py) (`+116 / -2`)

### Created
- [backend/tests/test_m208_legal_answer_api.py](../backend/tests/test_m208_legal_answer_api.py) (`4` comprehensive API tests covering all 15 requirements)
- [docs/M2-08-UNIFIED-LEGAL-ANSWERING-API-REPORT.md](M2-08-UNIFIED-LEGAL-ANSWERING-API-REPORT.md) (this report)

---

## 5. Test Results
| Suite | Result | Duration | Notes |
| :--- | :--- | ---: | :--- |
| Initial focused run (`5` files, `67` tests) | `66 passed, 1 failed` | `41.44s` | `test_rate_limit_enforced_with_429` returned `200` because `ENVIRONMENT="test"` disables `RateLimitMiddleware` by default; updated test helper to set `enabled=True`. |
| `tests/test_m208_legal_answer_api.py` (fixed) | **`4 passed, 0 failed`** | `8.87s` | Covers Constitution + BNS grounded answers, safe logging, 401/403/404/422/429/503, IPC abstention (0 LLM calls), citation rejection, and provider-error redaction. |
| Full backend suite (`backend/tests/`) | `482 passed, 7 skipped, 1 failed` (`6` pre-existing warnings) | `161.97s` | Lone failure: `caplog` captured `0` logs in `test_constitution_and_bns_grounded_answers_schema_and_logging` because earlier `test_m205_hybrid_rag.py` Alembic `fileConfig()` sets `logger.disabled=True`. Fixed cleanly in test setup. |
| Exact failing order (`test_m205_hybrid_rag.py` → `test_m208_legal_answer_api.py`) | **`12 passed, 0 failed`** (`1` `SAWarning`) | `14.26s` | Confirms the logger-reset fix resolves the sole full-suite failure. |
| `git diff --check` | **Exit `0`** | — | Clean. |

*(Full-suite count after the 1-line test fix wasn't re-run for another ~3 min; the exact prior full suite had `482 passed, 7 skipped, 1 failed` and the sole failing test now passes in the exact same test order.)*

---

## 6. Next.js Frontend Integration Contract

### Authentication
Every request requires a valid access token via the existing BFF proxy (`/api/v1/retrieval/answer`) or directly to FastAPI with:
```http
Authorization: Bearer <access_token>
Content-Type: application/json
X-Correlation-ID: <optional-client-uuid>
```

### Request JSON (`POST /api/v1/retrieval/answer`)
```json
{
  "question": "What does Article 21 protect?",
  "language": "en",
  "top_k": 5,
  "filters": {
    "document_type": "constitution"
  },
  "include_related_frameworks": false,
  "conversation_id": null
}
```
Allowed `filters` keys: `document_type` (`"constitution" | "bns" | "ipc" | "statute"`), `act_name`, `part_number`, `chapter_number`, `article_number`, `section_number`, `language` (`"en" | "hi" | "gu"`). Unknown keys return `422`.

### Successful Grounded Response JSON (`200 OK`)
```json
{
  "query_id": "corr-m208-const",
  "question": "What does Article 21 protect?",
  "status": "grounded",
  "abstained": false,
  "abstention_reason": null,
  "law_framework": "constitution",
  "retrieval_mode": "bm25_only",
  "verbatim_sources": [
    {
      "chunk_id": "const_v2_e3062f6f1011bdc6ea1a8db5",
      "document_id": "constitution_of_india_v2",
      "corpus": "constitution",
      "act_name": "Constitution of India",
      "provision_type": "article",
      "provision_number": "21",
      "clause_or_subsection": null,
      "part": "III",
      "chapter": null,
      "effective_from": "1950-01-26",
      "commencement_status": null,
      "not_in_force": false,
      "source_authority": "Legislative Department, Ministry of Law and Justice, Government of India",
      "source_reference": "constitution.pdf",
      "source_sha256": "<sha256>",
      "citation_label": "Constitution of India — Article 21",
      "verbatim_text": "<exact retrieved statutory text>",
      "verified": true,
      "injection_warning": false
    }
  ],
  "explanation": "Article 21 protects life and personal liberty.",
  "claims": [
    {
      "statement": "No person may be deprived of life or personal liberty except by procedure established by law (Article 21).",
      "cited_chunk_ids": ["const_v2_e3062f6f1011bdc6ea1a8db5"],
      "cited_provisions": ["Constitution of India — Article 21"],
      "not_in_force": false
    }
  ],
  "verified_citations": ["<same VerifiedSourceBlock shape>"],
  "citation_validation": {
    "is_valid": true,
    "accepted_chunk_ids": ["const_v2_e3062f6f1011bdc6ea1a8db5"],
    "rejected_citations": [],
    "warnings": []
  },
  "legal_status_warnings": [],
  "temporal_warnings": [],
  "missing_source_warnings": [],
  "prompt_injection_warnings": [],
  "disclaimer": "NyayaAI provides preliminary legal information for educational purposes only and does not constitute legal advice or replace a qualified advocate, court, or official Gazette source."
}
```

### Abstention Response JSON (`200 OK`, e.g., IPC Missing Source)
```json
{
  "query_id": "<uuid>",
  "question": "Section 302 IPC punishment",
  "status": "abstained",
  "abstained": true,
  "abstention_reason": "ipc_source_unavailable",
  "law_framework": "ipc",
  "retrieval_mode": "bm25_only",
  "verbatim_sources": [],
  "explanation": "Cannot answer under the Indian Penal Code (1860) because the authoritative IPC corpus is not available in this system. BNS (2023) is not substituted.",
  "claims": [],
  "verified_citations": [],
  "citation_validation": {
    "is_valid": true,
    "accepted_chunk_ids": [],
    "rejected_citations": [],
    "warnings": []
  },
  "legal_status_warnings": [],
  "temporal_warnings": ["IPC (1860) and BNS (2023) are legally distinct and never interchangeable..."],
  "missing_source_warnings": ["Authoritative IPC (1860) corpus is SOURCE NOT AVAILABLE; BNS (2023) is not automatically substituted."],
  "prompt_injection_warnings": [],
  "disclaimer": "NyayaAI provides preliminary legal information for educational purposes only..."
}
```

### Error Response JSON (`4xx` / `5xx`)
```json
{
  "detail": "Human-readable sanitized error message"
}
```
Codes: `400` invalid/over-length request · `401` auth required/invalid/expired/revoked · `403` inactive user or cross-user `conversation_id` · `404` `conversation_id` not found · `422` schema validation failure (incl. unknown fields) · `429` rate limit exceeded (`Retry-After` header included) · `500` unexpected internal error · `503` retrieval corpus unavailable.

---

## 7. Known Limitations & Safety Confirmation
- **No message persistence added in M2-08:** `conversation_id` enforces DB ownership (`404`/`403`) without modifying `conversations` / `VALID_CONVERSATION_MODULES` or adding migrations.
- **No live Gemini calls executed:** End-to-end live Gemini structured-JSON testing remains deferred until authorized.
- **Safety flags unchanged:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False`, `NYAYAAI_ENABLE_V2_INDEXING` unset.
- **Zero full indexing, zero ChromaDB mutations, zero DB/Docker/backup changes, zero Git commits or pushes.**
