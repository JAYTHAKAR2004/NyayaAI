# NyayaAI — Phase 2C.14: Gate 4 Execution & Safety-Lock Check Report

- **Phase:** Phase 2C.14 (Gate 4: Empty v2 Collection Creation Attempt)
- **Prior Baseline:** Phase 2C.13 ([phase2c_13_persistence_remediation.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_13_persistence_remediation.md) — `PERSISTENCE REMEDIATION VERIFIED — READY FOR GATE 4 REVIEW`)
- **Target v2 Collection:** `nyayaai_constitution_v2`
- **Protected v1 Collection:** `nyayaai_legal_documents` (`800` records, `3072` dims — strictly untouched)
- **Execution Locks Observed (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
  - `NYAYAAI_ENABLE_V2_INDEXING = None` (unset in process environment)
- **Side Effects Executed:** **None** (Gate 4 stopped cleanly at the library/CLI safety locks without modifying locks, calling ChromaDB write APIs, or calling Gemini/`count_tokens`).
- **Final Verdict:** `GATE 4 BLOCKED — SAFETY GATE OR VERIFICATION FAILURE`

---

## 1. Pre-Execution Checklist Verification (6 Required Checks)

| # | Requirement | Verified Evidence | Status |
|---|---|---|---|
| 1 | Execution locks & CLI configuration | `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48)); `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57)); `NYAYAAI_ENABLE_V2_INDEXING = None`. Live CLI `--create-collection-only` exited cleanly with code `2`: `ERROR: Live v2 indexing is locked internally (PHASE_2B_LIVE_EXECUTION_ENABLED=False).` | **LOCKED (`BLOCKED` BY DESIGN)** |
| 2 | Exact target collection name | `DEFAULT_V2_COLLECTION = "nyayaai_constitution_v2"` ([v2_indexer.py:16](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/evaluation/v2_indexer.py#L16)), strictly enforced in CLI ([index_constitution_v2.py:164](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L164)), indexer ([v2_vector_indexer.py:963](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L963)), and adapter ([chroma_v2_adapter.py:64](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L64)). | **VERIFIED** |
| 3 | Persistent volume mounted at `/data` | `docker inspect nyayaai-chromadb`: `Status=running`, `Image=ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6`, `Mounts=[{"Type":"volume","Name":"nyayaai_chroma_data","Destination":"/data","RW":true}]`. | **VERIFIED** |
| 4 | Protected v1 count (`800`) | Live read-only check on `127.0.0.1:8002`: `heartbeat = 1796648268915114065`, `server_version = "1.0.0"`, `collections = ["nyayaai_legal_documents"]`, `v1_count = 800`, `v1_dim = 3072`, `v1_metadata = null`, HNSW self-match `distance = 0.0`. | **VERIFIED** |
| 5 | Target v2 absent | `client.get_collection("nyayaai_constitution_v2", embedding_function=None)` raised `NotFoundError` (`v2_absent = true`). | **VERIFIED** |
| 6 | Zero-embedding / zero-write path guarantee | CLI `--create-collection-only` branch ([index_constitution_v2.py:163-219](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L163-L219)) never instantiates `_build_live_embedding_service()`, never reads chunks JSONL, and calls only `V2VectorIndexer.create_v2_collection_only(execute=True)` ([v2_vector_indexer.py:951-1009](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L951-L1009)), which calls `list_collections()`, `create_collection(name=target, metadata=...)`, and read-only post-create verification (`_refresh_and_validate_collection(..., check_sample_dim=False)`). Adapter enforces `embedding_function=None` on both `create_collection()` and `get_collection()` ([chroma_v2_adapter.py:220-278](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L220-L278)). | **VERIFIED** |

### Configured 8-Key Provenance Contract (Ready for Gate 4)

Confirmed via `V2EmbeddingProvenance.to_collection_metadata()` ([v2_vector_indexer.py:37-43](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L37-L43) and [v2_vector_indexer.py:196-207](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L196-L207)):

| Key | Configured Value |
|---|---|
| `embedding_provider` | `"gemini"` |
| `embedding_model` | `"gemini-embedding-001"` |
| `embedding_dimension` | `3072` |
| `corpus_version` | `"Constitution v2"` |
| `chunker_version` | `"v2"` |
| `source` | `"constitution.pdf"` |
| `distance_metric` | `"l2"` |
| `hnsw:space` | `"l2"` |

---

## 2. Why Gate 4 Is Blocked (Observed Gate Refusal)

Executing the configured CLI without modifying any safety locks produced:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\index_constitution_v2.py --create-collection-only
```
Output:
```text
ERROR: Live v2 indexing is locked internally (PHASE_2B_LIVE_EXECUTION_ENABLED=False).
CLI_EXIT_CODE=2
```

All three independent safety gates currently block Gate 4 execution unless explicitly unlocked for the Gate 4 window:
1. **Gate 1 (Library lock):** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` in [v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48) -> blocks `assert_live_execution_authorized(execute=True)` at [v2_vector_indexer.py:606-609](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L606-L609).
2. **Gate 2 (Environment flag):** `NYAYAAI_ENABLE_V2_INDEXING=true` is not set in `os.environ` -> required immediately after Gate 1 passes at [v2_vector_indexer.py:610-615](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L610-L615).
3. **Gate 3 (CLI live adapter wiring lock):** `CLI_LIVE_CLIENT_WIRING_ENABLED = False` in [index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57) -> blocks live `_build_live_chroma_adapter()` wiring when invoked via CLI subprocess ([index_constitution_v2.py:177-182](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L177-L182)).

Per Phase 2C.14 rules (*"Do not silently modify or bypass safety locks... STOP and report exactly which authorization or controlled configuration change is required. Do not change source code just to bypass a gate"*), execution stopped here with zero mutations.

---

## 3. Exact Controlled Change Required to Unblock Gate 4

Choose **one** of the following explicit user-authorized procedures to execute Gate 4 (empty `nyayaai_constitution_v2` creation only, zero Gemini/document writes):

### Option A — CLI `--create-collection-only` Execution (Recommended)
Authorize a tightly scoped, temporary Gate 4 unlock sequence:
1. Temporarily set `PHASE_2B_LIVE_EXECUTION_ENABLED = True` in [v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48) and `CLI_LIVE_CLIENT_WIRING_ENABLED = True` in [index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57) (making zero other code changes).
2. In a single scoped command with `NYAYAAI_ENABLE_V2_INDEXING=true` set only for that subprocess, execute:
   ```powershell
   $env:NYAYAAI_ENABLE_V2_INDEXING = "true"
   backend\.venv\Scripts\python.exe backend\scripts\index_constitution_v2.py --create-collection-only --chroma-host 127.0.0.1 --chroma-port 8002
   Remove-Item Env:NYAYAAI_ENABLE_V2_INDEXING
   ```
3. Immediately restore both locks to `False`:
   - `PHASE_2B_LIVE_EXECUTION_ENABLED = False`
   - `CLI_LIVE_CLIENT_WIRING_ENABLED = False`
4. Verify read-only on `127.0.0.1:8002`: `v1_count == 800`, `v2` exists with `count == 0`, all 8 provenance metadata keys persisted, `hnsw:space == "l2"`, and both locks confirmed `False`.

### Option B — Injected-Adapter Execution (Keeps `CLI_LIVE_CLIENT_WIRING_ENABLED = False`)
Authorize a temporary unlock of `PHASE_2B_LIVE_EXECUTION_ENABLED = True` **only**:
1. Temporarily set `PHASE_2B_LIVE_EXECUTION_ENABLED = True` in [v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48) (leaving `CLI_LIVE_CLIENT_WIRING_ENABLED = False`).
2. Run a one-shot Python call in `backend\.venv\Scripts\python.exe` with `NYAYAAI_ENABLE_V2_INDEXING=true` passing an explicit `ChromaV2ClientAdapter(host="127.0.0.1", port=8002)` to `V2VectorIndexer(...).create_v2_collection_only(execute=True)` (or `index_constitution_v2.main(["--create-collection-only"], chroma_client=adapter)`).
3. Immediately restore `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and unset `NYAYAAI_ENABLE_V2_INDEXING`.
4. Verify `v1_count == 800`, `v2` exists with `count == 0`, 8-key provenance metadata + `hnsw:space == "l2"`, and `PHASE_2B_LIVE_EXECUTION_ENABLED = False`.

---

## 4. Invariant Confirmation (Zero Unapproved Side Effects)

- **ChromaDB state (`127.0.0.1:8002`):** Unchanged (`nyayaai_legal_documents` = `800` records, `3072` dims; `nyayaai_constitution_v2` = absent).
- **Gemini API / `count_tokens` / Embeddings:** Zero calls made.
- **Execution locks:** Both `PHASE_2B_LIVE_EXECUTION_ENABLED` and `CLI_LIVE_CLIENT_WIRING_ENABLED` remain `False` and unmodified.
- **Infrastructure / Corpus / Backup / `.env` / Git:** Completely untouched.

---

## Final Verdict

`GATE 4 BLOCKED — SAFETY GATE OR VERIFICATION FAILURE`
