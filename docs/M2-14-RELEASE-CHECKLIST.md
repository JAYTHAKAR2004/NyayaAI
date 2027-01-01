# NyayaAI — M2-14 Release Checklist

**Date:** 2027-01-01  
**Target State:** Release Candidate Review

## Completed Engineering Gates
- [x] Approved stack compliance verified (`ChromaDB` preserved, no `pgvector`, provider-independent LLM interface).
- [x] Secret scan across `backend/app`, `backend/scripts`, `frontend/src`, `infrastructure`: `0` hardcoded secrets.
- [x] Safety lock flags confirmed `False` / unset.
- [x] FastAPI `SecurityHeadersMiddleware` + explicit CORS allowlists implemented & tested.
- [x] Next.js `next.config.ts` security headers added.
- [x] BFF proxy forwards validated `Idempotency-Key` and preserves `X-Correlation-ID` on `204`.
- [x] Stale build-inlined backend URLs removed from `/login` and browser network errors.
- [x] Stale `/api/v1/documents` "not built" UI notices updated honestly on `/dashboard` & `/documents`.
- [x] Frontend `npm audit --omit=dev`: `0` vulnerabilities.
- [x] Python `pip check`: `0` broken requirements.
- [x] All `11` frontend test files (`51/51`), `tsc`, scoped `eslint`, and `next build` (`20/20` pages) passed.
- [x] Offline performance & burst benchmarks recorded (`m214_bench.py`).
- [x] Pre-relocation backup checksums re-verified (`12/12 OK, 0 FAIL`).
- [x] Existing uncommitted work preserved; zero unauthorized commits/pushes.

## Open External / Owner-Approval Gates (Required Before `PRODUCTION-READY`)
- [ ] **Git Hygiene:** Owner review & commit of M2-10 through M2-14 working tree (and approval to delete 3 stray root files).
- [ ] **Infrastructure Artifacts:** Create production `infrastructure/docker/`, `infrastructure/nginx/` TLS config, and `.github/workflows/` CI/CD.
- [ ] **Live Infrastructure Re-verification:** Restart Docker Desktop and re-run live Redis/ChromaDB/parser-sidecar smoke checks.
- [ ] **TLS & Secrets:** Provision HTTPS termination, `rediss://` Redis TLS, strong prod JWT/AES/sidecar secrets via secret manager, explicit DB timeouts.
- [ ] **CSP Header:** Configure & verify `Content-Security-Policy` against Next.js 16 Turbopack in staging.
- [ ] **Python CVE Scan:** Run `pip-audit` in CI / dedicated audit venv.
- [ ] **Frontend Clean Install:** Run `npm ci` to remove extraneous `three`/WebXR packages from local `node_modules`.
- [ ] **Restore Drill & Automated Backups:** Execute isolated disposable restore drill and schedule encrypted off-site backups.
- [ ] **Legal Review & Full Indexing:** Complete advocate review of candidate Q&A ground truth and authorize Gemini billing for remaining `1,151` chunks.
- [ ] **Live Gemini Evaluation:** Run authorized live Gemini eval tier (M2-13 `live_provider` currently `NOT_RUN`).
- [ ] **Missing Legal Sources:** Acquire & audit official IPC 1860 / BSA 2023 texts (keep IPC `source_missing` until ready).
- [ ] **Documents UI Wiring:** Build frontend upload/list/download/OCR status UI connected to M2-04 `/api/v1/documents`.
- [ ] **Observability & Alerting:** Add OpenTelemetry/Prometheus metrics, centralized logging, and alerting.
