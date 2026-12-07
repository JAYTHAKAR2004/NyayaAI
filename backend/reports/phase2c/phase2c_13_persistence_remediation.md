# NyayaAI — Phase 2C.13: Non-Destructive ChromaDB Persistence Remediation Report

- **Phase:** Phase 2C.13 (Non-Destructive ChromaDB Persistence Remediation)
- **Prior Baseline:** Phase 2C.12 ([phase2c_12_gate4_preflight.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_12_gate4_preflight.md) — `NOT READY — PERSISTENCE OR SAFETY BLOCKERS REMAIN`)
- **Remediation Scope:** Docker volume restoration, Compose mount remediation (`/data`), image digest pinning (`1.0.0`), non-destructive container cutover, restart/recreate persistence verification, and rollback source preservation.
- **Strictly Forbidden Actions Honored:** Zero v2 collection creation, zero Gemini or `count_tokens` calls, zero embeddings generated, zero writes/edits to `nyayaai_legal_documents` (`800` records, `3072` dims), original container writable layer preserved intact (`nyayaai-chromadb-legacy-rollback-20261207`), cold backup untouched, both execution locks still `False`, zero Git `add`/`commit`/`push`.
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Final Verdict:** `PERSISTENCE REMEDIATION VERIFIED — READY FOR GATE 4 REVIEW`

---

## 1. Root Cause & Non-Destructive Remediation Design

Phase 2C.12 established that [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml) mounted `nyayaai_chroma_data` at `/chroma/chroma`, whereas the running ChromaDB `1.0.0` container configured `persist_path: "/data"` in `/config.yaml`. As a result, `/chroma/chroma` inside `nyayaai_chroma_data` was completely empty, and `nyayaai_legal_documents` (`800` records) resided solely in `nyayaai-chromadb`'s ephemeral writable layer at `/data`.

To eliminate all data-loss risk during remediation:
1. Verified `nyayaai_chroma_data` was empty before restoring the verified cold backup archive [nyayaai_chroma_actual_data_20261207.tar.gz](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz) into `nyayaai_chroma_data`.
2. Validated the restored volume first in an isolated temporary staging container (`nyayaai-chromadb-verify` on `127.0.0.1:8003`) across initial boot, restart, and container recreation **before** stopping or modifying the original `nyayaai-chromadb` container.
3. Stopped and renamed the original container to `nyayaai-chromadb-legacy-rollback-20261207` rather than deleting it, preserving its original `/data` writable layer intact as an instant rollback container.
4. Set explicit Compose project isolation (`name: nyayaai-chroma`) and `external: true` on `nyayaai_chroma_data` in [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml). Because the legacy container carried `com.docker.compose.project=backend`, isolating the remediated stack under `name: nyayaai-chroma` prevented `docker compose up -d` from reclaiming or deleting `nyayaai-chromadb-legacy-rollback-20261207`, while `external: true` attaches cleanly to `nyayaai_chroma_data` and protects it from `docker compose down -v`.

---

## 2. Cold Backup Verification & Restored Volume Contents

### Cold Backup Integrity (Pre- and Post-Remediation)

| Property | Measured Value |
|---|---|
| Backup Archive Path | [nyayaai_chroma_actual_data_20261207.tar.gz](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz) |
| Compressed Size (bytes) | `11,985,919` (verified pre- and post-remediation) |
| SHA-256 (Pre-Remediation) | `ecae983f1e023b931f997adbc1e49f09648773da4acf9a0e4852af12526e01cc` |
| SHA-256 (Post-Remediation) | `ecae983f1e023b931f997adbc1e49f09648773da4acf9a0e4852af12526e01cc` |
| Uncompressed Payload (Phase 2C.12) | `17,643,684` bytes (`7` entries: `2` directories, `5` files, zero WAL/SHM sidecars) |

### Restored `nyayaai_chroma_data` Contents (Mounted at `/data`)

| Container Path (`/data`) | Size (bytes) | Purpose |
|---|---|---|
| `/data/chroma.sqlite3` | `16,400,384` | SQLite collection catalog, documents, metadata, and segment metadata |
| `/data/6428b601-5688-4781-b205-1e581fbe4861/data_level0.bin` | `1,242,800` | HNSW base layer vector storage (`800` records × `3072` dims) |
| `/data/6428b601-5688-4781-b205-1e581fbe4861/header.bin` | `100` | HNSW index header |
| `/data/6428b601-5688-4781-b205-1e581fbe4861/length.bin` | `400` | HNSW label-to-element length table |
| `/data/6428b601-5688-4781-b205-1e581fbe4861/link_lists.bin` | `0` | HNSW upper-layer links (empty for single-layer `800`-node graph) |

