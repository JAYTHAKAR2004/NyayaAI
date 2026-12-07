# NyayaAI — Phase 2C.12: Gate 4 Preflight Inspection Report

- **Phase:** Phase 2C.12 (Read-Only Gate 4 Preflight Inspection)
- **Prior Baseline:** Phase 2C.11 (`READY FOR EXPLICIT LIVE-INDEXING AUTHORIZATION`) + verified cold backup archive
- **Target v2 Collection:** `nyayaai_constitution_v2`
- **Protected v1 Collection:** `nyayaai_legal_documents` (`800` records, `3072` dims — strictly read-only / unmodified)
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Audit Scope:** Strictly read-only inspection (zero collection creations, zero Gemini/count_tokens calls, zero embeddings, zero Docker/container/backup/volume mutations).
- **Final Verdict:** `NOT READY — PERSISTENCE OR SAFETY BLOCKERS REMAIN`

---

## 1. Findings & Independently Verified Evidence

| Check Area | Independently Observed Result |
|---|---|
| ChromaDB Endpoint (`127.0.0.1:8002`) | Reachable (`heartbeat = 1796645664388419361`) |
| ChromaDB Client / Server Versions | Client `chromadb==1.5.9` / Server `"1.0.0"` |
| Collections Present (`list_collections()`) | `["nyayaai_legal_documents"]` (`1` collection total) |
| Protected v1 (`nyayaai_legal_documents`) | `count == 800`, `sample_dim == 3072`, `metadata == None` (`null`) |
| Target v2 (`nyayaai_constitution_v2`) | Absent (`NotFoundError: Collection [nyayaai_constitution_v2] does not exist`) |
| Docker Mount (`nyayaai-chromadb`) | `Name: nyayaai_chroma_data`, `Destination: /chroma/chroma`, `Mode: rw` |
| Docker Compose Definition | [docker-compose.chroma.yml:1-16](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L1-L16) (`ghcr.io/chroma-core/chroma:latest`, `127.0.0.1:8002:8000`, `IS_PERSISTENT: "TRUE"`, volume `nyayaai_chroma_data:/chroma/chroma`) |
| Gemini Account Evidence (Gate 5 Pre-Context) | Google AI Studio **Tier 1** (`3,000 RPM`, `1M TPM`, `Unlimited RPD` screenshot-verified); **₹500** prepaid credits user-confirmed (billing linkage verified prior to Gate 5) |
| Both Source Execution Locks | `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False` |

---

## 2. Critical Persistence Mismatch (`/data` vs. `/chroma/chroma`)

Read-only inspection of `docker inspect nyayaai-chromadb --format "{{json .Mounts}}"` and [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml) confirmed a **critical volume-mount mismatch**:

- **Configured Docker Mount (`docker-compose.chroma.yml:11`):** Mounts named volume `nyayaai_chroma_data` at `/chroma/chroma` (the ChromaDB `0.x` legacy persistence path).
- **Actual ChromaDB `1.0.0` Configuration (`/config.yaml`):** Sets `persist_path: "/data"`.
- **Actual Impact:** The named volume `nyayaai_chroma_data` is empty, while the live SQLite database (`chroma.sqlite3`) and `800`-record HNSW index live inside `/data` in the **ephemeral container writable layer**. Any container recreation (`docker compose down`, `up --force-recreate`, image update, or container removal) would immediately wipe `/data`, destroying both `nyayaai_legal_documents` (`800` records) and any newly created `nyayaai_constitution_v2` collection or paid Gemini embeddings.

### Recommended Safe Persistence Remediation (Future Phase Only — NOT Applied)
Do **not** modify Docker or containers during this read-only preflight. Before executing Gate 4, authorize a separate persistence-fix phase:
1. Keep [nyayaai_chroma_actual_data_20261207.tar.gz](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz) untouched (and retain an independent copy outside the Docker volume).
2. Extract the cold backup archive cleanly into a persistent named Docker volume mounted at `/data` (either `nyayaai_chroma_data` after confirming it is empty, or a dedicated named volume), leaving the existing container stopped/intact as a fallback until verified.
3. Update [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml) to mount that volume at `/data` (`nyayaai_chroma_data:/data`) and pin an explicit ChromaDB image version instead of unpinned `:latest`.
4. Start the new `/data`-backed container, run read-only verification (`nyayaai_legal_documents.count() == 800`, `sample_dim == 3072`, `metadata == None`, `nyayaai_constitution_v2` absent), and test container restart/recreate persistence before cleaning up the fallback container.

---

## 3. Cold Backup Archive Assessment

Inspected `backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz` read-only via Python `tarfile`:

| Property | Measured Value |
|---|---|
| File Path | `backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz` |
| Compressed Size | **`11,985,919` bytes** (`17,643,684` bytes uncompressed) |
| SHA-256 | `ecae983f1e023b931f997adbc1e49f09648773da4acf9a0e4852af12526e01cc` |
| Archive Contents (`7` entries: `2` dirs, `5` files) | `.` (dir), `./chroma.sqlite3` (`16,400,384` bytes), `./6428b601-5688-4781-b205-1e581fbe4861/` (dir: `data_level0.bin` `1,242,800` B, `header.bin` `100` B, `length.bin` `400` B, `link_lists.bin` `0` B) |

