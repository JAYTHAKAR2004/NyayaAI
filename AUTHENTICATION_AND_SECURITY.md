# Authentication & Security Architecture

| Metadata | Value |
| :--- | :--- |
| **Document Name** | AUTHENTICATION_AND_SECURITY.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.1 |
| **Last Updated** | 2026-12-18 |
| **Status** | Auth, RBAC, Config Hardening & Distributed Redis Rate Limiting Implemented; Refresh Tokens, Document Encryption & Audit Persistence Planned |

---

## 1. Current Verified Security Controls

The following controls are **implemented and verified** in the repository:
- **Authentication & Password Security (`backend/app/core/security.py`, `backend/app/api/v1/endpoints/auth.py`, `users.py`):**
  - Password hashing via `pwdlib` (`PasswordHash.recommended()`, Argon2) with malformed-hash fail-closed verification.
  - Timing-attack and account-enumeration protection using a cached dummy Argon2 hash (`get_dummy_password_hash()`, warmed at non-test lifespan startup) plus uniform `401 Invalid email or password` across nonexistent emails, wrong passwords, and inactive accounts.
  - Consistent email normalization (`normalize_email()`) and database case-insensitive uniqueness via unique `LOWER(email)` index (`ix_users_email_lower`).
- **JWT Access Tokens & Token Revocation (`backend/app/core/jwt.py`, `backend/app/api/deps.py`, `backend/app/models/user.py`):**
  - Signed JWT access tokens (`PyJWT`, default `HS256`, validated against `ALLOWED_JWT_ALGORITHMS`) requiring `sub`, `exp`, `iat`, and `ver`.
  - Stateful revocation via `User.token_version`, atomically incremented on `POST /api/v1/auth/logout` and `PUT /api/v1/users/me/change-password`; stale/revoked or inactive-user tokens are rejected (`401`/`403`) on protected routes.
- **Authorization & IDOR Prevention (`backend/app/api/deps.py`, `legal_provisions.py`, `complaints.py`):**
  - Role constants `VALID_USER_ROLES = frozenset({"user", "admin"})` with fail-closed `require_admin` dependency protecting legal-provision mutation endpoints.
  - Server-side `resource.user_id == current_user.id` ownership checks on complaint CRUD endpoints.
- **Distributed & In-Memory Rate Limiting (Phase 2B Steps 1–2.2E — `rate_limit.py`, `redis_client.py`, `redis_lua.py`, `redis_registry.py`, `redis_store.py`, `main.py`, `health.py`):**
  - Pluggable async `RateLimitStore` supporting single-process `InMemoryRateLimitStore` and distributed Redis 7.4 `RedisRateLimitStore`, with fail-closed `503 Retry-After: 60` outage handling, bounded registries, atomic per-IP login account quotas, secret redaction, and `/api/v1/ready` `PING` health verification.
- **Production Configuration & Secret Hygiene (`backend/app/core/config.py`, `main.py`, `.gitignore`):**
  - Rejects blank/weak `JWT_SECRET_KEY` (<32 chars or placeholder markers in production), requires non-loopback HTTPS `BACKEND_CORS_ORIGINS`, disables `/docs`, `/redoc`, and `/openapi.json` in `production`, and hides secrets via `SecretStr`, `Field(repr=False)`, `hide_input_in_errors=True`, and scrubbed `ValidationError` re-raising.
- **Next.js BFF Same-Origin & Cookie Handling (`frontend/src/lib/serverBackend.ts`, `frontend/src/app/api/auth/*`):**
  - Enforces strict same-origin/CSRF validation (`APP_ORIGIN`/`ALLOWED_APP_HOSTS`, `Sec-Fetch-Site`, `Origin`/`Referer`) and honest logout revocation reporting.
- **Client-Side Privacy & Safety UX:** Explicit privacy notice (`DocumentUpload.tsx`), rule-based India `112` emergency banner (`EmergencyGuidanceBanner.tsx`), destructive-action confirmation modals (`ConfirmationModal.tsx`), and honest OCR/offline status.

> **Still Planned / Not Yet Implemented:** Long-lived **refresh tokens** and a PostgreSQL `sessions` table (`/api/v1/auth/refresh`), encrypted private **document upload / PyMuPDF+OCR endpoints** (`FEAT-017`), full **audit log persistence**, automated **right-to-erasure** cascade (`FEAT-018`), and production **Nginx TLS termination** (`infrastructure/`).

---

## 2. Authentication & Session Lifecycle (Implemented vs. Planned)

- **Implemented (`backend/app/api/v1/endpoints/auth.py`, `users.py`):**
  - `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/users/me`, `PUT /api/v1/users/me`, and `PUT /api/v1/users/me/change-password`.
  - Short-lived **JWT Access Tokens** (`ACCESS_TOKEN_EXPIRE_MINUTES = 30` default) bound to `User.token_version` (`ver` claim). Logout and password changes atomically increment `token_version` in PostgreSQL to invalidate existing access tokens immediately.
  - BFF cookie session storage handled through `frontend/src/app/api/auth/*`.