No `.sqlite3-wal` or `.sqlite3-shm` sidecar files were created during archive extraction or across read-only server startups.

---

## 3. Changes to `backend/docker-compose.chroma.yml`

Updated [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L1-L21):

| Setting | Before (Phase 2C.12) | After (Phase 2C.13) | Rationale |
|---|---|---|---|
| Compose project `name` | *(defaulted to directory name `backend`)* | `name: nyayaai-chroma` | Prevents Compose from matching/deleting `nyayaai-chromadb-legacy-rollback-20261207` (`project=backend`) |
| `services.chromadb.image` | `ghcr.io/chroma-core/chroma:latest` | `ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6` | Pins exact locally verified `1.0.0` digest; prevents unpinned `:latest` drift |
| `services.chromadb.volumes` | `nyayaai_chroma_data:/chroma/chroma` | `nyayaai_chroma_data:/data` | Matches `/config.yaml` (`persist_path: "/data"`) |
| `volumes.nyayaai_chroma_data` | `name: nyayaai_chroma_data` | `name: nyayaai_chroma_data` + `external: true` | Attaches existing restored volume cleanly and protects it from `docker compose down -v` |
| `ports` / `IS_PERSISTENT` / `restart` | `127.0.0.1:8002:8000` / `"TRUE"` / `unless-stopped` | Unchanged | Preserves loopback-only binding and persistence flags |

Live container inspection on the deployed `nyayaai-chromadb` confirms:
- `Image`: `ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6` (`1e0b73a187a2`)
- `Mounts`: `[{"Type":"volume","Name":"nyayaai_chroma_data","Source":"/var/lib/docker/volumes/nyayaai_chroma_data/_data","Destination":"/data","Driver":"local","Mode":"rw","RW":true,"Propagation":""}]`
- `Ports`: `127.0.0.1:8002->8000/tcp`

---

## 4. Exact Chronological Commands Executed

1. **Pre-execution environment inspection (read-only):**
   ```powershell
   docker images --format "{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}"
   docker exec nyayaai-chromadb ls -la /chroma/chroma /data
   docker exec nyayaai-chromadb cat /config.yaml
   docker inspect ghcr.io/chroma-core/chroma:latest --format "RepoTags={{json .RepoTags}} RepoDigests={{json .RepoDigests}} Id={{.Id}}"
   docker volume inspect nyayaai_chroma_data
   ```
2. **Cold backup integrity check & empty-volume verification:**
   ```powershell
   Get-Item "backend\backups\chroma\nyayaai_chroma_actual_data_20261207.tar.gz" | Select-Object FullName, Length
   (Get-FileHash -Algorithm SHA256 "backend\backups\chroma\nyayaai_chroma_actual_data_20261207.tar.gz").Hash
   docker run --rm -v nyayaai_chroma_data:/vol:ro alpine:latest ls -la /vol
   ```
3. **Non-destructive extraction into `nyayaai_chroma_data` (original container untouched):**
   ```powershell
   docker run --rm -v "d:\Downloads\BEST AI PROJECTS\NyayaAI\backend\backups\chroma:/backup:ro" -v nyayaai_chroma_data:/data alpine:latest sh -c 'if ls -A /data | grep -q .; then echo NOT_EMPTY; exit 1; fi; tar -xzf /backup/nyayaai_chroma_actual_data_20261207.tar.gz -C /data; ls -la /data /data/6428b601-5688-4781-b205-1e581fbe4861'
   ```
4. **Isolated staging validation (`127.0.0.1:8003`) across initial boot, restart, and container recreation:**
   ```powershell
   docker run -d --name nyayaai-chromadb-verify -p 127.0.0.1:8003:8000 -e IS_PERSISTENT=TRUE -v nyayaai_chroma_data:/data ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8003 staging_initial
   docker restart nyayaai-chromadb-verify
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8003 staging_restart
   docker rm -f nyayaai-chromadb-verify
   docker run -d --name nyayaai-chromadb-verify -p 127.0.0.1:8003:8000 -e IS_PERSISTENT=TRUE -v nyayaai_chroma_data:/data ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8003 staging_recreate
   docker rm -f nyayaai-chromadb-verify
   ```
