# NyayaAI — M2-15 Render Deployment Audit

**Date:** 2027-01-01  
**Mode:** Strictly read-only audit & preparation (no deployments, no paid resources created).

## 1. Repository & Tooling Audit

| Check | Result |
| :--- | :--- |
| Existing `render.yaml` (pre-M2-15) | **None** (draft created in M2-15 with `autoDeployTrigger: off`) |
| Existing `Procfile` / `runtime.txt` / `.python-version` | **None** (`PYTHON_VERSION: 3.12.6` declared in `render.yaml` draft) |
| Existing Backend / Frontend `Dockerfile` | **None** (only `infrastructure/parser-sandbox/Dockerfile` exists) |
| `render` CLI installed locally | **NOT INSTALLED** |
| Render API credentials / account access | **NOT AVAILABLE** in this environment |
| `gh` CLI installed locally | **NOT INSTALLED** |
| `vercel` CLI installed locally | **Installed (`58.9.4`)**, signed in as `jaythakar2004` |
| `vercel-plugin` MCP | **Signed in & verified** (read-only audit complete) |

## 2. Existing Render Services Status (Manual Owner Verification Required)

Because neither the Render CLI nor Render API credentials are configured in this workspace, I **cannot** inspect the live Render Dashboard. The owner must verify manually in [Render Dashboard](https://dashboard.render.com/):

- [ ] Does a `nyayaai-backend` web service already exist? (Avoid creating duplicates!)
- [ ] Does a NyayaAI PostgreSQL instance already exist? Note name, region, Postgres major version, plan, and expiry date (Free expires in 30 days).
- [ ] Does a NyayaAI Key Value (Redis/Valkey) instance already exist? Note region, plan, `maxmemory-policy`, TLS URL, and IP allowlist.
- [ ] Does a ChromaDB service exist? Verify persistent disk attachment.
- [ ] Does a `parser-sandbox` private service exist?
- [ ] Check active deployment branch (repo currently on `feature/redis-rate-limiter`, HEAD `35a8de9` + uncommitted M2-10–M2-15 work).
- [ ] Check latest deployment status, health endpoint (`/api/v1/health`), and configured env vars (do **not** paste secrets).

## 3. Existing Vercel Projects Check (Read-Only CLI + MCP Audit)

Verified via Vercel MCP (`list_teams`, `list_projects`) on team **`jaythakar2004's projects`** (`slug: jaythakar2004s-projects`, **`plan: hobby`** — the only team on this account):
- Search `name="nyaya"`: **`0` projects**
- Search `name="legal"`: **`0` projects**
- Filter `repo="JAYTHAKAR2004/NyayaAI"`: **`0` projects**

*(Confirmed: **no existing NyayaAI project exists on Vercel** — safe to create a fresh project pointing at `frontend/` once approved. Note: Vercel **Hobby** plan is for personal/non-commercial projects; review Vercel Pro if launching commercially.)*
