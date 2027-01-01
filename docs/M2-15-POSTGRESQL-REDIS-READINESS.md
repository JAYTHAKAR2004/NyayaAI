# NyayaAI — M2-15 PostgreSQL & Redis Production Readiness

**Date:** 2027-01-01  
**Mode:** Audit & architecture plan (no production DB/Redis created or mutated).

## 1. PostgreSQL Production Readiness

### Verified Code Behavior (`backend/app/db/session.py`, `backend/migrations/env.py`)
- SQLAlchemy `2.1.9` + `psycopg 3.3.9` (`psycopg-binary==3.3.9`) + Alembic `1.20.1`.
- `pool_pre_ping=True` enabled; `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS`, and `DB_TCP_USER_TIMEOUT_MS` are environment-driven (currently unset locally).
- Current Alembic chain: `9` migrations, head **`a8d3f1c9e4b2`**.
- `migrations/env.py` uses `pool.NullPool` and escapes `%` in `DATABASE_URL` (`replace("%", "%%")`).

### **CRITICAL Pre-Deploy Compatibility Catch: `postgres://` Scheme**
Render Postgres emits `postgres://...` connection strings. Verified with SQLAlchemy `2.1.9`:
- `postgres://...` → dialect `postgres` (**unsupported in SQLAlchemy 2.x — fails!**)
- `postgresql://...` → dialect `postgresql` (defaults to `psycopg2`, NOT installed!)
- **`postgresql+psycopg://...`** → dialect `postgresql+psycopg` (**required for `psycopg 3.3.9`!**)

**Action required before deploy:** Set `DATABASE_URL` on Render explicitly to **`postgresql+psycopg://...&sslmode=require`** (or add scheme normalization in `session.py` + `migrations/env.py` with owner approval).

### Render Postgres Tier Comparison (Official Docs, `2027-01`)
| Tier | Cost | Storage / RAM | Lifespan / Backups | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| Free | `$0` | `256 MB` RAM, `1 GB` disk | **Expires in 30 days** (+14d grace, **no backups**) | **NOT suitable for production** |
| `0.1c-256mb` | `$6/mo` | `256 MB` RAM + `$0.30/GB/mo` disk | Persistent + PITR (paid workspace) | Minimum viable low-traffic prod |
| `0.5c-1g` | `$19/mo` | `1 GB` RAM + disk | Persistent + PITR | Recommended baseline prod |

### Migration Execution Runbook (Approval Required)
1. Verify fresh backup + SHA-256 checksum before running any migration.
2. Review target Alembic revision (`alembic history` & `alembic current`).
3. Obtain explicit owner approval for production migration window.
4. Run `alembic upgrade head` once from Render Shell / pre-deploy job (never concurrently across replicas).
5. Verify `alembic_version == a8d3f1c9e4b2`, key tables, and `GET /api/v1/ready` `200`.
6. **Rollback:** Restore pre-migration backup on failure; never blindly run `downgrade` on populated tables.

---

## 2. Redis Production Readiness

### Verified Code Behavior (`backend/app/core/redis_client.py`, `config.py`)
- Uses `redis.asyncio` (`redis==5.2.1`) with bounded `ConnectionPool(max_connections=50)`, `socket_timeout=socket_connect_timeout=REDIS_TIMEOUT_SECONDS` (`0.5s`), `health_check_interval=30`.
- **Fail-Closed Policy:** Redis outage returns HTTP `503` + `Retry-After: 60` on rate-limited endpoints and document admission — **never** silently falls back to in-memory limiting!
- `sanitize_redis_error()` scrubs DSNs, usernames, passwords, and query strings from all logs.
- Multi-worker production (`WEB_CONCURRENCY > 1`) requires `RATE_LIMIT_BACKEND=redis`.

### **CRITICAL Pre-Deploy TLS Catch: `redis://` vs `rediss://`**
- Official Render Key Value docs confirm:
  - **Internal Render URL:** `redis://...` (unencrypted private network)
  - **External Render URL:** **`rediss://...`** (TLS-encrypted)
- `backend/app/core/config.py:299` **strictly rejects `redis://` when `ENVIRONMENT=production`!**

**Recommended Resolution (No Code Change Needed):**
- **Option A (Recommended):** Use a managed TLS Redis provider (e.g., Upstash Redis with `rediss://` URL & `noeviction` behavior), **OR** use Render Key Value's **external `rediss://` URL** with authentication enabled and Render egress IP allowlisting.
- **Option B (Requires Owner Security Approval):** Keep Render Key Value internal (`maxmemoryPolicy: noeviction`, `ipAllowList: []`) and modify `config.py` with an explicit opt-in flag permitting private-network `redis://`.

### Render Key Value Tier Summary
| Tier | Cost | Max RAM | Persistence | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Free | `$0` | `25 MB` | None (wiped on restart) | OK only for dev/smoke tests (50 conn cap) |
| Starter | `$10/mo` | `256 MB` | Paid persistence | Set `maxmemoryPolicy: noeviction` for rate limiting! |
