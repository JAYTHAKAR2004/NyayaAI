# API Documentation

| Metadata | Value |
| :--- | :--- |
| **Document Name** | API.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Foundation Implemented (Health Routes Live); Domain Endpoints Planned |

---

## 1. API Conventions

- **Base URL (Development):** `http://localhost:8000`
- **Versioned API Prefix:** `/api/v1` (configured via `API_V1_PREFIX` in [`backend/app/core/config.py`](backend/app/core/config.py) and `NEXT_PUBLIC_API_URL` in [`frontend/src/services/api.ts`](frontend/src/services/api.ts))
- **OpenAPI Documentation (Implemented):**
  - Swagger UI: `http://localhost:8000/docs`
  - ReDoc: `http://localhost:8000/redoc`
- **Content Type:** `application/json` (except document uploads using `multipart/form-data`).
- **Validation:** Pydantic v2 schemas (`pydantic==2.12.5`).
- **Authentication (Planned):** `Authorization: Bearer <JWT_ACCESS_TOKEN>` for all user-scoped endpoints.
- **Pagination (Planned):** Query parameters `page` (default `1`), `page_size` (default `20`, max `100`) returning `{ "items": [], "total": 0, "page": 1, "page_size": 20 }`.
- **Rate Limiting (Planned):** Per-user and per-IP sliding-window limits (stricter limits on LLM-backed `/chat`, `/analyze`, and `/draft` endpoints).

---

## 2. HTTP Status Codes & Standard Error Format

| Status Code | Meaning |
| :--- | :--- |
| `200 OK` | Request succeeded |
| `201 Created` | Resource created (user, case, document, draft) |
| `204 No Content` | Resource deleted |
| `400 Bad Request` | Malformed request or business-rule failure |
| `401 Unauthorized` | Missing, expired, or invalid JWT token |
| `403 Forbidden` | Authenticated user does not own the requested resource |
| `404 Not Found` | Requested case, document, or Article does not exist |
| `422 Unprocessable Entity` | Pydantic schema validation error |
| `429 Too Many Requests` | Rate limit exceeded |
| `500 Internal Server Error` | Unhandled server error (never exposes stack traces) |
| `503 Service Unavailable` | Downstream dependency (PostgreSQL, ChromaDB, Gemini) unavailable |

**Standard Error Response Format (Example):**

```json
{
  "detail": "Case not found or access denied.",
  "error_code": "CASE_NOT_FOUND",
  "request_id": "req_01JExample"
}
```

---

## 3. Implemented API Endpoints (Verified in Repository)

These endpoints are **implemented** in [`backend/app/main.py`](backend/app/main.py) and [`backend/app/api/v1/endpoints/health.py`](backend/app/api/v1/endpoints/health.py):

### `GET /`
Root metadata endpoint.

**Example Response (`200 OK`):**
```json
{
  "message": "Welcome to NyayaAI API",
  "documentation": "/docs",
  "version": "1.0.0"
}
```

### `GET /api/v1/health`
Liveness check used by the frontend `apiClient.healthCheck()` and container health probes.

**Example Response (`200 OK`):**
```json
{
  "status": "healthy",
  "application": "NyayaAI",
  "version": "1.0.0"
}
```

### `GET /api/v1/ready`
Readiness check (currently returns static ready status; will verify PostgreSQL and ChromaDB connectivity in Phase 2/3).

**Example Response (`200 OK`):**
```json
{
  "status": "ready",
  "application": "NyayaAI",
  "version": "1.0.0"
}
```

---

## 4. Planned API Endpoints

> **Important:** None of the endpoints below are implemented in `backend/` yet. They represent the planned `/api/v1` contract.
>
> **Frontend Alignment Note:** Existing frontend service stubs in `frontend/src/services/` currently call preliminary paths (`/complaints/chat`, `/constitution/ask`, `/cases`, `/documents/upload`). These paths will be aligned with the finalized FastAPI routers during Phase 2 integration.

