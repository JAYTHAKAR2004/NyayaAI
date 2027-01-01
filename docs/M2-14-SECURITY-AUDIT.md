# NyayaAI — M2-14 Security Audit

**Status:** **PASS (Baseline Hardened; External TLS / Secret Rotation / Live Scan Pending)**  
**Date:** 2027-01-01

## 1. Static Security & Secret Scan Results

Scanned `backend/app`, `backend/scripts`, `frontend/src`, and `infrastructure` (`.py`, `.ts`, `.tsx`, `.js`, `.mjs`, `.yml`, `.yaml`, `.json`, `.sh`) with read-only pattern checks (no secret values printed):

| Check | Hits | Assessment |
| :--- | ---: | :--- |
| Google API Key (`AIza...`) | `0` | **PASS** |
| Private keys (`-----BEGIN ... PRIVATE KEY-----`) | `0` | **PASS** |
| AWS Access Keys (`AKIA...`) | `0` | **PASS** |
| GitHub Tokens (`gh[pousr]_...`) | `0` | **PASS** |
| Hardcoded JWTs | `0` | **PASS** |
| `localStorage`/`sessionStorage` token storage | `0` | **PASS** |
| `eval()`, `pickle.load()`, `yaml.load()`, `shell=True` | `0` | **PASS** |
| `dangerouslySetInnerHTML` / `.innerHTML` | `2` (comments only) | **PASS** — `bnsMarkdown.ts:5` and `SafeMarkdown.tsx:145` explicitly document *not* using it |
| `text(f"...")` SQL f-string | `1` (benign constant) | **PASS** — `models/document.py:217` uses module constant `DOCUMENT_ENCRYPTION_ALGORITHM` as DDL `server_default` |
| `target="_blank"` | `2` | **PASS** — `sources/page.tsx:235` uses `rel="noreferrer"`, `complaint/CitationCard.tsx:45` uses `rel="noopener noreferrer"` |

## 2. Authentication, Authorization & Input Security Matrix

| Control | Location | Verification | Status |
| :--- | :--- | :--- | :--- |
| Password Hashing | `app/core/security.py` | Argon2 (`pwdlib.PasswordHash.recommended()`), dummy hash timing defense on unknown email | **VERIFIED** |
| JWT Validation & Revocation | `app/core/jwt.py`, `app/api/deps.py` | Strict algorithm allowlist, requires `exp`, UUID `sub`, integer `ver == user.token_version`; `/auth/logout` bumps `token_version` | **VERIFIED** |
| Inactive Account Rejection | `app/api/deps.py` | Returns HTTP `403` | **VERIFIED** |
| Atomic Password Change | `app/api/v1/endpoints/users.py` | CAS `WHERE hashed_password == expected_old_hash` + increments `token_version` + post-auth per-user rate limit | **VERIFIED** |
| Ownership / IDOR Protection | `complaints.py`, `conversations.py`, `documents.py`, `retrieval.py` | Enforces `user_id == current_user.id` on all user-scoped resources | **VERIFIED** |
| Admin Role Guard | `legal_provisions.py`, `app/api/deps.py` | `require_admin` enforces `role == "admin"` for create/update/delete | **VERIFIED** |
| Rate Limiting (Fail-Closed) | `main.py`, `redis_store.py` | Auth IP + login-email hash, verified JWT `sub`, Redis Lua sliding window, returns `503` when Redis is down | **VERIFIED** |
| CSRF & Cookie Hardening | `frontend/src/lib/serverBackend.ts` | `HttpOnly`, `SameSite=Lax`, `Secure` (prod), `verifySameOriginMutation()` rejects cross-site/missing origin/spoofed `X-Forwarded-*` | **VERIFIED** |
| Upload Security | `documents.py` | Bounded pure-Python multipart parser (no plaintext temp files), strict field allowlist (`file`, `complaint_id`), UUID `Idempotency-Key`, AES-256-GCM encryption | **VERIFIED** |
| Download Hardening | `documents.py` | `Content-Disposition: attachment`, sanitized filename, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` | **VERIFIED** |
| Production Config Fail-Fast | `app/core/config.py` | Rejects weak/short JWT secrets, wildcard/HTTP/loopback CORS, non-TLS `redis://`, non-sidecar `PARSER_BACKEND`, disabled doc encryption | **VERIFIED** |
| HTTP Security Headers (New M2-14) | `backend/app/main.py`, `frontend/next.config.ts` | `nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`, `no-store` on `/api/*`, `HSTS` in prod | **VERIFIED (New)** |
| CORS Allowlists (New M2-14) | `backend/app/main.py` | Replaced `*` methods/headers with explicit allowlists; exposed `X-Correlation-ID`, `Retry-After` | **VERIFIED (New)** |
| Prompt Injection Framing | `grounded_orchestrator.py` | Untrusted source & history framing, citation validator rejects hallucinated Articles/Sections/chunk IDs | **VERIFIED** |

## 3. Residual Low/Medium Security Items (Tracked, Non-Blocking for RC)

| ID | Severity | Finding | Mitigation / Next Step |
| :--- | :--- | :--- | :--- |
| SEC-01 | **MEDIUM** | No `Content-Security-Policy` (CSP) header yet on Next.js responses (Turbopack/Next inline scripts require nonce/hash tuning). | Configure CSP at Nginx/proxy or Next.js middleware during staging verification. |
| SEC-02 | **MEDIUM** | TLS termination, `rediss://` TLS Redis URL, and secret manager integration not yet deployed. | Required before production launch. |
| SEC-03 | **LOW** | `legal_provisions.py` `GET /` uses `ilike(f"%{law_name}%")` without escaping `%`/`_` wildcards and lacks pagination (`limit`/`offset`). | Escape LIKE wildcards and add pagination in post-RC hardening. |
| SEC-04 | **LOW** | `complaints.py` `GET /` lacks pagination (`limit`/`offset`). | Add pagination in post-RC hardening. |
| SEC-05 | **LOW** | `frontend/src/app/api/v1/[...path]/route.ts` reads `req.arrayBuffer()` without a BFF-level max body check (backend enforces 15 MiB + 128 KiB on `/documents/upload`). | Add BFF `Content-Length`/stream cap before enabling large uploads via proxy. |
| SEC-06 | **INFO** | Local `backend/.env` uses `ENVIRONMENT=development` and `redis://` (loopback). | Never reuse local `.env` in staging/production. |
