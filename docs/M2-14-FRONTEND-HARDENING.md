# NyayaAI — M2-14 Frontend Hardening Summary

**Date:** 2027-01-01  
**Scope:** Minimal security headers, BFF forwarding correctness, removal of stale build-inlined backend URLs in UI copy, and accurate M2-04 `/api/v1/documents` backend status disclosure.

## 1. Changes Applied

| File | Change | Reason |
| :--- | :--- | :--- |
| `frontend/next.config.ts` | Added `async headers()` applying `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy: camera=(), microphone=(), geolocation=()` across `/:path*`. | Defense-in-depth browser security headers at the Next.js layer. |
| `frontend/src/app/api/v1/[...path]/route.ts` | Forwarded validated UUID `idempotency-key` header (`^[0-9a-fA-F]{8}-...-[0-9a-fA-F]{12}$`). Cleaned up redundant `204` conditional branch and preserved `x-correlation-id` on `204` responses. | Prevents BFF from silently stripping `Idempotency-Key` required by `POST /api/v1/documents/upload` and preserves traceability on `204 DELETE`. |
| `frontend/src/app/login/page.tsx` | Removed `API_BASE_URL` import and updated footer copy to describe authenticating through the server-side API proxy with HttpOnly cookies. | Eliminates leaking build-inlined `NEXT_PUBLIC_API_URL` (e.g., `http://localhost:8000/api/v1`) on the unauthenticated login page when runtime `BACKEND_INTERNAL_API_URL` differs. |
| `frontend/src/services/api.ts` | Replaced `${API_BASE_URL}` in timeout/network error messages with generic `"the NyayaAI backend service"`. | Avoids confusing users with stale build-time URLs/ports in runtime errors. |
| `frontend/src/app/dashboard/page.tsx` | Removed hardcoded `"port 8000"` error hint; updated Documents & OCR card & notice from `"Backend upload API not yet built"` to accurately state M2-04 backend API is built while frontend upload UI is pending. | Prevents misleading/stale product status while maintaining honesty about unconnected UI. |
| `frontend/src/app/documents/page.tsx` | Updated notice from `"API Not Yet Implemented"` to `"Document Upload UI Not Yet Connected (Backend M2-04 API Ready)"` — still honestly discloses OCR sidecar deployment is pending and shows no fake uploads. | Aligns UI with actual repository state per `AGENTS.md` §4 Rule 3 & §5. |

## 2. Frontend Security Verification

- **Token Storage:** Zero `localStorage`/`sessionStorage` JWT storage; session lives exclusively in `HttpOnly`, `SameSite=Lax`, `Secure` (prod) cookie (`nyayaai_access_token`).
- **XSS Safety:** Zero active `dangerouslySetInnerHTML` or `.innerHTML` usage (`bnsMarkdown.ts` and `SafeMarkdown.tsx` render sanitized text/React nodes only).
- **Open Redirect Protection:** `login/page.tsx` `getSafeNextPath()` rejects non-relative or `//` URLs.
- **External Links:** All `target="_blank"` anchors use `rel="noreferrer"` or `rel="noopener noreferrer"`.

## 3. Known Frontend Tech Debt (Documented)

- `frontend/tests/register-alias.mjs` does not resolve `next/*` bare imports or `.tsx` files (verification uses scratch loader `tsx-loader.mjs` backed by `typescript`).
- Unscoped `npm run lint` previously hung >21 min; scoped `npx eslint --max-warnings=0 <files>` passes cleanly.
- `frontend/src/app/documents/page.tsx` does not yet provide file upload/list/download/OCR UI wired to the M2-04 backend endpoints.
- Content Security Policy (CSP) header is deferred pending Next.js 16/Turbopack nonce configuration testing in staging.
