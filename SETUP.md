# Development Setup Guide

| Metadata | Value |
| :--- | :--- |
| **Document Name** | SETUP.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Verified for Frontend & FastAPI Core; DB/ChromaDB/Docker Steps Planned |

---

## 1. Prerequisites (Windows)

- **Node.js** v20+ and **npm** (for `frontend/`)
- **Python** 3.11+ (for `backend/`)
- **Git**
- **PostgreSQL** 15+ (required when Milestone 2 database persistence is implemented)
- **Docker Desktop** (optional, for planned containerized deployment)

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

## 4. Backend Setup (`backend/`) — FastAPI Foundation

1. Create and activate a Python virtual environment from the repository root:
```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

2. Install dependencies:
> **Note on `backend/requirements.txt`:** The current `backend/requirements.txt` contains 520 pinned packages exported from a broad environment (including heavy unrelated packages). For running the current FastAPI health foundation cleanly, you can either install from `requirements.txt` or install the minimal core runtime packages (`fastapi`, `uvicorn`, `pydantic-settings`, `pytest`, `httpx`). Pruning `backend/requirements.txt` is tracked under `M1-04` in `PLAN.md`.

```powershell
# Full frozen requirements (large install)
pip install -r requirements.txt

# Or minimal packages needed for the currently implemented FastAPI health app
pip install fastapi==0.115.12 uvicorn==0.34.0 pydantic-settings==2.15.0 pytest==8.4.2 httpx==0.28.1
```

3. Configure environment variables from the verified `backend\.env.example`:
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
```

4. Start the FastAPI development server:
```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

5. Verify endpoints in another PowerShell window:
```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/ready
```
Interactive Swagger UI is available at `http://127.0.0.1:8000/docs`.

---

## 5. Planned Infrastructure Setup (Not Yet Implemented)

- **PostgreSQL Setup (Planned):** Once `backend/app/db/` is implemented, create a local database (e.g., `nyayaai`), set `DATABASE_URL` in `backend/.env`, and run Alembic migrations.
- **ChromaDB Setup (Planned):** Once `backend/app/rag/` is implemented, configure `CHROMA_PERSIST_DIRECTORY` in `backend/.env` and run corpus ingestion scripts from `scripts/ingestion/`.
- **Docker Setup (Planned):** `infrastructure/docker/` and `infrastructure/nginx/` are currently empty. Once `docker-compose.yml` is added, services will start via `docker compose up --build`.

---

## 6. Running Tests

- **Frontend Checks (Verified):**
```powershell
Set-Location frontend
npx tsc --noEmit
npm run lint
npm run build
```
- **Backend Tests (Scaffolded — `backend/tests/test_health.py` is currently empty):**
```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
pytest
```

---

## 7. Common Setup Issues

- **PowerShell `&&` syntax error:** Windows PowerShell 5.1 does not support `&&`; use `;` or separate lines.
- **PowerShell `.venv` activation blocked:** Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- **CORS blocked between `:3000` and `:8000`:** Ensure `BACKEND_CORS_ORIGINS` in `backend/.env` is valid JSON (e.g. `["http://localhost:3000"]`).
- **Frontend shows "FastAPI Backend Not Connected":** Start Uvicorn on port `8000` and click **Retry Connection** on `/dashboard`.

