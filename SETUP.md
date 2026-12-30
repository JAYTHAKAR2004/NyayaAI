# Development Setup Guide

| Metadata | Value |
| :--- | :--- |
| **Document Name** | SETUP.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.1 |
| **Last Updated** | 2026-12-18 |
| **Status** | Verified for Frontend, FastAPI Core, PostgreSQL Migrations & Local Redis 7.4 Rate Limiting; Full-Stack Production Docker/Nginx Planned |

---

## 1. Prerequisites (Windows)

- **Node.js** v20+ and **npm** (for `frontend/`)
- **Python** 3.11+ (3.12 verified for `backend/`)
- **Git**
- **PostgreSQL** 15+ (for local relational persistence and Alembic migrations)
- **Docker Desktop** (required for running the local Redis 7.4 container via `backend/docker-compose.redis.yml`; full production Compose/Nginx deployment remains planned)

All commands below use **Windows PowerShell**.

---

## 2. Repository Setup

```powershell
git clone https://github.com/JAYTHAKAR2004/NyayaAI.git
Set-Location NyayaAI
```

---

## 3. Frontend Setup (`frontend/`) — Verified

1. Install dependencies:
```powershell
Set-Location frontend
npm install
```

2. (Optional) Configure local API base URL in `frontend\.env.local` (defaults to `http://localhost:8000/api/v1` if omitted):
```powershell
Set-Content -Path .env.local -Value "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1"
```

3. Run the development server:
```powershell
npm run dev
```
Open `http://localhost:3000`.

4. Verify TypeScript, ESLint, and production build:
```powershell
npx tsc --noEmit
npm run lint
npm run build
```

---

## 4. Backend Setup (`backend/`) — FastAPI, Database & Redis Rate Limiting

1. Create and activate a Python virtual environment from the repository root:
```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

2. Install dependencies:
> **Note on `requirements.txt` vs `requirements-minimal.txt`:** `backend/requirements.txt` is a broad pinned environment export, while `backend/requirements-minimal.txt` contains the curated core runtime packages (`fastapi`, `uvicorn[standard]`, `SQLAlchemy`, `psycopg`, `alembic`, `PyJWT`, `pwdlib`, `argon2-cffi`, `redis==5.2.1`, `chromadb`, `rank-bm25`, `langchain-google-genai`, `pypdf`, `pytest`).

```powershell
# Recommended curated dependencies (includes redis==5.2.1)
pip install -r requirements-minimal.txt

# Or full pinned requirements
pip install -r requirements.txt
```

3. Configure environment variables starting from [`backend/.env.example`](backend/.env.example):
```powershell
Copy-Item .env.example .env
```

Verified contents of [`backend/.env.example`](backend/.env.example):
```env
APP_NAME=NyayaAI
APP_VERSION=1.0.0
ENVIRONMENT=development

API_V1_PREFIX=/api/v1
BACKEND_CORS_ORIGINS=["http://localhost:3000"]

DATABASE_URL=postgresql+psycopg://nyayaai_user:2004@localhost:5432/nyayaai_db
```

In `backend/.env`, set a non-blank `JWT_SECRET_KEY` (and `GOOGLE_API_KEY` when testing Gemini workflows). To enable distributed Redis rate limiting locally with `backend/docker-compose.redis.yml`, add:
```env
RATE_LIMIT_BACKEND=redis
WEB_CONCURRENCY=1
REDIS_URL=redis://127.0.0.1:6379/0
```
*(Optional Redis settings and defaults in `backend/app/core/config.py`: `RATE_LIMIT_BACKEND="memory"` default, `REDIS_TIMEOUT_SECONDS=0.5`, `REDIS_KEY_PREFIX="nyayaai:{rl}:v1"`. In `ENVIRONMENT=production`, `JWT_SECRET_KEY` must be a strong >=32-char secret, CORS origins must be non-loopback HTTPS, `WEB_CONCURRENCY > 1` requires `RATE_LIMIT_BACKEND=redis`, and `REDIS_URL` requires `rediss://` TLS.)*

