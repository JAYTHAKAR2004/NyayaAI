# NyayaAI — M2-14 Observability & Operations Guide

**Date:** 2027-01-01

## 1. Health, Readiness & Diagnostics Endpoints

| Endpoint | Purpose | Auth | Failure Behavior |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/health` | Liveness probe (independent of DB/Redis) | Public | Always `200` while event loop responds |
| `GET /api/v1/ready` | Readiness probe (checks Postgres + configured Redis; reports optional ChromaDB status) | Public | `503` with sanitized JSON (zero hosts/credentials) |
| `GET /api/v1/retrieval/health` | Hybrid RAG corpus readiness snapshot (loaded BM25/vector flags) | Public / Auth per route | Reports corpus availability honestly |
| `GET /api/v1/sources` | Source registry provenance & legal review status | JWT required | `401` if unauthenticated |

## 2. Correlation ID Traceability

- `frontend/src/app/api/v1/[...path]/route.ts` forwards validated incoming `x-correlation-id` (`^[A-Za-z0-9._-]{1,64}$`) and returns `x-correlation-id` (including on `204` responses as of M2-14) and `retry-after`.
- `backend/app/api/v1/endpoints/retrieval.py` emits `X-Correlation-ID` on both `200` and `HTTPException` responses.
- `backend/app/main.py` exposes `X-Correlation-ID` and `Retry-After` via CORS `expose_headers`.

## 3. Safe Logging & Secret Redaction

- Logs emit structured context (`query_id`, `user_id`, `conversation_id`, `error_type`, `redis_target` sanitized) without passwords, JWTs, API keys, DB URLs, or full legal conversation text.
- `Settings.__init__()` replaces invalid Pydantic input values with `"[REDACTED]"` before raising `ValidationError`.
- `sanitize_redis_error()` and `sanitize_error_text()` scrub URLs and API keys from warning/error logs.

## 4. Operational Metrics & Monitoring Gaps

- **Present:** `DocumentObservability` (`backend/app/core/document_metrics.py`) records in-process admission rejections and publish failures; `UnifiedHybridRAGEngine.metrics` tracks retrieval timings.
- **Pending (Production Launch):** Prometheus/OpenTelemetry exporter (`opentelemetry-*` is listed as optional in `requirements.txt`), centralized log aggregation, alerting rules (5xx spike, Redis 503, DB connection pool saturation, disk `< 10 GB`), and uptime monitoring.