- **Planned (Not Yet Implemented):**
  - **Refresh Tokens & `sessions` Table:** `POST /api/v1/auth/refresh` and hashed (`SHA-256`) refresh-token rotation in PostgreSQL remain **Planned**.

---

## 3. Authorization & RBAC (Implemented)

- **Roles (`backend/app/models/user.py`):** Valid roles are strictly bounded to `VALID_USER_ROLES = frozenset({"user", "admin"})` (default `"user"`).
- **Admin Enforcement (`backend/app/api/deps.py`):** `require_admin` depends on `get_current_user` and rejects non-admin, blank, malformed, or inactive users (`403`) on `POST`, `PUT`, and `DELETE /api/v1/legal-provisions/*`.
- **Resource Ownership Enforcement (IDOR Prevention):** Protected user endpoints query and enforce ownership server-side via `current_user.id` (never trusting client-supplied user IDs; admins cannot bypass complaint ownership).

---

## 4. API Security, Validation, CORS & Distributed Rate Limiting

- **Input Validation:** Strict Pydantic v2 schemas for request/response validation and size-bounded ASGI body inspection (`_MAX_INSPECTED_BODY_BYTES = 8192`, `_MAX_INSPECTED_ASGI_MESSAGES = 64`) with lossless stream replay in `RateLimitMiddleware`.
- **CORS & OpenAPI Hardening (`config.py`, `main.py`):** `ENVIRONMENT=production` requires non-empty, non-wildcard, non-loopback `https://` entries in `BACKEND_CORS_ORIGINS` and disables `/docs`, `/redoc`, and `/openapi.json`.
- **Rate Limiting Architecture (`rate_limit.py`, `redis_client.py`, `redis_lua.py`, `redis_registry.py`, `redis_store.py`, `main.py`):**
  - **Backends (`RATE_LIMIT_BACKEND`):**
    - `memory` (default): single-process `InMemoryRateLimitStore`. Rejected in `ENVIRONMENT=production` when `WEB_CONCURRENCY > 1`.
    - `redis`: distributed `RedisRateLimitStore` + `RedisClientManager` injected per `create_app()` instance. Production requires `rediss://` TLS; local development supports `redis://127.0.0.1:6379/0` with `backend/docker-compose.redis.yml`.
  - **Trusted Proxy Resolution:** Right-to-left traversal of `X-Forwarded-For` across verified `TRUSTED_PROXIES` IPv4/IPv6 CIDR networks, rejecting malformed forwarded hops.
  - **Identity & Bucket Isolation:**
    - Auth endpoints (`/api/v1/auth/login`, `/api/v1/auth/register`, `/api/v1/users/me/change-password`) **never** trust unverified `Authorization` headers; ingress traffic is bucketed by `auth-ip:<ip>`, and `/auth/login` additionally buckets by SHA-256 hashed normalized email (`auth-acct:<sha256[:32]>`) — raw emails are never stored in Redis keys or ZSET members.
    - LLM endpoints (`/api/v1/complaints/chat`, `/api/v1/constitution/ask`, `/api/v1/bns/ask`) bucket by `user:<verified_sub>` only after cryptographic JWT verification (`sub` UUID + `exp`), falling back to `ip:<ip>` for unauthenticated or invalid tokens.
    - Secondary password-change rate limiting (`pw-user:<user_id>` via `enforce_password_change_user_rate_limit`) executes **only after** DB-backed `get_current_user` succeeds, preventing forged/inactive/revoked tokens from exhausting a victim's user bucket.
  - **Atomic Lua Engine, Per-IP Account Quotas & Bounded Registries:**
    - Executed atomically via Redis 7.4 Lua scripts (`TIME`, monotonic `INCR` event suffixes, strict `KEYS[]` Cluster `{tag}` alignment under `REDIS_KEY_PREFIX="nyayaai:{rl}:v1"`, 60s sliding window).
    - `LOGIN_RATE_LIMIT_LUA_SCRIPT` enforces an atomic per-IP distinct-account quota (`DEFAULT_MAX_ACCOUNTS_PER_IP = 10`), overflowing unseen emails to IP-only checks rather than cross-user shared buckets.
    - Primary (`max_tracked_keys = 10_000`) and account (`max_account_keys = 5_000`) registries prevent unbounded key growth without evicting active buckets; capacity saturation triggers a bounded ghost sweep (`4 × 64` entries) and at most one retry before failing closed.
  - **Fail-Closed Behavior (`HTTP 503` + `Retry-After: 60`) vs. Rate Exceedance (`HTTP 429`):**
    - Ordinary limit exceedances return `HTTP 429` with `Retry-After` seconds (`1..60`).
    - Any Redis connection error, timeout (`REDIS_TIMEOUT_SECONDS = 0.5`), OOM, `CROSSSLOT` error, malformed Lua response, uninitialized/closed client, or exhausted registry **fails closed with `HTTP 503` and `Retry-After: 60`** without executing the protected endpoint and without falling back to in-memory storage.
  - **Liveness vs. Readiness (`health.py`):**
    - `GET /api/v1/health` (liveness) remains `200` regardless of PostgreSQL or Redis outages.
    - `GET /api/v1/ready` verifies PostgreSQL (`SELECT 1`) and, when `RATE_LIMIT_BACKEND=redis`, performs an actual Redis `PING`; unavailable Redis returns `HTTP 503` with generic dependency status only (`{"ready": false, "backend": "redis"}`). If the app started while Redis was temporarily unreachable (`RedisConnectionError`), `/ready` safely probes `startup(verify_ping=True)` once lifespan is active.
  - **Secret Redaction:** `format_safe_redis_target()` and `sanitize_redis_error()` strip embedded `username:password@`, percent-decoded credentials, query strings (`?token=...`), and key/value secret tokens from exceptions and warning logs. HTTP responses never include DSNs, credentials, or internal Redis exceptions.
  - **Redis Infrastructure Configuration (`backend/docker-compose.redis.yml`):** Dedicated `redis:7.4-alpine` container configured with `--maxmemory 256mb --maxmemory-policy noeviction` (ensuring active rate-limit windows are never silently evicted), persistence disabled (`--save "" --appendonly no`), and loopback-only binding (`127.0.0.1:6379:6379`) in local development.
  - **Known Low-Severity Review Items Tracked in `PLAN.md`:** Bounded `ZRANGE` pagination offset shifts during concurrent rank changes, non-transactional primary write on mid-Lua OOM during login, and the narrow `/ready` boot-recovery vs. shutdown timing window.