4. Start Redis 7.4 locally (when `RATE_LIMIT_BACKEND=redis`):
Inspect [`backend/docker-compose.redis.yml`](backend/docker-compose.redis.yml) and start the dedicated `nyayaai-redis` container (`redis:7.4-alpine`, `--maxmemory 256mb`, `--maxmemory-policy noeviction`, `--save ""`, `--appendonly no`, loopback-only `127.0.0.1:6379:6379`):
```powershell
docker compose -f backend/docker-compose.redis.yml config
docker compose -f backend/docker-compose.redis.yml up -d --wait
docker ps --filter name=nyayaai-redis
docker inspect --format='{{.State.Health.Status}}' nyayaai-redis
docker exec nyayaai-redis redis-cli PING
```
Expected health status is `healthy` and `PING` output is `PONG`.

5. Start the FastAPI development server from `backend/`:
```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

6. Verify health, readiness, and root endpoints in another PowerShell window:
```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/ready
```
- `GET /api/v1/health` is the **liveness** probe and remains `200` (`"healthy"`) independently of PostgreSQL and Redis availability.
- `GET /api/v1/ready` is the **readiness** probe; it verifies PostgreSQL (`SELECT 1`) and, when `RATE_LIMIT_BACKEND=redis`, performs an actual Redis `PING`, returning HTTP `200` when ready or HTTP `503` when either dependency is unavailable.
- Interactive Swagger UI is available at `http://127.0.0.1:8000/docs` in non-production environments (disabled in `ENVIRONMENT=production`).

---

## 5. Database, Vector Retrieval & Deployment Status

- **PostgreSQL Setup (Implemented):** `backend/app/db/` and `backend/migrations/versions/` contain SQLAlchemy 2.0 models and Alembic migrations. Configure `DATABASE_URL` in `backend/.env` and apply migrations via `alembic upgrade head` in `backend/`.
- **ChromaDB & Corpus Status (Partially Active / Optional):** Offline BM25/JSONL retrieval and ingestion scripts exist for the Constitution and BNS corpora (`backend/app/rag/`, `scripts/ingestion/`). Vector retrieval via ChromaDB (`CHROMA_HOST=127.0.0.1`, `CHROMA_PORT=8002`, `CHROMA_V2_COLLECTION=nyayaai_constitution_v2`) is optional and disabled by default (`RAG_ENABLE_V2_VECTOR_RETRIEVAL=False`); `/api/v1/ready` reports ChromaDB separately (`not_checked` or `optional_not_verified`) without blocking readiness.
- **Full-Stack Production Docker & Nginx Setup (Planned):** `infrastructure/docker/` and `infrastructure/nginx/` remain empty/planned for unified production deployment orchestration. Dedicated Redis 7.4 local setup uses `backend/docker-compose.redis.yml`.

---

## 6. Running Tests

- **Frontend Checks (Verified):**
```powershell
Set-Location frontend
npx tsc --noEmit
npm run lint
npm run build
```
- **Backend Offline & Unit Tests (`backend/tests/`):**
  `backend/tests/conftest.py` forces `ENVIRONMENT=test` and defaults `RATE_LIMIT_BACKEND=memory` / `REDIS_URL=""` so offline unit and mocked tests (`test_health.py`, `test_rate_limiter.py`, `test_redis_client.py`, `test_redis_lua.py`, `test_redis_registry.py`, `test_redis_store.py`) do not depend on local `.env` Redis settings:
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest tests/test_health.py tests/test_rate_limiter.py tests/test_redis_client.py tests/test_redis_lua.py tests/test_redis_registry.py tests/test_redis_store.py -v
```
- **Live Redis 7.4 Integration Tests (`tests/test_redis_live_integration.py`):**
  Requires `nyayaai-redis` running on `127.0.0.1:6379` (via `docker compose -f backend/docker-compose.redis.yml up -d --wait`) and `redis==5.2.1` installed in `backend/.venv`. Tests isolate all keys under a per-test prefix and clean up via `SCAN` + `DEL` (never `FLUSHDB`):
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest tests/test_redis_live_integration.py -v
```
- **Full Backend Test Suite:**
  Ensure `nyayaai-redis` is running before running the entire `tests/` directory (target `tests/` rather than root diagnostic scripts):
