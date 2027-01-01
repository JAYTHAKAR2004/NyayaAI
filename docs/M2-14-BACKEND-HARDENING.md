# NyayaAI — M2-14 Backend Hardening Summary

**Date:** 2027-01-01  
**Scope:** Minimal, surgical production-hardening edits preserving all existing API contracts.

## 1. Changes Applied

### `backend/app/main.py`
1. **Added `SecurityHeadersMiddleware`:**
   - Attaches `X-Content-Type-Options: nosniff` on every response.
   - Attaches `X-Frame-Options: DENY` on every response.
   - Attaches `Referrer-Policy: strict-origin-when-cross-origin` on every response.
   - Attaches `Permissions-Policy: camera=(), microphone=(), geolocation=()` on every response.
   - Attaches `Cache-Control: no-store` on all `/api/` paths (unless already set by endpoint).
   - Attaches `Strict-Transport-Security: max-age=31536000; includeSubDomains` **only** when `ENVIRONMENT == "production"` so local HTTP development is unaffected.
2. **Tightened `CORSMiddleware`:**
   - Replaced `allow_methods=["*"]` with explicit allowlist: `["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]`.
   - Replaced `allow_headers=["*"]` with explicit allowlist: `["Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID", "Accept", "Origin"]`.
   - Added `expose_headers=["X-Correlation-ID", "Retry-After"]` so browser clients can inspect correlation IDs and backoff timers across origins if CORS is used directly.

### `backend/tests/test_m214_security_hardening.py` (New)
- Verifies all baseline security headers on `/api/v1/health` and `/` in non-production (and confirms HSTS is omitted).
- Verifies `Strict-Transport-Security`, `Cache-Control: no-store`, allowed CORS preflight (including `Idempotency-Key` and `X-Correlation-ID`), disallowed origin rejection, and absence of `"*"` wildcards in production mode.

## 2. Verified Unchanged Controls

- JWT auth + `token_version` revocation (`app/api/deps.py`, `app/core/jwt.py`, `app/api/v1/endpoints/auth.py`).
- Fail-closed Redis rate limiting & Lua admission (`app/core/redis_store.py`, `app/core/document_admission.py`).
- AES-256-GCM document encryption & staging/fencing upload pipeline (`app/api/v1/endpoints/documents.py`).
- `X-Correlation-ID` propagation on `200` and `HTTPException` responses in `app/api/v1/endpoints/retrieval.py` (added in M2-10).
- Production OpenAPI/Swagger/ReDoc disabled (`docs_url=None`, `redoc_url=None`, `openapi_url=None` when `ENVIRONMENT == "production"`).
- Config validation secret redaction (`hide_input_in_errors=True`, `SecretStr`, `repr=False`).

## 3. Deferred Backend Hardening Items (Documented, Not Changed in M2-14)

- Adding pagination (`limit`/`offset`) to `GET /api/v1/complaints/` and `GET /api/v1/legal-provisions/`.
- Escaping SQL `LIKE` wildcards (`%`, `_`) in `GET /api/v1/legal-provisions/?law_name=...`.
- Explicit admission slot release on `DocumentWorkerV2` job completion (currently safely bounded by 30s Redis ZSET lease expiry).
- Decoupling `sources.py` from `scripts.validate_corpus_governance`.
