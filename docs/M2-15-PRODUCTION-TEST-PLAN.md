# NyayaAI — M2-15 Production Verification Test Plan

**Date:** 2027-01-01  
**Status:** **`NOT_RUN`** — Execute only **after** explicit deployment approval and live rollout.

## 17-Point Post-Deployment Smoke & E2E Checklist

| # | Check | Expected Result | Status |
| ---: | :--- | :--- | :--- |
| 1 | Render service startup | `nyayaai-backend` live, zero startup `ValidationError` | `NOT_RUN` |
| 2 | Liveness probe | `GET /api/v1/health` → `200`, headers `nosniff`, `DENY`, `no-store`, `HSTS` | `NOT_RUN` |
| 3 | Readiness probe | `GET /api/v1/ready` → `200` (`postgresql.ready=true`, `redis.ready=true`) | `NOT_RUN` |
| 4 | Vercel frontend loads | `https://<prod>.vercel.app/` renders `200`, no console/runtime errors | `NOT_RUN` |
| 5 | BFF → Render connectivity | `/api/v1/health` proxy returns `200` with `X-Correlation-ID` | `NOT_RUN` |
| 6 | Register & Login | Creates user / logs in; cookie has `HttpOnly`, `Secure`, `SameSite=Lax` | `NOT_RUN` |
| 7 | Protected routes unauth | `/api/v1/conversations`, `/api/v1/documents`, `/api/v1/sources` return `401` | `NOT_RUN` |
| 8 | Logout revocation | `POST /api/auth/logout` bumps `token_version`; old JWT returns `401` | `NOT_RUN` |
| 9 | PostgreSQL CRUD | Create, rename, list, delete conversation persists across refresh | `NOT_RUN` |
| 10 | Redis rate limiting | Burst past limit returns `429` + `Retry-After` (multi-worker safe) | `NOT_RUN` |
| 11 | ChromaDB connectivity | Private heartbeat `200`, counts match (`50`/`50` or `801`/`450`), `3072`-dim | `NOT_RUN` |
| 12 | Constitution retrieval | Article 14 / 21 / 32 queries return verified verbatim text & citations | `NOT_RUN` |
| 13 | BNS retrieval | Section 103 & Section 106 (`106(2)` labeled `NOT_IN_FORCE`) | `NOT_RUN` |
| 14 | Citation verification | No fabricated section numbers/chunk IDs; SHA-256 visible | `NOT_RUN` |
| 15 | IPC abstention | IPC Section 302 abstains cleanly (`0` LLM calls, honest warnings) | `NOT_RUN` |
| 16 | Multilingual & follow-up | Hindi/Gujarati/mixed detection + ambiguous follow-up clarification | `NOT_RUN` |
| 17 | Bundle & log secret check | Zero `GOOGLE_API_KEY`, `JWT_SECRET_KEY`, DSNs, or `localhost` in Vercel JS/logs | `NOT_RUN` |

*(Do **not** claim NyayaAI is live until all authorized checks above are executed and recorded with real outputs.)*
