# NyayaAI — M2-15 CORS & Security Configuration

**Date:** 2027-01-01

## 1. CORS Policy (`backend/app/main.py` — Hardened in M2-14)

- **Origins (`BACKEND_CORS_ORIGINS`):**
  - Production **rejects** `*`, HTTP origins, `localhost`, loopback IPs (`127.0.0.1`, `::1`), credentials, paths, or query parameters.
  - Set ONLY to approved Vercel HTTPS production domain(s) (and explicitly approved preview domains, if needed — never wildcards!).
- **Credentials:** `allow_credentials=True`
- **Allowed Methods (explicit):** `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`
- **Allowed Headers (explicit):** `Authorization`, `Content-Type`, `Idempotency-Key`, `X-Correlation-ID`, `Accept`, `Origin`
- **Exposed Headers:** `X-Correlation-ID`, `Retry-After`

*(Because Next.js BFF handles browser-to-Render server-side, browsers normally never hit Render cross-origin — CORS serves as strict defense-in-depth!)*

## 2. HTTP Security Headers

| Header | FastAPI (`backend/app/main.py`) | Next.js (`frontend/next.config.ts`) |
| :--- | :--- | :--- |
| `X-Content-Type-Options` | `nosniff` | `nosniff` |
| `X-Frame-Options` | `DENY` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | `camera=(), microphone=(), geolocation=()` |
| `Cache-Control` | `no-store` (on `/api/*`) | Managed per route (`cache: "no-store"` on BFF fetch) |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` (`production` only) | Enforced by Vercel edge HTTPS |
| `Content-Security-Policy` | N/A (JSON API) | **Pending** staging nonce/hash tuning |

## 3. Additional Production Security Boundaries

- OpenAPI/Swagger/ReDoc disabled when `ENVIRONMENT=production` (`/docs`, `/redoc`, `/openapi.json` → `404`).
- Rate limiting fails closed (`503` + `Retry-After: 60`) when Redis is unreachable.
- `TRUSTED_PROXIES`: Configure carefully on Render — Render's edge proxy sets `X-Forwarded-For`; verify trusted hop count before adding broad CIDRs (`uvicorn --proxy-headers` is enabled in draft `render.yaml`).
- Non-advocate legal disclaimer and rule-based `112` emergency check remain active and independent of LLM calls.
