# NyayaAI — M2-15 Rollback Plan

**Date:** 2027-01-01

## 1. Fast Application Rollback (Zero Data Loss)
- **Vercel Frontend:** Instant Rollback in Vercel Dashboard → Deployments → promote previous verified production deployment (`< 1 min`).
- **Render Backend:** Render Dashboard → `nyayaai-backend` → Events/Deploys → **Rollback** to previous healthy deploy image/commit.

## 2. Database Migration Rollback
- **Never** run `alembic downgrade` blindly on populated production tables.
- Prefer **forward-fix** migrations for additive changes; for catastrophic schema issues, put backend in maintenance mode (`503`) and restore the verified pre-migration `pg_dump -Fc` snapshot into a fresh instance, then switch `DATABASE_URL`.

## 3. Configuration / Secret Rollback
- Revert faulty env var in Render/Vercel Dashboard and trigger manual redeploy.
- If a secret is suspected leaked: **rotate immediately** (do NOT roll back to a compromised secret!). Note rotating `JWT_SECRET_KEY` invalidates active user tokens cleanly (users re-login); rotating `DOCUMENT_ENCRYPTION_KEY` requires moving the old key into `DOCUMENT_LEGACY_ENCRYPTION_KEYS` first so existing encrypted documents remain decryptable!

## 4. ChromaDB Rollback
- Keep `RAG_ENABLE_V2_VECTOR_RETRIEVAL="false"` to immediately fall back to full offline BM25 (`801` Constitution + `450` BNS chunks) while restoring the ChromaDB `/data` disk snapshot.