### 4.1 Authentication (Planned)

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | Public | Register a new user account |
| `POST` | `/api/v1/auth/login` | Public | Authenticate user and issue JWT tokens |
| `POST` | `/api/v1/auth/refresh` | Refresh Token | Issue a new access token |
| `POST` | `/api/v1/auth/logout` | Bearer | Revoke active refresh session |
| `GET` | `/api/v1/auth/me` | Bearer | Retrieve current user profile & preferences |

### 4.2 Complaint Assistant & Cases (Planned)

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/complaints` | Bearer | Create a new complaint case |
| `GET` | `/api/v1/complaints` | Bearer | List user cases (supports `search`, `status`, `category`, pagination) |
| `GET` | `/api/v1/complaints/{case_id}` | Bearer | Get full case details, extracted facts, and missing information |
| `PATCH` | `/api/v1/complaints/{case_id}` | Bearer | Update case title or status |
| `DELETE` | `/api/v1/complaints/{case_id}` | Bearer | Permanently delete case and linked records |
| `POST` | `/api/v1/complaints/{case_id}/chat` | Bearer | Send user message; runs emergency check, fact extraction, or follow-ups |
| `GET` | `/api/v1/complaints/{case_id}/history` | Bearer | Retrieve ordered chat messages for a case |
| `POST` | `/api/v1/complaints/{case_id}/analyze` | Bearer | Run temporal screening, hybrid RAG, applicability analysis, and citation check |
| `POST` | `/api/v1/complaints/{case_id}/draft` | Bearer | Generate structured preliminary complaint draft for advocate review |

**Example Request — `POST /api/v1/complaints/{case_id}/chat` (Illustrative):**
```json
{
  "message": "My landlord has not returned my security deposit 45 days after I vacated the flat.",
  "language": "en",
  "attachment_ids": []
}
```

**Example Response — `200 OK` (Illustrative):**
```json
{
  "conversation_id": "conv_123",
  "is_emergency": false,
  "stage": "clarification",
  "message": {
    "id": "msg_456",
    "role": "assistant",
    "content": "To help organize your facts, could you share the city/state where the property is located and whether you have a written rental or leave-and-license agreement?",
    "timestamp": "2026-11-29T10:30:00Z"
  },
  "case_information": {
    "case_category": "Property & Tenancy",
    "missing_information": [
      "Property city/state",
      "Copy of rental agreement",
      "Proof of deposit payment"
    ],
    "analysis_status": "Information Required"
  },
  "disclaimer": "Preliminary legal information only. Not a substitute for a qualified advocate."
}
```

### 4.3 Constitution AI Tutor (Planned)

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/constitution/chat` | Bearer | Ask a constitutional question; returns verified 7-section structured answer |
| `GET` | `/api/v1/constitution/articles/{number}` | Public / Bearer | Fetch verbatim Article text, metadata, and related Articles |
| `GET` | `/api/v1/constitution/search` | Public / Bearer | Search Articles by keyword or Part |
| `GET` | `/api/v1/constitution/history` | Bearer | List user's constitutional study conversations |

**Example Response — `POST /api/v1/constitution/chat` (Illustrative):**
```json
{
  "conversation_id": "const_789",
  "answer": {
    "article_number": "Article 21",
    "article_title": "Protection of life and personal liberty",
    "original_text": "[Verbatim text retrieved from verified Legislative Department corpus]",
    "simple_explanation": "[Grounded plain-language explanation]",
    "related_articles": [
      { "article_number": "Article 14", "title": "Equality before law" },
      { "article_number": "Article 32", "title": "Remedies for enforcement of rights" }
    ],
    "judicial_interpretations": [
      {
        "case_name": "[Verified Supreme Court judgment citation]",
        "summary": "[Grounded summary strictly separated from original text]"
      }
    ],
    "sources": [
      {
        "title": "Constitution of India — Official Text",
        "authority": "Legislative Department, Ministry of Law and Justice",
        "url": "https://legislative.gov.in/"
      }
    ]
  }
}
```

