# NyayaAI — M2-16 Local Full-Stack Setup Guide

**Date:** 2027-01-01  
**Note:** Existing local services are **already running & healthy** — do not recreate volumes or delete existing databases/collections!

## 1. Local Service Topology (Verified Live `2027-01-01`)

| Service | Host & Port | Existing Container / Process | Notes |
| :--- | :--- | :--- | :--- |
| PostgreSQL (Primary Local Dev) | `127.0.0.1:5432` | Windows PostgreSQL (`nyayaai_db`) | `alembic_version = a8d3f1c9e4b2` |
| PostgreSQL (Docker Verify Stack) | `127.0.0.1:15435` | `nyayaai-m205-postgres` (`postgres:16-alpine`) | Persistent volume `nyayaai-m205-verify_m205_postgres_data` |
| Redis (Primary Rate Limiter) | `127.0.0.1:6379` | `nyayaai-redis` (`redis:7.4-alpine`) | `noeviction`, `256mb` |
| Redis (Docker Verify Stack) | `127.0.0.1:16379` | `nyayaai-m205-redis` (`redis:7.4-alpine`) | Persistent volume `nyayaai-m205-verify_m205_redis_data` |
| ChromaDB (Existing Canary Data) | **`127.0.0.1:18002`** | `nyayaai-m205-chromadb` (digest `19dd8733...`) | **`nyayaai_constitution_v2` (50)**, **`nyayaai_bns_2023_v1` (50)** |
| CivicBridge Backend (External!) | `127.0.0.1:8000` | `civicbridge-citizen-portal-backend` | **Port 8000 is occupied** — run NyayaAI backend on **`18000`**! |
| NyayaAI FastAPI Backend | `127.0.0.1:18000` | Local Python `3.12.6` (`backend/.venv`) | `uvicorn app.main:app --host 127.0.0.1 --port 18000` |
| NyayaAI Next.js Frontend | `localhost:3000` | Local Node `22.17.0` (`frontend/`) | `BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1` |

## 2. Starting Infrastructure (Only When Stopped)

```powershell
# PostgreSQL (Windows service `5432`) is normally running automatically.
# Start standalone Redis (6379):
docker compose -f backend/docker-compose.redis.yml up -d

# Start existing isolated M2-05 stack (Postgres 15435 + Redis 16379 + ChromaDB 18002):
# Copy infrastructure/m205-verify/.env.example -> .env first if not present.
docker compose -f infrastructure/m205-verify/docker-compose.m205.yml --env-file infrastructure/m205-verify/.env up -d --wait
```
*(Do **NOT** run `docker compose down -v` — preserve existing volumes and ChromaDB canary collections!)*

## 3. Configure Environment Files

1. **Backend:** Copy [backend/.env.example](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/.env.example) → `backend/.env` (if creating fresh) and set `JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `CHROMA_PORT=18002`, and optionally `GOOGLE_API_KEY` and `DOCUMENT_ENCRYPTION_KEY`.
2. **Frontend:** Copy [frontend/.env.example](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/.env.example) → `frontend/.env.local` and set:
   ```env
   BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1
   NEXT_PUBLIC_API_URL=http://localhost:18000/api/v1
   ```

## 4. Start FastAPI Backend (Port `18000`)

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 18000 --reload
```
*(Keep `RAG_ENABLE_V2_VECTOR_RETRIEVAL=false` unless intentionally testing vector retrieval against the 50/50 canary collections. Never enable full-corpus indexing flags without approval.)*

## 5. Start Next.js Frontend (Port `3000`)

```powershell
Set-Location frontend
$env:BACKEND_INTERNAL_API_URL="http://127.0.0.1:18000/api/v1"
npm run dev
```

## 6. Verify All Health Endpoints

```powershell
curl.exe -sS http://127.0.0.1:18000/api/v1/health
curl.exe -sS http://127.0.0.1:18000/api/v1/ready
curl.exe -sS http://127.0.0.1:18000/api/v1/retrieval/health
curl.exe -sS http://127.0.0.1:18002/api/v2/heartbeat
curl.exe -sS http://localhost:3000/api/v1/health
```

## 7. Common Troubleshooting

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `ValidationError: JWT_SECRET_KEY / DATABASE_URL required` | Running from repo root instead of `backend/` or missing keys in `backend/.env` | `cd backend` and define both keys in `backend/.env` |
| Wrong app responds on `localhost:8000` (404 on NyayaAI routes) | CivicBridge backend occupies port `8000` | Run NyayaAI FastAPI on **`18000`** & set `BACKEND_INTERNAL_API_URL=http://127.0.0.1:18000/api/v1` |
| HTTP `503` with `Retry-After: 60` on login | `RATE_LIMIT_BACKEND=redis` fail-closed while Redis is stopped | Start `nyayaai-redis` (`6379`) or temporarily set `RATE_LIMIT_BACKEND=memory` for offline local UI testing |
| ChromaDB connection refused on `8002` | Healthy container runs on `18002` (`nyayaai-m205-chromadb`) | Set `CHROMA_PORT=18002` in `backend/.env` |
| `psycopg` driver error on `DATABASE_URL` | Missing `+psycopg` dialect in SQLAlchemy 2.x URL | Use `postgresql+psycopg://...` (not `postgres://` or `postgresql://`) |
