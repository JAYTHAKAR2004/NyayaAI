# Debugging & Troubleshooting Guide

| Metadata | Value |
| :--- | :--- |
| **Document Name** | DEBUGGING.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Active Engineering Runbook |

---

## 1. Debugging Workflow

1. **Reproduce deterministically** and capture the exact HTTP status code, console error, or terminal traceback.
2. **Isolate the layer:** Frontend (browser console / Next.js build) -> Network/CORS -> FastAPI route -> Database/ChromaDB -> LLM provider.
3. **Check configuration first:** Verify `NEXT_PUBLIC_API_URL`, `backend/.env`, `BACKEND_CORS_ORIGINS`, and active virtual environment.
4. **Never mask failures:** Keep honest error messages visible rather than returning fallback mock data as if it were live backend output.

---

## 2. Frontend Issues (Next.js 16 + Tailwind CSS v4)

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `blocking-prerender-client-hook` on dynamic routes (`useParams()`, `usePathname()`) | Next.js 16 `cacheComponents: true` requires client URL hooks to be inside `<Suspense>` | Wrap the component calling `useParams()` in `<Suspense fallback={...}>` and ensure the fallback itself does not call `usePathname()` (already applied in `frontend/src/app/cases/[id]/page.tsx`). |
| `blocking-prerender-current-time` (`new Date()`) | Calling `new Date()` in a Server Component during static prerendering | Use a static value or compute inside a `"use client"` component. |
| `EPERM: operation not permitted, mkdir ...\.next\...` on Windows | Transient Windows file lock / antivirus scan during parallel Next.js build | Re-run `npm run build` or remove `frontend\.next` and rebuild. |
| Frontend displays `"FastAPI Backend Not Connected"` | Backend Uvicorn server is not running on `http://localhost:8000` or `NEXT_PUBLIC_API_URL` is misconfigured | Start FastAPI (`uvicorn app.main:app --reload --port 8000`) and verify `GET http://localhost:8000/api/v1/health`. |
| `404 Not Found` on `/complaints/chat`, `/constitution/ask`, `/cases`, `/documents/upload` | Only `/`, `/api/v1/health`, and `/api/v1/ready` are implemented in `backend/` so far | Expected until Milestone 2–4 domain endpoints are implemented. |

---

## 3. Backend & Python Environment Issues

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `ModuleNotFoundError: No module named 'app'` | `uvicorn` launched from repo root instead of `backend/` | Run `Set-Location backend` before `uvicorn app.main:app --reload`. |
| PowerShell blocks `.venv\Scripts\Activate.ps1` | Windows execution policy restricts local scripts | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. |
| `pydantic_settings` validation error on `BACKEND_CORS_ORIGINS` | Invalid JSON array syntax in `backend/.env` | Use valid JSON double-quoted array: `BACKEND_CORS_ORIGINS=["http://localhost:3000"]`. |
| Slow or failing `pip install -r requirements.txt` | `backend/requirements.txt` currently contains 520 frozen packages from a broad environment | Install core packages manually for now or prune `requirements.txt` under task `M1-04`. |
| CORS error in browser DevTools | Frontend origin (e.g., `http://127.0.0.1:3000`) not listed in `BACKEND_CORS_ORIGINS` | Add the exact origin to `BACKEND_CORS_ORIGINS` in `backend/.env` and restart FastAPI. |

---

## 4. Planned Infrastructure, Database & AI Troubleshooting

*(Applies once Milestones 2–5 are implemented.)*

- **PostgreSQL Connection Errors:** Verify service is running (`Get-Service postgresql*`), check `DATABASE_URL` credentials/port (`5432`), and confirm target database exists.
- **ChromaDB Issues:** Verify `CHROMA_PERSIST_DIRECTORY` exists and is writable; ensure collection embedding dimensions match the configured BGE model (never mix different embedding models in the same collection).
- **Google Gemini API Errors (`401`, `429`, timeouts):** Verify `GEMINI_API_KEY` in `backend/.env`, check quota/rate limits, inspect provider adapter retry logs, and confirm outbound HTTPS access.
- **Embedding / RAG Retrieval Issues:** Check whether BM25 and ChromaDB indices are built from the same corpus version; verify metadata filters (`effective_date`) are not over-filtering valid pre-2024 or post-2024 statutes.
- **Docker Issues:** Run `docker compose logs -f backend` and check container health checks and volume permissions on Windows.

---

## 5. Logging Strategy (Planned)

- Use structured JSON logging in `backend/app/core/` with `request_id`, `endpoint`, `status_code`, `latency_ms`, and `error_code`.
- **Strict Redaction Rule:** Never log `Authorization` headers, passwords, API keys, raw Aadhaar/PAN numbers, or full confidential user documents.

---

## 6. Diagnostic PowerShell Commands

```powershell
# Check Node, npm, and Python versions
node -v; npm -v; python --version

# Check if ports 3000 (frontend) or 8000 (backend) are in use
Get-NetTCPConnection -LocalPort 3000, 8000 -ErrorAction SilentlyContinue | Format-Table LocalPort, State, OwningProcess

# Test FastAPI root and health endpoints
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/ready

# Verify frontend TypeScript, ESLint, and build
Set-Location frontend
npx tsc --noEmit
npm run lint
npm run build
```

