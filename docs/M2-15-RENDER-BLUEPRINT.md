# NyayaAI — M2-15 Render Blueprint Review (`render.yaml`)

**Date:** 2027-01-01  
**File Created:** [render.yaml](file:///D:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/render.yaml) (unpushed draft — **DO NOT APPLY WITHOUT APPROVAL**)

## 1. Safety Design of `render.yaml`

- **`autoDeployTrigger: off`** (replaces deprecated `autoDeploy: false`): Pushing to Git will **never** auto-deploy.
- **No active `databases:` or `keyvalue:` blocks:** Applying this Blueprint will **not** auto-provision paid PostgreSQL or Redis instances unexpectedly.
- **No hardcoded secrets:** All sensitive env vars use `sync: false`.
- **Region:** `singapore` suggested for lowest latency to India *(owner may change to `oregon` / `frankfurt` — all coupled services must share the SAME region for private networking!)*.

## 2. Active vs Commented Reference Resources & Estimated Costs

| Resource | Block Status | Type / Plan | Est. Cost (verify on render.com/pricing) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `nyayaai-backend` | Active in draft | Web Service (`python`, `starter`, `rootDir: backend`) | Paid `starter` tier (~`$7/mo` — verify!) | FastAPI API always-on (prevents cold-start login timeouts) |
| `nyayaai-parser-sandbox` | **Commented out** | Private Service (`docker`, `starter`) | Paid `starter` tier (~`$7/mo` — verify!) | **Required** for `ENVIRONMENT=production` (`PARSER_BACKEND=sidecar`) |
| `nyayaai-chromadb` | **Commented out** | Private Service (`image`, pinned digest) + `5 GB` Persistent Disk | Paid `starter` + disk (~`$1.25/mo` @ `$0.25/GB`) | Persistent private ChromaDB (zero public exposure) |
| `nyayaai-postgres` | **Commented out** | Managed Postgres (`basic-256mb` or `0.5c-1g`) | `$6/mo`–`$19/mo` + `$0.30/GB/mo` | Persistent Postgres with PITR (Free expires in 30d!) |
| `nyayaai-redis` | **Commented out** | Key Value (`starter`, `noeviction`) | `$10/mo` | Rate limiting (see TLS `rediss://` catch in `POSTGRESQL-REDIS-READINESS.md`) |

*(Note: Verify current exact Render pricing directly on render.com/pricing before approving any resource.)*
