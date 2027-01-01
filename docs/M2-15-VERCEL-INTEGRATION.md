# NyayaAI — M2-15 Vercel Frontend Integration Audit

**Date:** 2027-01-01  
**Mode:** Read-only audit (no deployment performed).

## 1. BFF Proxy Architecture (Verified)

Browser clients never call Render directly with a `localStorage` JWT. Instead:
1. Browser calls same-origin Next.js App Router routes:
   - `POST /api/auth/login` → calls `${backendUrl}/auth/login`, then `/users/me`, sets **`nyayaai_access_token`** cookie (`HttpOnly`, `SameSite=Lax`, `Secure` in `NODE_ENV=production`, `maxAge=1800`).
   - `POST /api/auth/register` → calls backend register/login, sets same cookie.
   - `GET /api/auth/session` → validates cookie via `${backendUrl}/users/me`.
   - `POST /api/auth/logout` → revokes `token_version` on backend & clears cookie.
   - `GET/POST/PUT/PATCH/DELETE /api/v1/[...path]` → verifies same-origin CSRF, forwards `Authorization: Bearer <cookie>`, `Content-Type`, validated `X-Correlation-ID`, and validated UUID `Idempotency-Key` (added in M2-14).
2. `getBackendApiBaseUrl()` (`frontend/src/lib/serverBackend.ts`) resolves runtime **`process.env.BACKEND_INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"`** (strips trailing slashes).

## 2. Vercel Project Configuration Checklist

| Setting | Value |
| :--- | :--- |
| Framework Preset | `Next.js` |
| Root Directory | **`frontend`** |
| Node.js Version | `22.x` (matches verified local `v22.17.0` and CI draft) |
| Install Command | `npm ci` *(also eliminates extraneous `three`/WebXR packages present locally!)* |
| Build Command | `npm run build` |
| Production Env Vars | `BACKEND_INTERNAL_API_URL=https://<render-service>.onrender.com/api/v1`, `APP_ORIGIN=https://<prod-domain>.vercel.app` |

## 3. Verified Production Safety Checks

- **No localhost in production:** Once `BACKEND_INTERNAL_API_URL` is configured in Vercel, server-side BFF calls hit Render over HTTPS. M2-14 already removed `API_BASE_URL` from `/login` and browser error messages.
- **No backend URL leaks on 503:** Verified in `frontend/tests/proxy-security.test.ts` — returns generic `BACKEND_UNAVAILABLE_MESSAGE`.
- **Cookie Security:** `NODE_ENV=production` on Vercel automatically sets `Secure`, `HttpOnly`, `SameSite=Lax`.
- **CSRF Protection:** Set `APP_ORIGIN` explicitly on Vercel so `verifySameOriginMutation()` checks against the exact HTTPS production origin rather than falling back to request `Host`.
- **Timeout Alignment:** BFF proxy uses `AbortSignal.timeout(45000)` (`15s` login, `10s` session). Note that Render Free/cold-start spin-ups can exceed `15s` — **use an always-on paid Render plan (`starter`+)** or keep-alive monitoring so login doesn't time out!
