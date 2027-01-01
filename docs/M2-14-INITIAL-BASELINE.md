# NyayaAI — M2-14 Initial Baseline

**Date:** 2027-01-01  
**Milestone:** M2-14 — Complete Production Readiness, Security Hardening, Final Integration, Testing & Engineering Closure  
**Repository:** `D:\Downloads\BEST AI PROJECTS\NyayaAI`  
**Branch:** `feature/redis-rate-limiter` (tracking `origin/feature/redis-rate-limiter`)  
**HEAD Commit:** `35a8de94737df806ffa0d0ee86125c3279b57cd5` (`feat: integrate grounded legal assistant and retrieval API`)

## 1. Recent Commit History

| Commit | Summary |
| :--- | :--- |
| `35a8de9` | `feat: integrate grounded legal assistant and retrieval API` |
| `905d311` | `feat: complete M2-05 legal RAG infrastructure and verification` |
| `4e75cdb` | `feat(m2-04): complete document pipeline and production hardening` |
| `119bb91` | `feat(m2-04): integrate hardened OCR parser sandbox` |
| `5b7dfee` | `feat(m2-04): implement document worker v2` |

## 2. Working Tree Snapshot (Pre-M2-14 Edits)

- `git status --short` entries: **51** (`17` modified tracked files, `34` untracked files/dirs from M2-10 through M2-13 plus earlier `docs/M2-14-PRODUCTION-READINESS-REPORT.md`).
- `git diff --cached --stat`: **empty** (`0` staged entries).
- `git diff --stat` (unstaged tracked): `17 files changed, 1548 insertions(+), 222 deletions(-)`.
- `git diff --check`: exit code **`0`** (LF/CRLF warnings only).
- All pre-existing uncommitted work was preserved verbatim. No `git reset`, `git clean`, `git commit`, or `git push` was performed.

## 3. Environment & Infrastructure Snapshot

| Item | Verified Value |
| :--- | :--- |
| `C:` Free / Used | `12.22 GB` free / `182.89 GB` used |
| `D:` Free / Used | `138.37 GB` free / `203.42 GB` used |
| Docker Desktop | **Stopped** (`npipe:////./pipe/dockerDesktopLinuxEngine` not present); **not restarted** |
| Local PostgreSQL (`localhost:5432`) | **Reachable** — `alembic_version = a8d3f1c9e4b2` |
| Live Redis / ChromaDB | **Unavailable** (Docker Desktop stopped) |
| CI/CD (`.github/`) | **Absent** (`NO .github DIR`) |
| `infrastructure/docker/` & `infrastructure/nginx/` | **Empty directories** |
| `infrastructure/m205-verify/` | `.env.example`, `docker-compose.m205.yml` |
| `infrastructure/parser-sandbox/` | `Dockerfile`, `docker-compose.parser.yml`, `seccomp-parser.json`, `seccomp-sidecar.json`, `sidecar_server.py` |
| Pre-relocation backup | `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` — `13` files, `40.92 MiB`, `SHA256SUMS.txt`: **`12/12 OK, 0 FAIL`** |

## 4. Environment File Hygiene (Key Names Only — Zero Values Printed)

| File | Keys Present |
| :--- | :--- |
| `backend/.env` | `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `API_V1_PREFIX`, `BACKEND_CORS_ORIGINS`, `DATABASE_URL`, `JWT_SECRET_KEY`, `GOOGLE_API_KEY`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL_NAME`, `RATE_LIMIT_BACKEND`, `WEB_CONCURRENCY`, `REDIS_URL` (`13` keys) |
| `backend/.env.example` | `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `API_V1_PREFIX`, `BACKEND_CORS_ORIGINS`, `DATABASE_URL` (`6` keys — **drifted/outdated**) |
| `frontend/.env.local` | `NEXT_PUBLIC_API_URL` (`1` key) |
| `infrastructure/m205-verify/.env.example` | Present |

## 5. Active Safety Lock Flags (Confirmed Locked)

- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`backend/app/rag/indexing/v2_vector_indexer.py:48`)
- `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_constitution_v2.py:57`)
- `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`backend/scripts/index_bns_v2.py:65`)
- `NYAYAAI_ENABLE_V2_INDEXING`: unset / required in `os.environ`
- `RAG_ENABLE_V2_VECTOR_RETRIEVAL = False` (`backend/.env` runtime config)

## 6. Repository Hygiene Observations

Three stray files exist in the repository root (likely from historical shell redirection typos; **left untouched** pending owner approval to delete):

| Filename | Bytes | Last Modified |
| :--- | ---: | :--- |
| `erve amendment footnotes and legal provision metadata` | `16,653` | `2026-12-06 14:00:07` |
| `tatus --short` | `3,972` | `2026-12-12 10:16:05` |
| `titution structural audit v2 and legal chunker v2` | `1,417` | `2026-12-06 14:00:07` |