```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

---

## 7. Common Setup Issues

- **PowerShell `&&` syntax error:** Windows PowerShell 5.1 does not support `&&`; use `;` or separate lines.
- **PowerShell `.venv` activation blocked:** Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- **CORS blocked between `:3000` and `:8000`:** Ensure `BACKEND_CORS_ORIGINS` in `backend/.env` is valid JSON (e.g. `["http://localhost:3000"]`).
- **Frontend shows "FastAPI Backend Not Connected":** Start Uvicorn on port `8000` and click **Retry Connection** on `/dashboard`.

---

## 8. M2-04 Document Storage, Sandbox & OCR Configuration

- **Environment variables (`backend/app/core/config.py`):**
  - `DOCUMENT_STORAGE_DIR` (default `private_storage/documents`) — private encrypted object root (`objects/` + `staging/`). Production (`ENVIRONMENT=production`) enforces Linux `O_NOFOLLOW` and `libc.renameat2(RENAME_NOREPLACE)`.
  - `DOCUMENT_ENCRYPTION_KEY` / `DOCUMENT_ENCRYPTION_KEY_VERSION` (`v1`) / `DOCUMENT_LEGACY_ENCRYPTION_KEYS` — AES-256-GCM 32-byte keys (never committed or logged).
  - `DOCUMENT_MAX_FILE_SIZE_BYTES` (`15728640`), `DOCUMENT_MAX_USER_QUOTA_BYTES` (`104857600`), `DOCUMENT_MAX_USER_COUNT` (`50`), `DOCUMENT_MAX_PDF_PAGES` (`50`), `DOCUMENT_MAX_IMAGE_PIXELS` (`25000000`).
  - `DOCUMENT_MAX_CONCURRENT_JOBS` (`2`), `DOCUMENT_MAX_QUEUED_JOBS` (`32`), `DOCUMENT_STALE_JOB_SECONDS` (`300`), `DOCUMENT_MAX_PROCESSING_ATTEMPTS` (`3`), `DOCUMENT_OCR_TIMEOUT_SECONDS` (`30.0`).
  - `DOCUMENT_IDEMPOTENCY_TTL_SECONDS` (`604800`, 7 days), `DOCUMENT_INTENT_AUDIT_TTL_SECONDS` (`7776000`, 90 days) (`OD-16`).
  - Optional PostgreSQL controls (`P-02`, unset by default): `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS`, `DB_TCP_USER_TIMEOUT_MS`.
- **Parser Sidecar Backend Environment Variables (`backend/app/core/config.py`):**
  - `PARSER_BACKEND` (`auto` non-production default | `sidecar` | `docker_cli` | `subprocess`).
  - **Mandatory production policy (fail-closed, zero fallback):** `ENVIRONMENT=production` **must explicitly set `PARSER_BACKEND=sidecar`** along with valid `PARSER_SIDECAR_URL` and strong `PARSER_SIDECAR_TOKEN` (`>= 32` chars). Leaving `PARSER_BACKEND` unset (`auto`), setting `auto`, `docker_cli`, or `subprocess` fails Pydantic `Settings` validation and `create_app()` startup immediately — never falling back to Docker CLI or local unrestricted parsing.
  - **Development / test compatibility:** Non-production environments (`development`, `test`, `staging`) allow `auto`, `sidecar`, `docker_cli` (explicit CLI sandbox), or `subprocess`. Unit tests may inject `document_parser=...` directly into `create_app()` without requiring production credentials.
  - `PARSER_SIDECAR_URL` — validated `http://` or `https://` URL (no embedded credentials, query, or fragment; e.g. `http://parser-sandbox:8090`).
  - `PARSER_SIDECAR_TOKEN` — secret bearer token (`SecretStr`, never logged; min `16` chars dev/test, min `32` chars with weak-pattern rejection in `production`). Generate with:
    ```bash
    python3 -c "import secrets; print(secrets.token_urlsafe(32))"
    ```
  - `PARSER_SIDECAR_TIMEOUT_SECONDS` (default `30.0`, `(0, 300]`), `PARSER_MAX_REQUEST_BYTES` (default `16777216`, `>= DOCUMENT_MAX_FILE_SIZE_BYTES`, `<= 64 MiB`), `PARSER_MAX_RESPONSE_BYTES` (default `4194304`, `[64 KiB, 16 MiB]`).
  - **Token rotation procedure:** generate a new 32+ char token, update secret manager for both `parser-sandbox` (`NYAYA_PARSER_SIDECAR_TOKEN`) and backend (`PARSER_SIDECAR_TOKEN`), restart sidecar then rolling-restart backend workers (brief `401` fails closed without insecure fallback).
