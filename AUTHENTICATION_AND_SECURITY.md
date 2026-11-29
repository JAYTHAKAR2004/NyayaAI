# Authentication & Security Architecture

| Metadata | Value |
| :--- | :--- |
| **Document Name** | AUTHENTICATION_AND_SECURITY.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | CORS Implemented; Auth, RBAC, Encryption & Audit Controls Planned |

---

## 1. Current Verified Security Controls

The following controls are **implemented and verified** in the repository today:
- **CORS Allow-List (`backend/app/main.py`, `backend/app/core/config.py`):** Configured via `BACKEND_CORS_ORIGINS` (default `["http://localhost:3000"]`) instead of wildcard `*` with credentials.
- **Secret Hygiene (`.gitignore`, `backend/.gitignore`, `frontend/.gitignore`):** `.env`, `.env.local`, `*.pem`, and `*.key` are ignored by Git; no credentials are hardcoded in source files.
- **Client-Side Privacy & Safety UX:**
  - Explicit sensitive-data privacy warning on document upload ([`DocumentUpload.tsx`](frontend/src/components/documents/DocumentUpload.tsx)).
  - Rule-based client-side India `112` emergency banner ([`EmergencyGuidanceBanner.tsx`](frontend/src/components/complaint/EmergencyGuidanceBanner.tsx)).
  - Destructive action confirmation modals ([`ConfirmationModal.tsx`](frontend/src/components/common/ConfirmationModal.tsx)).
  - Honest offline/OCR status reporting (frontend never fakes OCR completion).

> **Important:** User authentication, password hashing, JWT issuance, RBAC, rate limiting, server-side encryption at rest, PII masking, and audit logging are **Planned** and **not yet implemented** in `backend/`.

---

## 2. Planned Authentication & Session Architecture

- **Registration & Login:** `POST /api/v1/auth/register` and `POST /api/v1/auth/login` using Pydantic email/password validation.
- **Password Security:** Hash passwords with **Argon2id** (`argon2-cffi`) or **bcrypt** (`bcrypt`) with per-user salts; never store plaintext passwords or log credentials. Minimum password length >= 10 characters with breach/complexity checks.
- **Token Management:**
  - Short-lived **JWT Access Tokens** (15–30 minutes) signed with `HS256` or `RS256` using `SECRET_KEY` loaded from environment variables.
  - Long-lived **Refresh Tokens** (7–14 days) stored hashed (`SHA-256`) in PostgreSQL `sessions` table to support rotation and immediate revocation on logout or password change.
  - Prefer `HttpOnly`, `Secure`, `SameSite=Lax` cookies for browser token transport in production.

---

## 3. Planned Authorization & RBAC

- **Roles:** `citizen`, `student`, `researcher`, `admin`.
- **Resource Ownership Enforcement (IDOR Prevention):** Every `GET`, `PATCH`, `DELETE`, `/chat`, `/analyze`, and `/draft` handler must verify `resource.user_id == current_user.id` at the service/database query level (never trusting client-supplied `user_id` fields).

---

## 4. API Security, Validation, CORS & Rate Limiting

- **Input Validation:** Strict Pydantic v2 schemas for all request bodies, query params, and path UUIDs; enforce maximum prompt lengths to prevent token-exhaustion DoS.
- **CORS:** Restrict `BACKEND_CORS_ORIGINS` to explicit production domain(s) and narrow `allow_methods` / `allow_headers` before production deployment.
- **Rate Limiting (Planned):** Sliding-window throttling per IP/user (e.g., `60 req/min` general API, `10 req/min` LLM/RAG endpoints, `5 req/min` auth login attempts).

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

