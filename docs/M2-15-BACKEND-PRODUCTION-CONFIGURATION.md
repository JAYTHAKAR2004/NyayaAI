# NyayaAI — M2-15 Backend Production Configuration

**Date:** 2027-01-01

## 1. Entry Point, Runtime & Startup Command

| Setting | Verified Value |
| :--- | :--- |
| Root Directory on Render | **`backend`** *(CRITICAL: relative paths `reports/constitution_chunks_v2/chunks.jsonl`, `data/legal_corpus/bns/bns_chunks.jsonl`, and `data/legal_sources/bns/bns_source_manifest.json` resolve from `backend/`!)* |
| FastAPI Entry Point | `app.main:app` (`backend/app/main.py`) |
| Python Version | **`3.12.6`** (matches verified local venv) |
| Requirements File | **`backend/requirements.txt`** *(Do **NOT** use `requirements-minimal.txt` — it omits `cryptography==51.0.1`!)* |
| Build Command | `pip install --no-cache-dir -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --log-level info` |
| Health Check Path | **`/api/v1/health`** (liveness — always `200` independent of DB/Redis/Chroma) |
| Readiness Check Path | **`/api/v1/ready`** (`200` when Postgres + required Redis are ready; `503` sanitized otherwise) |

## 2. Corpus Files Required at Runtime

Verified **tracked in Git** (`git ls-files`):
- `backend/reports/constitution_chunks_v2/chunks.jsonl` (`801` chunks)
- `backend/reports/constitution_chunks_v2/chunk_audit_report.md`
- `backend/reports/constitution_chunks_v2/chunk_stats.json`
- `backend/data/legal_sources/bns/bns_source_manifest.json`

**CRITICAL DEPLOYMENT CATCH (`.gitignore:34`):**
`backend/data/legal_corpus/bns/bns_chunks.jsonl` exists on local disk (`True`), **but is GITIGNORED by `.gitignore:34:/backend/data/`!** If deployed to Render directly from GitHub without fixing this (either force-adding/unignoring the public BNS corpus JSONL or mounting/provisioning it onto a persistent disk / build step), **all BNS 2023 retrieval will fail to initialize on Render** (`BNS BM25 retriever unavailable`)!

## 3. Production Startup Fail-Closed Rules (`backend/app/core/config.py`)

When `ENVIRONMENT=production`, `Settings` **refuses to start** unless:
1. `JWT_SECRET_KEY` is `>= 32` chars and not a weak/placeholder string.
2. `BACKEND_CORS_ORIGINS` is non-empty, HTTPS-only, no `*`, no `localhost`/loopback, no credentials/paths/queries.
3. `RATE_LIMIT_BACKEND=redis` (mandatory when `WEB_CONCURRENCY > 1`).
4. `REDIS_URL` uses TLS **`rediss://`** (plaintext `redis://` is rejected!).
5. `DOCUMENT_ENCRYPTION_ENABLED=true`.
6. `PARSER_BACKEND=sidecar` with valid `PARSER_SIDECAR_URL` and `PARSER_SIDECAR_TOKEN` (`>= 32` chars, non-weak).

## 4. Document Storage Ephemeral Filesystem Warning

`LocalPrivateStorageService` stores encrypted user uploads in `DOCUMENT_STORAGE_DIR` (default `private_storage/documents`). **Render web service local disks are ephemeral.** Before enabling user document uploads in production, either:
- Mount a **Render Persistent Disk** (single-instance `WEB_CONCURRENCY=1` only; requires paid plan; disables zero-downtime multi-instance autoscaling), **OR**
- Implement an object-storage adapter (e.g., encrypted S3/R2 compatible store — requires architecture approval).
