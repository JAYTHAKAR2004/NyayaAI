# NyayaAI — M2-14 Database & Infrastructure Audit

**Date:** 2027-01-01  
**Mode:** Read-only inspection (no restarts, migrations, mutations, or destructive ops).

## 1. Local PostgreSQL Schema & Row Counts (`localhost:5432`)

- **Reachability:** **CONNECTED** (read-only query succeeded).
- **Alembic Head:** **`a8d3f1c9e4b2`** (`9` migration files in `backend/migrations/versions/`):
  1. `80e574314f2d_create_users_table.py`
  2. `94d725d37f78_create_legal_provisions_table.py`
  3. `c2e4f6a8b1d0_add_user_token_version_and_lower_email_index.py`
  4. `d1b881c891bc_create_complaints_table.py`
  5. `e1a4c8d9f2b3_create_documents_table.py`
  6. `f2b5d7e8a9c1_add_document_backend_and_extraction_checks.py`
  7. `c4a9e2b7d103_create_document_storage_tables.py`
  8. `a7f3c91e4b20_add_conversation_and_assessment_persistence.py`
  9. `a8d3f1c9e4b2_create_legal_corpus_and_index_versions.py`

| Table | Verified Row Count |
| :--- | ---: |
| `users` | `2` |
| `complaints` | `0` |
| `documents` | `0` |
| `document_storage_intents` | `0` |
| `conversations` | `3` |
| `messages` | `10` |
| `message_citations` | `25` |
| `legal_assessments` | `5` |
| `legal_sources` | `0` |
| `retrieval_index_versions` | `0` |
| `legal_provisions` | `0` |

## 2. Database Pool & Timeout Configuration (`backend/app/db/session.py`)

| Setting | Current Runtime Value | Audit Note |
| :--- | :--- | :--- |
| `pool_pre_ping` | `True` | Good — detects stale sockets before use |
| `DB_POOL_SIZE` | `None` (SQLAlchemy default `5`) | Set explicitly based on production concurrency |
| `DB_MAX_OVERFLOW` | `None` (SQLAlchemy default `10`) | Set explicitly based on production concurrency |
| `DB_STATEMENT_TIMEOUT_MS` | `None` | **Recommended** in prod (server-side ghost-query fence) |
| `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS` | `None` | **Recommended** in prod |
| `DB_LOCK_TIMEOUT_MS` | `None` | **Recommended** in prod |
| `DB_TCP_USER_TIMEOUT_MS` | `None` | Client-side libpq socket timeout (distinct from server timeouts) |

## 3. Container & Service Infrastructure Status

| Service / Artifact | Live Status (`2027-01-01`) | Configuration Audit |
| :--- | :--- | :--- |
| Docker Desktop | **STOPPED** (`dockerDesktopLinuxEngine` pipe absent) | Not restarted per safety rules |
| Redis (`127.0.0.1:6379` / `16379`) | **NOT RUNNING** | `m205-verify` compose sets `--maxmemory 256mb --maxmemory-policy noeviction` (good for rate-limit consistency) |
| ChromaDB (`127.0.0.1:18002`) | **NOT RUNNING** | Pinned digest `docker.io/chromadb/chroma@sha256:19dd8733...` with `/api/v2/heartbeat` healthcheck |
| Parser Sandbox Sidecar | **NOT RUNNING** (spec ready) | Non-root `10001:10001`, `read_only: true`, `cap_drop: ALL`, `no-new-privileges`, `seccomp-sidecar.json`, `internal: true`, `pids_limit: 32`, `mem_limit: 512m`, `cpus: "1.0"` |
| Production Nginx / App Compose | **MISSING** | `infrastructure/docker/` and `infrastructure/nginx/` are empty |
| Port `8000` Note | External app (CivicBridge) uses `8000` locally | Run local NyayaAI dev backend on `18000` when coexisting with CivicBridge |

## 4. Storage Headroom

- `C:` **`12.22 GB`** free / `182.89 GB` used (above 10 GB preferred target).
- `D:` **`138.37 GB`** free / `203.42 GB` used (Docker VMM data relocated to `D:` in M2-05.8.6).