5. **Preserve original container & cutover via updated Compose file (`127.0.0.1:8002`):**
   ```powershell
   docker stop nyayaai-chromadb
   docker rename nyayaai-chromadb nyayaai-chromadb-legacy-rollback-20261207
   docker compose -f backend/docker-compose.chroma.yml config
   docker compose -f backend/docker-compose.chroma.yml up -d
   docker inspect nyayaai-chromadb --format "Image={{.Config.Image}} Mounts={{json .Mounts}}"
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8002 prod_cutover
   ```
6. **Production restart and Compose `--force-recreate` persistence checks:**
   ```powershell
   docker restart nyayaai-chromadb
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8002 prod_restart
   docker compose -f backend/docker-compose.chroma.yml up -d --force-recreate
   docker inspect nyayaai-chromadb --format "Image={{.Config.Image}} Mounts={{json .Mounts}}"
   backend\.venv\Scripts\python.exe "C:\Users\Jay\.gemini\antigravity\brain\bf27195a-1586-48e3-8fb2-6674127cea16\scratch\verify_chroma.py" 8002 prod_force_recreate
   docker ps -a --filter name=nyayaai-chromadb --format "{{.Names}} | {{.Status}} | {{.Image}} | {{.Ports}}"
   docker exec nyayaai-chromadb ls -la /data /data/6428b601-5688-4781-b205-1e581fbe4861
   ```
7. **Post-remediation backup hash, lock flags, and Git check:**
   ```powershell
   Get-Item "backend\backups\chroma\nyayaai_chroma_actual_data_20261207.tar.gz" | Select-Object Length
   (Get-FileHash -Algorithm SHA256 "backend\backups\chroma\nyayaai_chroma_actual_data_20261207.tar.gz").Hash
   backend\.venv\Scripts\python.exe -c "import chromadb; print('chromadb_client_version:', chromadb.__version__)"
   Select-String -Path "backend\app\rag\indexing\v2_vector_indexer.py","backend\scripts\index_constitution_v2.py" -Pattern "PHASE_2B_LIVE_EXECUTION_ENABLED\s*=|CLI_LIVE_CLIENT_WIRING_ENABLED\s*="
   git status --short
   git diff --check -- backend/docker-compose.chroma.yml
   ```

---

## 5. Verification Results Matrix (All 6 Checkpoints)

Every checkpoint ran the same strictly read-only verification script (`verify_chroma.py`):

| Checkpoint | Endpoint | Heartbeat | Version | Collections | `v1` Count | `v1` Dim | `v1` Metadata | HNSW Top-3 IDs Match / Self-Distance | `v2` Absent |
|---|---|---|---|---|---:|---:|---|---|---|
| `staging_initial` | `127.0.0.1:8003` | `1796647078273490768` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Top-1 self-match (`0.0`), `#2` `0.2014082`, `#3` `0.22327226` | `true` (`NotFoundError`) |
| `staging_restart` | `127.0.0.1:8003` | `1796647130893793394` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Identical (`0.0`, `0.2014082`, `0.22327226`) | `true` (`NotFoundError`) |
| `staging_recreate` | `127.0.0.1:8003` | `1796647186280896755` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Identical (`0.0`, `0.2014082`, `0.22327226`) | `true` (`NotFoundError`) |
| `prod_cutover` | `127.0.0.1:8002` | `1796647333152546864` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Identical (`0.0`, `0.2014082`, `0.22327226`) | `true` (`NotFoundError`) |
| `prod_restart` | `127.0.0.1:8002` | `1796647702345751644` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Identical (`0.0`, `0.2014082`, `0.22327226`) | `true` (`NotFoundError`) |
| `prod_force_recreate` | `127.0.0.1:8002` | `1796647875279077888` | `1.0.0` | `["nyayaai_legal_documents"]` | `800` | `3072` | `null` | Identical (`0.0`, `0.2014082`, `0.22327226`) | `true` (`NotFoundError`) |

