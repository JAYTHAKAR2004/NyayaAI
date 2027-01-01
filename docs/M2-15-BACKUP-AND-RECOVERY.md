# NyayaAI — M2-15 Backup & Disaster Recovery Plan

**Date:** 2027-01-01  
**Baseline Preserved:** `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` (`13` files, `40.92 MiB`, `SHA256SUMS.txt`: `12/12 OK, 0 FAIL` on `2027-01-01`).

## 1. Recovery Matrix

| Asset | Backup Method | Recommended Frequency | Retention | Encryption | Target RPO / RTO *(Owner Approval)* |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Render PostgreSQL | Render automated PITR + weekly `pg_dump -Fc` off-site | Continuous (PITR) + Weekly export | 7–30 days | At rest + AES-256 off-site | RPO `<= 1h` / RTO `<= 1h` |
| ChromaDB (`/data`) | Persistent Disk snapshots + periodic cold tar export | Daily snapshot + Weekly export | 14–30 days | Encrypted volume + off-site | RPO `<= 24h` / RTO `<= 2h` |
| Env Config / Keys | Secret Manager backup (NOT Git!) | On every rotation/change | Versioned | KMS / encrypted vault | RPO `0` / RTO `<= 30m` |
| Source Code & Corpora | GitHub remote + immutable release tags | Every approved commit | Indefinite | TLS in transit | RPO `0` / RTO `<= 15m` |

## 2. Restore Procedure (High-Level)
1. **PostgreSQL:** Provision fresh DB or enter maintenance mode; restore `pg_dump -Fc` via `pg_restore`; verify `alembic_version` and row counts before swapping `DATABASE_URL`.
2. **ChromaDB:** Stop writer access; restore `/data` snapshot to fresh persistent disk; verify `/api/v2/heartbeat`, collection names (`nyayaai_constitution_v2`, `nyayaai_bns_2023_v1`), counts, and `3072`-dim embeddings.
3. **Verification:** Confirm `/api/v1/ready` `200`, auth login, Constitution/BNS retrieval, and IPC abstention.
4. **Rule:** Never run a restore drill against a live production database — always use an isolated disposable target.
