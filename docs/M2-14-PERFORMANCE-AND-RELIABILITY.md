# NyayaAI — M2-14 Performance & Reliability Report

**Date:** 2027-01-01  
**Mode:** Controlled offline micro-benchmarks (zero live Gemini calls, zero Docker, zero uncontrolled load) + historical live probe reference from M2-10 (`2026-12-31`).

## 1. M2-14 Offline Benchmarks (`m214_bench.py`)

| Benchmark | Samples | Min | p50 | Mean | p95 | p99 | Max | Throughput |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Engine Initialization (`801` Const + `450` BNS) | `1` | — | — | `921.45 ms` | — | — | — | Cold start |
| Hybrid BM25 Retrieval (`10` legal queries × `3`) | `30` | `2.646 ms` | `50.706 ms` | `48.339 ms` | `70.055 ms` | `71.928 ms` | `124.904 ms` | **`20.69 QPS`** |
| Multilingual Analysis (`en`/`hi`/`gu`/`mixed`) | `100` | `0.077 ms` | `0.114 ms` | `0.237 ms` | `0.210 ms` | `4.305 ms` | `4.472 ms` | In-process CPU |
| Contextual Follow-Up Resolution | `50` | `0.037 ms` | `0.040 ms` | `0.198 ms` | `0.072 ms` | `0.637 ms` | `7.171 ms` | In-process CPU |
| `/api/v1/health` Burst (`8` workers, `40` reqs, `TestClient`) | `40` | `18.376 ms` | `63.315 ms` | `64.591 ms` | `94.535 ms` | `99.703 ms` | `101.451 ms` | **`102.08 RPS`** (`40/40` `200`) |

## 2. Historical Live Infrastructure Latencies (M2-10, `2026-12-31` — Reference Only)

*Not re-run live on `2027-01-01` because Docker Desktop (Redis/ChromaDB) is stopped.*

| Live Probe | Samples | Min | p50 | Max |
| :--- | ---: | ---: | ---: | ---: |
| PostgreSQL `SELECT 1` | `10` | `0.88 ms` | **`1.14 ms`** | `3.01 ms` |
| Redis `PING` | `10` | `1.39 ms` | **`2.26 ms`** | `36.02 ms` |
| ChromaDB `/api/v2/heartbeat` | `5` | `11.64 ms` | **`18.24 ms`** | `216.23 ms` |
| FastAPI `/api/v1/health` | `10` | `11.85 ms` | **`16.90 ms`** | `583.63 ms` |
| FastAPI `/api/v1/retrieval/health` | `10` | `13.55 ms` | **`30.66 ms`** | `407.53 ms` |

## 3. Reliability & Failure-Mode Controls

- **Fail-Closed Redis:** When Redis is unreachable, rate-limited routes and document admission return HTTP `503` with `Retry-After` (never silently bypassing limits).
- **Liveness vs Readiness Separation:** `/api/v1/health` stays `200` even during Redis/DB outage while `/api/v1/ready` returns `503` with sanitized status (zero credential/host leakage).
- **Deterministic Abstention:** Missing IPC corpus & ambiguous follow-ups return explicit abstention/clarification with **`0` LLM calls**.
- **Provider Error Isolation:** LLM failures return sanitized `provider_error` without persisting partial assistant turns or orphan conversations.
- **No Uncontrolled Load Testing:** Multi-node load/soak testing (k6/Locust) against staging with live Postgres/Redis/ChromaDB/sidecar remains pending before public launch.
