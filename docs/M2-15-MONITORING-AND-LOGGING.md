# NyayaAI — M2-15 Monitoring, Logging & Alerting Plan

**Date:** 2027-01-01

## 1. Built-In Observability
- **Liveness:** `GET /api/v1/health` (independent of DB/Redis/Chroma; Render `healthCheckPath`).
- **Readiness:** `GET /api/v1/ready` (`503` sanitized JSON when Postgres or required Redis is down).
- **RAG Diagnostics:** `GET /api/v1/retrieval/health` (reports BM25/vector flags & corpus coverage).
- **Correlation IDs:** Validated `X-Correlation-ID` propagated through Next.js BFF → FastAPI → `200`/`HTTPException`/`204` responses and exposed via CORS.
- **Secret-Safe Logging:** `sanitize_redis_error()`, `sanitize_error_text()`, Pydantic `hide_input_in_errors=True`, and `repr=False` / `SecretStr` prevent leaking passwords, JWTs, API keys, DSNs, or full complaint text.

## 2. Recommended Production Alerts

| Alert | Trigger Threshold | Severity | First Response |
| :--- | :--- | :--- | :--- |
| Backend Down | `/api/v1/health` fails `3` consecutive probes | **Critical** | Check Render Events/Logs; rollback latest deploy if boot crash |
| Dependency Outage | `/api/v1/ready` returns `503` for `> 2 min` | **Critical** | Identify Postgres vs Redis; verify TLS/quotas/service status |
| Rate-Limiter Fail-Closed | Surge in HTTP `503` with `Retry-After: 60` | **High** | Redis connectivity/memory pressure (`noeviction` full?); do NOT switch to memory |
| Elevated 5xx / Latency | `5xx > 2%` or `p95 > 2s` for `5 min` | **High** | Correlate via `X-Correlation-ID` across Vercel & Render logs |
| Gemini API Quota/Errors | `provider_error` rate spike | **Medium** | Inspect Google Cloud billing/quota; verify abstention path stays clean |
| Persistent Disk Usage | Chroma / doc disk `> 80%` | **Medium** | Snapshot & expand disk before hitting write failures |
| Error Tracking & Metrics | Integrate Sentry / OpenTelemetry / Prometheus | **Post-Launch** | Optional deps noted in `backend/requirements.txt` |