### 4.4 Documents (Implemented — M2-04 Backend API)

All endpoints live under `/api/v1/documents` in `backend/app/api/v1/endpoints/documents.py` and require `Authorization: Bearer <JWT_ACCESS_TOKEN>` with strict server-side `Document.user_id == current_user.id` ownership checks (returning `404` for missing or foreign IDs to avoid enumeration).

| Method | Endpoint | Auth | Status Codes | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/documents/upload` | Bearer + `Idempotency-Key` (UUID) | `201`, `200` (replay), `409`, `410`, `413`, `415`, `422`, `503` | Bounded pure-Python streaming `multipart/form-data` upload (allowlist: `file` and optional `complaint_id`; `document_type` rejected per `OD-14`). Validates PDF/PNG/JPEG/DOCX content signatures, size (`<= 15 MiB`), image pixels (`<= 25 MP`), and ZIP-bomb rules; encrypts with AES-256-GCM; stores under private root; enforces per-user quota (`100 MiB` / `50` docs) and complaint ownership (`P-24`). |
| `GET` | `/api/v1/documents` | Bearer | `200`, `401` | Paginated owner-scoped list (`limit` 1–50, `offset >= 0`) plus `quota_used_bytes` and `quota_limit_bytes`. |
| `GET` | `/api/v1/documents/{document_id}` | Bearer | `200`, `401`, `404` | Owner-scoped metadata and processing status (never exposes `storage_key`, nonces, or encryption keys). |
| `GET` | `/api/v1/documents/{document_id}/text` | Bearer | `200`, `401`, `404`, `503` | Returns decrypted versioned `DocumentTextEnvelope` and extraction limitations. |
| `GET` | `/api/v1/documents/{document_id}/download` | Bearer | `200`, `401`, `404`, `503` | Option A best-effort decrypted download (`ENOENT -> 404`, `application/octet-stream`, `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`). |
| `POST` | `/api/v1/documents/{document_id}/process` | Bearer | `202`, `401`, `404`, `409`, `429`, `503` | Acquires distributed Redis Lua admission slot (when configured; fail-closed `503`) and enqueues onto `DocumentWorkerV2`. |
| `DELETE` | `/api/v1/documents/{document_id}` | Bearer | `200`, `401`, `404` | Atomically deletes owned document row, transitions active blob to `CLEANUP_PENDING`, inserts `PURGE` intent, and attempts best-effort physical unlink. |

*(Legacy `/analyze` naming in earlier drafts is superseded by `POST /api/v1/documents/{document_id}/process` and `GET /api/v1/documents/{document_id}/text`.)*

### 4.5 Hybrid RAG Retrieval (Implemented — M2-05 API)

All endpoints live under `/api/v1/retrieval` in `backend/app/api/v1/endpoints/retrieval.py`. Public corpus ingestion endpoints are intentionally **not** exposed.

| Method | Endpoint | Auth | Status Codes | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/retrieval/search` | Bearer | `200`, `400`, `401`, `422`, `429`, `503` | Rate-limited hybrid search over public legal corpora only (Constitution v2 + BNS 2023; IPC 1860 explicitly `source_missing` and never auto-substituted with BNS). Accepts `query` (1–1000 chars), `language` (`en\|hi\|gu\|auto`), `top_k` (1–25), allowlisted `filters`, `include_related_frameworks`. Echoes `X-Correlation-ID` and returns ranked candidates, traceable citations, RRF/lexical/vector/reranker scores, and honest degraded-mode diagnostics. |
| `GET` | `/api/v1/retrieval/sources` | Bearer | `200`, `401` | Read-only provenance & lifecycle metadata for registered legal sources (explicitly reports `ipc_1860` as `source_missing`). |
| `GET` | `/api/v1/retrieval/health` | Public (read-only) | `200` | Reports loaded BM25 corpora, optional vector status/collection, RRF constant, reranker, index versions, and anonymous metrics (no secrets or paths). |

