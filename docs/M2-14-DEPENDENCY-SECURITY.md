# NyayaAI — M2-14 Dependency & Supply-Chain Security Audit

**Date:** 2027-01-01  
**Mode:** Read-only offline/registry inspection (zero blind upgrades performed).

## 1. Python Backend (`backend/.venv`)

| Check | Result |
| :--- | :--- |
| Installed packages (`pip list --format=freeze`) | **`169`** |
| Dependency consistency (`python -m pip check`) | **`No broken requirements found.`** (exit `0`) |
| `pip-audit` availability | **Not installed** (`WARNING: Package(s) not found: pip-audit`) |
| Python CVE vulnerability scan | **`NOT_RUN`** (install `pip-audit` in CI or dedicated audit venv — do not mutate runtime venv blindly) |

### Key Pinned Runtime Versions (`backend/requirements.txt`)
- `fastapi==0.165.0`, `uvicorn[standard]==0.55.0`, `starlette==1.10.0`, `httpx==0.29.0`
- `pydantic==2.14.4`, `pydantic-settings==2.16.3`
- `SQLAlchemy==2.1.9`, `psycopg==3.3.9`, `alembic==1.20.1`
- `PyJWT==2.15.1`, `argon2-cffi==25.1.0`, `pwdlib==0.4.2`, `cryptography==51.0.1`, `redis==5.2.1`
- `chromadb==1.5.9`, `rank-bm25==0.2.2`, `langchain-core==1.9.0`, `langchain-google-genai==4.5.4`, `langchain==1.5.2`
- `pypdf==7.2.0`
- Note: `backend/requirements.txt` pins **exact** versions (`==`), ensuring reproducible installs.

## 2. Node.js Frontend (`frontend/`)

| Check | Result |
| :--- | :--- |
| `npm ls --depth=0` | Exit **`0`** — declared deps intact (`next@16.4.6`, `react@19.3.0`, `react-dom@19.3.0`, `lucide-react@1.83.0`, `tailwindcss@4.3.3`, `typescript@5.9.3`, `eslint@9.39.5`) |
| `npm audit --omit=dev` | **`found 0 vulnerabilities`** |
| Lockfile / reproducibility | `package.json` uses exact pins for `next`, `react`, `react-dom`, `tailwindcss`, `eslint`; `lucide-react` uses `^1.83.0` |

### Extraneous Packages Observed in `frontend/node_modules` (Not in `package.json`)
The following unrelated 3D/WebXR packages were detected by `npm ls --depth=0` as `extraneous` (not declared in `frontend/package.json` and untouched during M2-14):
- `three@0.187.0`, `@types/three@0.187.0`, `@types/webxr@0.5.24`, `@types/stats.js@0.17.4`
- `@dimforge/rapier3d-compat@0.12.0`, `@tweenjs/tween.js@23.1.3`, `fflate@0.8.4`, `meshoptimizer@1.1.1`

**Recommendation:** Perform a clean `npm ci` in a fresh CI build or after owner approval to remove extraneous leftover packages from `frontend/node_modules`.

## 3. Container Image Supply Chain

- `infrastructure/m205-verify/docker-compose.m205.yml`: ChromaDB pinned by immutable SHA-256 digest (`docker.io/chromadb/chroma@sha256:19dd87334f64383b2d386cd4216b5331044642f62688e8397c12da4e38bec990`); Postgres `postgres:16-alpine` and Redis `redis:7.4-alpine` use mutable tags (pin digests before prod).
- `infrastructure/parser-sandbox/Dockerfile`: Uses `python:3.12-slim` (mutable tag — pin digest before prod) with pinned `pypdf==7.2.0` and `Pillow==11.1.0`.