- **Hardened Linux Parser Sandbox (`infrastructure/parser-sandbox/`):**
  - `Dockerfile` (non-root `10001:10001`, `python -I`, `pypdf==7.2.0`, `Pillow==11.1.0`, `tesseract-ocr 5.5.0-1+b1`, `tesseract-ocr-eng`/`hin`/`guj 1:4.1.0-2`, `poppler-utils 25.03.0-5+deb13u4`, copies `document_parser.py` and `sidecar_server.py`).
  - **Two deployment modes (zero `/var/run/docker.sock` required in production):**
    - *Single-shot CLI container (`DockerContainerSandboxParser`)*: uses `seccomp-parser.json` (`SCMP_ACT_ERRNO` allowlist with **zero** network syscalls, blocking `socket`/`connect`/`bind`/`listen`/`accept`/`mount`/`ptrace`/`bpf`/`setns`/`unshare`; minimal `fork`/`clone` strictly for `pdftoppm`/`tesseract` under `pids_limit: 32`).
    - *Hardened HTTP sidecar (`docker-compose.parser.yml` + `sidecar_server.py` + `SidecarParserClient`)*: recommended production topology avoiding `docker.sock` completely. Uses `seccomp-sidecar.json` (adds minimal HTTP/event-loop syscalls while keeping all container-escape syscalls blocked), `internal: true` network `parser_internal` (zero egress, zero published ports), `user: "10001:10001"`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, `pids_limit: 32`, `mem_limit: 512m`, `cpus: "1.0"`, ephemeral `tmpfs /tmp`, bounded concurrency (`NYAYA_PARSER_MAX_CONCURRENCY=4`), socket timeout (`NYAYA_PARSER_REQUEST_TIMEOUT_SEC=60`), UTF-8 bytes `hmac.compare_digest` bearer auth, strict `Content-Type: application/octet-stream`, `Transfer-Encoding` rejection, language allowlist, and zero DB/Redis credentials or encryption keys.
  - Build locally using a clean context (avoiding `.venv-wsl/`):
    ```powershell
    docker build -t nyayaai-parser-sandbox:local -f infrastructure/parser-sandbox/Dockerfile <clean_context>
    ```
  - Run sidecar topology (inject token from secret manager, never commit):
    ```powershell
    $env:NYAYA_PARSER_SIDECAR_TOKEN = "<strong-random-token-at-least-32-chars>"
    docker compose -f infrastructure/parser-sandbox/docker-compose.parser.yml up -d --wait
    ```
- **Measured OCR Orientation & Deskew Note (`auto_orient=True` default, `DEFAULT_MIN_OSD_CONFIDENCE = 1.0`):**
  - Uses EXIF transpose, Tesseract `--psm 0 -l osd` (90°/180°/270° correction when `confidence >= 1.0`), and horizontal projection-profile variance micro-deskew (±6°, >10% improvement threshold), with safe low-confidence fallback leaving image untouched.
  - Measured on clean synthetic fixtures inside hardened `nyayaai-parser-sandbox:local` (non-root, read-only, seccomp): `eng_rot90.png` improved from `CER=0.9815 / WER=1.0000` to **`CER=0.0185 / WER=0.1250`**; `eng_rot180.png` from `CER=0.9630 / WER=1.0000` to **`CER=0.0185 / WER=0.1250`**; `eng_rot270.png` remained `CER=0.0185 / WER=0.1250` (OSD confirmed `270°`, `conf=1.46`); `eng_skew3.png` detected exact `-3.0°` micro-deskew (`CER=0.0185 / WER=0.1250`); `guj.png` and `mixed.png` stayed **`CER=0.0000 / WER=0.0000`** (wrong Gujarati OSD guess `180°` at `conf=0.23` cleanly rejected); `hin.png` stayed `CER=0.0179 / WER=0.1111`. Real scanned government-document evaluation remains pending user-supplied fixtures.