Observed HNSW top-3 returned IDs across all 6 checkpoints:
1. `df53b67fdb0dad3c1d7e2505c6b2b5d4d78ab6a15e2098699179948d187404dc` (`distance = 0.0`)
2. `373da0a7d5d819255cccece14d346d72b21996c9c92a84dc99d5327194f0a8e5` (`distance = 0.2014082`)
3. `a7bbcf05897f2331f6dc7bb20a440f9ba2d16b078143525910508a6a2cf4a341` (`distance = 0.22327226`)

---

## 6. Client `1.5.9` / Server `1.0.0` Compatibility Assessment

- **Installed Python Client:** `chromadb==1.5.9` (`backend/.venv`).
- **Running Server Binary:** ChromaDB `"1.0.0"` (`ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6`).
- **Live-Verified Read Path:** `HttpClient` initialization (`/api/v2/auth/identity`), `heartbeat()`, `get_version()`, `list_collections()`, `get_collection(..., embedding_function=None)`, `count()`, `col.metadata`, `get(limit=1, include=["embeddings", "metadatas"])`, HNSW `query(...)` over `3072`-dim vectors, and `NotFoundError` for missing `nyayaai_constitution_v2` all executed cleanly with zero warnings or protocol errors across all 6 checkpoints.
- **Pinning Rationale:** Keeping the exact verified `1.0.0` image digest avoids an unverified in-place server schema or HNSW upgrade during persistence remediation and guarantees 100% binary parity with the existing `chroma.sqlite3` and HNSW index files.
- **Deferred Write-Path Check:** Write-path interoperability (`create_collection` with `hnsw:space=cosine` via `ChromaV2ClientAdapter`, and `upsert`/`get` on `nyayaai_constitution_v2`) was **not** executed in Phase 2C.13 per strict read-only rules and remains an explicit Gate 4 / Gate 5 verification item once Gate 4 authorization is granted.

---

## 7. Preserved Rollback Sources & Recovery Procedures

Both independent rollback sources remain intact and verified:
1. **Legacy container with untouched writable layer:** `nyayaai-chromadb-legacy-rollback-20261207` (`Exited (0)`).
2. **Cold backup archive:** [nyayaai_chroma_actual_data_20261207.tar.gz](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz) (`11,985,919` bytes, SHA-256 `ecae983f1e023b931f997adbc1e49f09648773da4acf9a0e4852af12526e01cc`).

### Procedure A — Instant Cutback to Original Container Writable Layer
```powershell
docker stop nyayaai-chromadb
docker rename nyayaai-chromadb nyayaai-chromadb-remediated-paused
docker rename nyayaai-chromadb-legacy-rollback-20261207 nyayaai-chromadb
docker start nyayaai-chromadb
```

### Procedure B — Clean Volume Restore from Cold Backup Archive
```powershell
docker compose -f backend/docker-compose.chroma.yml down
docker volume rm nyayaai_chroma_data
docker volume create nyayaai_chroma_data
docker run --rm -v "d:\Downloads\BEST AI PROJECTS\NyayaAI\backend\backups\chroma:/backup:ro" -v nyayaai_chroma_data:/data alpine:latest tar -xzf /backup/nyayaai_chroma_actual_data_20261207.tar.gz -C /data
docker compose -f backend/docker-compose.chroma.yml up -d
```

---

## 8. Unresolved Risks & Gate 4 Prerequisites

1. **`1.5.9` Client -> `1.0.0` Server Write-Path Interop:** `create_collection(..., metadata={"hnsw:space": "cosine"})` and `upsert` have not been tested against live server `1.0.0` (only mocked/in-memory in offline tests). Gate 4 (`--create-collection-only` after unlocking under explicit authorization) will exercise `create_collection` first with zero Gemini calls.
2. **Legacy Container Retention:** `nyayaai-chromadb-legacy-rollback-20261207` remains stopped on the Docker host and should be retained until after Gate 4/5 completes and the user explicitly authorizes container cleanup.
3. **Fresh-Host Deployment Note:** Because [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L16-L21) marks `nyayaai_chroma_data` as `external: true` to protect existing data, a brand-new host must run `docker volume create nyayaai_chroma_data` once before `docker compose -f backend/docker-compose.chroma.yml up -d`.
4. **Execution Locks Remain Active:** Both `PHASE_2B_LIVE_EXECUTION_ENABLED` and `CLI_LIVE_CLIENT_WIRING_ENABLED` remain `False`.

---

## Final Verdict

`PERSISTENCE REMEDIATION VERIFIED — READY FOR GATE 4 REVIEW`