---

## 5. Secure File Uploads & Document Privacy (Planned)

User legal documents (agreements, FIRs, bank statements, IDs) are high-sensitivity untrusted inputs:
1. **Allow-Listed Formats & Magic-Byte Checks:** Accept only `.pdf`, `.png`, `.jpg`, `.jpeg`, `.doc`, `.docx`; verify MIME type and file signature (magic bytes), not just filename extension.
2. **Size Limits:** Enforce strict upload cap (e.g., 15 MB per file) at both Nginx and FastAPI layers.
3. **Safe Storage:** Rename files to random UUID keys; store outside the web root in encrypted private storage; never serve uploaded files with inline HTML/JS execution.
4. **Corpus Isolation:** Never index user-uploaded documents into the shared ChromaDB public legal corpus.

---

## 6. Encryption, Secret Management, Privacy & Data Deletion (Planned)

- **Encryption in Transit:** TLS 1.2+ terminated at Nginx in production.
- **Encryption at Rest:** Encrypt PostgreSQL volumes, private file storage, and extracted sensitive OCR text (`cryptography` / KMS-backed envelope encryption).
- **Secret Management:** Store `DATABASE_URL`, `GEMINI_API_KEY`, and `SECRET_KEY` strictly in environment variables or a secret manager; rotate periodically.
- **PII Masking & Consent:** Before sending complaint narratives to external LLM APIs (Google Gemini), run server-side PII detection/masking (masking Aadhaar, PAN, phone numbers, bank account numbers) when enabled by user preference.
- **Data Deletion (Right to Erasure):** Deleting a document, case, or account must permanently remove both PostgreSQL records and encrypted storage blobs.
- **Audit Logging:** Log security-relevant events (login, failed login, case deletion, document upload/delete, LLM model/prompt/corpus versions) without logging raw PII or secrets.

---

## 7. Threat Model & OWASP Considerations

| Threat / OWASP Risk | LegalTech Impact | Planned Mitigation |
| :--- | :--- | :--- |
| **Broken Access Control (A01)** | One citizen reads another citizen's legal complaint or uploaded evidence | Server-side ownership checks on every query + UUID primary keys |
| **Prompt Injection / Jailbreak (LLM01)** | Malicious input forces AI to fabricate sections or bypass legal disclaimers | System prompt separation, structured JSON output schemas, mandatory post-LLM citation verification |
| **Sensitive Data Exposure (A02 / LLM06)** | Aadhaar/PAN/case details leaked to logs or third-party LLM | Server-side PII masking, encrypted private storage, no user data in ChromaDB, redacted logs |
| **Hallucinated Legal Citations (Legal Safety)** | User relies on non-existent IPC/BNS section or fake judgment | Dual retrieval (ChromaDB + BM25) + deterministic citation verifier rejecting unverified references |
| **Delayed Emergency Response** | User in physical danger stuck in AI intake loop | Rule-based emergency detector independent of LLM surfacing India `112` immediately |
| **Malicious File Upload (A03/A04)** | Crafted PDF exploits parser or causes memory exhaustion | Size limits, magic-byte validation, isolated PyMuPDF/OCR worker timeouts |