- **Linux Filesystem Verification (Target Production Host Procedure):**
  - Docker Desktop VM runs kernel `7.0.14-linuxkit` without `mkfs.ext4`, `mkfs.xfs`, `dmsetup`, or `/dev/mapper` (`losetup` is present); `overlayfs` and `tmpfs` checks pass locally, while raw `ext4`/`xfs` `S_DEAD` and `dm-flakey` crash tests **must** be executed on a dedicated Linux production-target host (`C-25`/`P-16`/`OD-15`):
    ```bash
    # On target Linux host with disposable loopback ext4/xfs image (NEVER touch production data):
    # 1. Create and format a disposable 256 MiB loopback image:
    truncate -s 256M /tmp/nyaya_fs_test.img
    mkfs.ext4 -F /tmp/nyaya_fs_test.img   # or mkfs.xfs -f /tmp/nyaya_fs_test.img
    sudo mkdir -p /mnt/nyaya_fs_test
    sudo mount -o loop /tmp/nyaya_fs_test.img /mnt/nyaya_fs_test
    # 2. Run storage publication/O_NOFOLLOW/renameat2/fsync race verification against /mnt/nyaya_fs_test.
    # 3. For power-loss durability, wrap loop device with dmsetup flakey (root required) and replay recovery.
    # 4. Unmount and remove disposable image:
    sudo umount /mnt/nyaya_fs_test && rm -f /tmp/nyaya_fs_test.img
    ```

---

## 9. M2-05 Hybrid RAG Engine Configuration

- **Environment variables (`backend/app/core/config.py`):**
  - Existing reused: `CHROMA_HOST` (`127.0.0.1`), `CHROMA_PORT` (`8002`), `CHROMA_V2_COLLECTION` (`nyayaai_constitution_v2`), `CONSTITUTION_V2_CHUNKS_PATH` (`reports/constitution_chunks_v2/chunks.jsonl`), `RAG_ENABLE_V2_VECTOR_RETRIEVAL` (`False`), `RAG_RRF_CONSTANT` (`60`).
  - Added: `RAG_BM25_TIMEOUT_SECONDS` (`2.0`), `RAG_VECTOR_TIMEOUT_SECONDS` (`3.0`), `RAG_MAX_QUERY_LENGTH` (`1000`), `RAG_DEFAULT_TOP_K` (`10`), `RAG_MAX_TOP_K` (`25`), `RAG_CANDIDATE_K` (`20`), `BNS_CHUNKS_PATH` (`data/legal_corpus/bns/bns_chunks.jsonl`), `BNS_SOURCE_MANIFEST_PATH` (`data/legal_sources/bns/bns_source_manifest.json`).
- **Migrations:** Alembic head is `a8d3f1c9e4b2` (`legal_sources`, `retrieval_index_versions`), chained after `c4a9e2b7d103`.
- **Corpus status:** Constitution v2 (801 chunks) and BNS 2023 (with `S.O. 850(E)` Section 106(2) `not_in_force` safeguard) are verified offline. **IPC (1860) is `source_missing`** — never fabricated or auto-substituted with BNS.
- **Verification commands:**
  ```powershell
  Set-Location backend
  .\.venv\Scripts\python.exe -m pytest tests/test_m205_hybrid_rag.py tests/test_document_storage_migration.py -v
  .\.venv\Scripts\python.exe -m pytest tests --ignore=tests/test_redis_live_integration.py -q
  ```