- **Adequacy Assessment:** Structurally complete cold backup — contains the full SQLite catalog/document store and the `800`-vector HNSW segment directory with **no uncheckpointed WAL/SHM sidecar files** (`link_lists.bin == 0` bytes is expected for a single-layer 800-vector HNSW graph).
- **Mandatory Caveat:** **Backup restoration has NOT been tested.** Recoverability remains unproven until a test restore into a mounted `/data` volume is verified read-only.

---

## 4. Gate 4 Configuration Review & Blocking Determination

Inspected [chroma_v2_adapter.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py), [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py), and [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py):

1. **Exact Target Restriction (`nyayaai_constitution_v2`):**
   - `ChromaV2ClientAdapter._validate_adapter_target_collection()` ([chroma_v2_adapter.py:61-68](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L61-L68)), `_validate_returned_handle()` (`line 200`), `V2VectorIndexer.create_v2_collection_only()` ([v2_vector_indexer.py:958-961](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L958-L961)), and CLI `--create-collection-only` ([index_constitution_v2.py:164](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L164)) restrict creation strictly to `"nyayaai_constitution_v2"` and reject `"nyayaai_legal_documents"` case-insensitively before any client call.
2. **Zero Gemini Calls & Zero Vector/Document Writes:**
   - `create_v2_collection_only()` (`v2_vector_indexer.py:951-1009`) never instantiates, requires, or calls `embedding_service` or `collection.add()`, and CLI `--create-collection-only` (`index_constitution_v2.py:163-219`) omits `embedding_service` entirely, creating an empty (`count == 0`) collection with `embedding_function=None`.
3. **Provenance Metadata & `hnsw:space` Contract:**
   - `V2EmbeddingProvenance().to_collection_metadata()` emits all 7 required provenance keys (`embedding_provider="gemini"`, `embedding_model="gemini-embedding-001"`, `embedding_dimension=3072`, `corpus_version="Constitution v2"`, `chunker_version="v2"`, `source="constitution.pdf"`, `distance_metric="l2"`) plus `"hnsw:space": "l2"`, and immediately re-fetches via `get_collection(..., embedding_function=None)` to verify persisted metadata + `configuration_json` (`hnsw.space`).
4. **ChromaDB Client `1.5.9` vs Server `1.0.0` Compatibility Risk:**
   - Read-only calls (`heartbeat`, `get_version`, `list_collections`, `get_collection(..., embedding_function=None)`, `configuration_json`) succeeded on server `1.0.0`. Write-side compatibility (whether `1.5.9` `create_collection(..., metadata=...)` persists all 8 keys and populates `configuration_json` cleanly on server `1.0.0`) remains a low/medium protocol risk that Gate 4 (`0` vectors) is specifically designed to validate.
5. **CLI Flags & Required Execution Locks (Later Gate 4 Only):**
   - Requires temporary unlock of **BOTH** `PHASE_2B_LIVE_EXECUTION_ENABLED = True` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48)) and `CLI_LIVE_CLIENT_WIRING_ENABLED = True` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57)), plus `NYAYAAI_ENABLE_V2_INDEXING=true` in `os.environ`, and `--create-collection-only`.
6. **Gate 4 Blocking Determination:**
   - **BLOCKED.** Even though Gate 4 code controls are sound, executing Gate 4 while ChromaDB writes to an ephemeral writable layer at `/data` puts newly created metadata (and subsequent Gate 5/6 paid embeddings) at direct risk of loss on any container recreation, and misses the safest zero-v2-data window to test cold backup restoration into a properly mounted `/data` volume.

---

## 5. Safety & Isolation Verification

Confirmed read-only throughout Phase 2C.12:
- `nyayaai_legal_documents` (`v1`) remains untouched at `800` records (`3072` dims, `metadata=None`).
- `nyayaai_constitution_v2` (`v2`) remains absent (`NotFoundError`).
- Zero Gemini API calls, `count_tokens` calls, embeddings, or ChromaDB writes performed.
- Zero changes to execution locks (`False` / `False`), source code, tests, corpus, `.env`, Docker files, backups, volumes, or Git state. Zero secrets printed.

---

## 6. Remaining Risks & Exact Recommended Next Step

- **Blocking Risks:**
  1. **Ephemeral Writable-Layer Storage (`/data` unmounted):** Active database is not backed by `nyayaai_chroma_data`.
  2. **Untested Backup Restoration:** Cold archive `nyayaai_chroma_actual_data_20261207.tar.gz` has not been restore-tested.
- **Secondary / Subsequent-Gate Risks:** `chromadb==1.5.9` client -> `1.0.0` server `create_collection` metadata serialization (validated at Gate 4); `GOOGLE_API_KEY` -> Tier 1 / ₹500 billing linkage & exact Gemini token counts (verified before Gate 5); single-host `_ProcessFileLock` limits.
- **Exact Recommended Next Step:**
  Authorize a dedicated **Non-Destructive Persistence Remediation & Backup Restore Verification** step to populate a persistent volume from `nyayaai_chroma_actual_data_20261207.tar.gz`, mount it at `/data` in [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml) (pinning the ChromaDB image tag), verify `nyayaai_legal_documents.count() == 800` persists across container restart/recreate, and then re-confirm Gate 4 readiness before running `--create-collection-only`.

---

`NOT READY — PERSISTENCE OR SAFETY BLOCKERS REMAIN`
