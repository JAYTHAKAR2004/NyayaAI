# NyayaAI — M2-14 Backup & Disaster Recovery Verification

**Date:** 2027-01-01  
**Mode:** Read-only integrity verification (no live restore test executed against production/dev DBs).

## 1. Verified Existing Backup Inventory

- **Directory:** `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` (outside Git repository)
- **File Count:** **`13`** files
- **Total Size:** **`40.92 MiB`** (binary MiB measured via PowerShell `Length / 1MB`)
- **Checksum Verification (`SHA256SUMS.txt` on `2027-01-01`):** **`OK=12, FAIL=0`**

*(Contains pre-relocation PostgreSQL dumps and cold Docker volume archives created and verified in M2-05.8.5.)*

## 2. Recovery Verification Status

| DR Control | Status | Evidence / Gap |
| :--- | :--- | :--- |
| Backup outside Git repo | **VERIFIED** | Stored in `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` |
| SHA-256 checksum integrity | **VERIFIED** | `12/12 OK, 0 FAIL` on `2027-01-01` |
| Automated backup schedule | **NOT CONFIGURED** | Manual pre-relocation backup only |
| Isolated restore drill (PG + Chroma + Redis) | **`NOT_RUN`** | Required in isolated disposable container before production launch |
| Encrypted off-site backup copy | **`NOT_CONFIGURED`** | Local `D:` disk only — configure off-site encrypted object storage before prod |
| RPO / RTO targets | **REQUIRES OWNER APPROVAL** | Define formal RPO/RTO SLA and retention schedule |

## 3. Recommended Pre-Launch Restore Drill Steps (Disposable Env Only)

1. Spin up an isolated disposable PostgreSQL 16 + ChromaDB container with separate volume names.
2. Restore the custom-format dump (`pg_restore`) into the disposable DB and verify row counts + `alembic_version`.
3. Extract the ChromaDB archive into the disposable volume and verify collection counts (`nyayaai_constitution_v2`, `nyayaai_bns_2023_v1`) and embedding dimensions (`3072`).
4. Run `GET /api/v1/ready` and spot-check read-only queries.
5. Tear down disposable drill containers/volumes only (never touch primary volumes or backups).
