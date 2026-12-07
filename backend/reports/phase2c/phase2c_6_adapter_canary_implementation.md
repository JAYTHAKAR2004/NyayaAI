# NyayaAI — Phase 2C.6: ChromaV2ClientAdapter & Controlled Indexing Gates Implementation Report

- **Phase:** Phase 2C.6 (Resolving Preflight Finding H-1 Offline)
- **Branch:** `feature/constitution-audit-v2`
- **Base Commit:** `88cd0ce` (`feat(rag): complete constitution v2 indexing preparation`)
- **Internal Execution Lock:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
- **Secondary CLI Wiring Gate:** `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57)) *(line 56 in initial Phase 2C.6; shifted by 1 line in Phase 2C.8)*
- **Execution Mode:** Strictly offline implementation & mocked/fake verification (`0` live Gemini API calls, `0` ChromaDB connections/writes)
- **Final Verdict:** `READY FOR PHASE 2C.7 INDEPENDENT CODE REVIEW`

---

## 1. Architecture Changes

Phase 2C.6 resolves Phase 2C.5 High finding **H-1** by adding an isolated ChromaDB HTTP client adapter, a collection-creation-only control, bounded canary batch capping (`max_batches`), and explicit CLI modes without weakening any Phase 2B safety gate or touching live services:

- **Isolated Adapter ([chroma_v2_adapter.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py)):** Implements `ChromaClientProtocol` for `chromadb.HttpClient` while keeping `chromadb` out of top-level imports.
- **Indexer Controls ([v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py)):** Adds `V2CollectionCreationResult`, `V2VectorIndexer.create_v2_collection_only()`, `_validate_max_batches()`, and `max_batches` / `remaining_chunks_count` support on `index_chunks()` and `V2IndexResult`.
- **Package Exports ([__init__.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/__init__.py)):** Exports `ChromaV2ClientAdapter`, `ChromaConnectionError`, `ChromaCollectionNotFoundError`, `DEFAULT_CHROMA_HOST`, `DEFAULT_CHROMA_PORT`, and `V2CollectionCreationResult`.
- **CLI Gates ([index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py)):** Separates `--dry-run`, `--create-collection-only`, and `--execute` (with optional `--max-batches`), defaulting strictly to offline `--dry-run` and keeping `CLI_LIVE_CLIENT_WIRING_ENABLED = False`.

---

## 2. `ChromaV2ClientAdapter` Behavior

- **Defaults & Lazy Initialization:** Defaults to `host="127.0.0.1"`, `port=8002`, and `expected_provenance=V2EmbeddingProvenance()`. Rejects empty/non-string hosts, non-integer/boolean/out-of-range ports (`1..65535`), and invalid provenance types at construction. Imports `chromadb` only inside `_default_http_client_factory()` on first operation; `__init__` and module import open zero connections and create zero collections.
- **Dependency Injection:** Accepts `client` or `client_factory` so all unit tests run purely in-memory using `FakeRawChromaHttpClient`.
- **Mandatory `embedding_function=None`:** Passes `embedding_function=None` explicitly on every `raw_client.create_collection(...)` and `raw_client.get_collection(...)` call so ChromaDB `1.5.9` never attaches `DefaultEmbeddingFunction`.
- **v1 & Provenance Protection:** Validates `validate_target_collection_name()` before touching the raw client (blocking `nyayaai_legal_documents` case-insensitively and invalid names). Validates all 7 provenance fields + `hnsw:space` before `create_collection()`, verifies returned handle names (`_validate_returned_handle`), checks `configuration_json` HNSW `space`, and re-fetches via `get_collection(..., validate_provenance=True)` right after creation.
- **Explicit Error Mapping:** Maps missing collections to `ChromaCollectionNotFoundError` (`LookupError`) and network/connection failures to `ChromaConnectionError` (`RuntimeError`), while preserving `"already exists"` / `"unique"` creation races for safe recovery.

---

## 3. Collection-Creation-Only Control (`create_v2_collection_only`)

- Implemented in `V2VectorIndexer.create_v2_collection_only(*, execute: bool = False) -> V2CollectionCreationResult`:
  - Enforces all 3 authorization gates via `assert_live_execution_authorized(execute=execute)`.
  - Requires exact target `"nyayaai_constitution_v2"` (`DEFAULT_V2_COLLECTION`), raising `UnsafeTargetCollectionError` for any other name (including v1).
  - Requires `self.chroma_client` only — **never** requires, calls, or accesses `embedding_service` or `add()`.
  - Runs under `_ProcessFileLock(self.lock_file)`.
  - If `nyayaai_constitution_v2` does not exist: creates it with `provenance.to_collection_metadata()` (all 7 fields + `hnsw:space="l2"`), handles creation race cleanly, and executes a fresh `get_collection` verification (`created=True`, `existing_count=0`).
  - If `nyayaai_constitution_v2` already exists: verifies provenance, `hnsw:space`, `configuration_json`, and existing vector dimensions (`check_sample_dim=True`), returning `created=False, already_existed=True` if compatible or raising `ProvenanceValidationError` if incompatible — never deleting or overwriting existing collections or v1.

---

## 4. Controlled Canary Batch Behavior (`max_batches`)

- Added `max_batches: int | None = None` to `V2VectorIndexer.index_chunks()`, validated via `_validate_max_batches()`:
  - `None` preserves existing full-run behavior.
  - Rejects `bool` (`True`/`False`), `0`, negative integers, floats, and strings with `ValueError`.
- Preserves deterministic `batch_size=50` ordering, pre-embed and pre-write `_refresh_and_validate_collection()` checks, `_filter_existing_batch()` duplicate/resume filtering, `validate_embedding_vectors()`, bounded `_embed_batch_with_retry()`, and `_ProcessFileLock` cleanup.
- Stops cleanly after `batches_executed == max_batches`:
  - With `max_batches=1` on `801` chunks (`batch_size=50`), writes only Batch `1` (`50` chunks), skips unnecessary post-canary `32s` sleep, and accurately reports `batches_executed=1`, `indexed_count=50`, `skipped_existing_count=0`, `remaining_chunks_count=751`.
  - Subsequent resume (`max_batches=None`) skips those `50` inserted IDs (`skipped_existing_count=50`), indexes the remaining `751` chunks across `16` batches, and reports `remaining_chunks_count=0`.
  - Any permanent or exhausted batch failure halts execution immediately before later batches run.
- `dry_run()` remains unchanged and performs zero external I/O.

---

## 5. CLI Controls & Usage Examples

Updated [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py) with mutually exclusive modes (`--dry-run`, `--create-collection-only`, `--execute`) plus `--chroma-host`, `--chroma-port`, and `--max-batches` (valid only with `--execute`).

> [!IMPORTANT]
> Both `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and `CLI_LIVE_CLIENT_WIRING_ENABLED = False` remain **locked**. Live commands below are illustrative CLI interfaces for future post-approval gates and currently return exit code `2`.

- **Offline Pre-Flight Dry Run (Executable Now — Exit `0`, Zero External I/O):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/index_constitution_v2.py
  ```
- **Gate 4 Collection-Creation-Only (Locked — Refuses Exit `2` Until Explicit Rollout):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/index_constitution_v2.py --create-collection-only
  ```
- **Gate 5 First 50-Chunk Canary (Locked — Refuses Exit `2` Until Explicit Rollout):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/index_constitution_v2.py --execute --max-batches 1
  ```
- **Gate 6 Remaining Batches Resume (Locked — Refuses Exit `2` Until Explicit Rollout):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/index_constitution_v2.py --execute
  ```

---

## 6. Test Coverage & Verification Results

### Added Offline Unit & CLI Tests (`test_v2_vector_indexer.py`: `test_17`–`test_29`)
- **Adapter (`test_17`–`test_21`):** Default `127.0.0.1:8002` & custom host/port, `embedding_function=None` on `create_collection` and `get_collection`, v1 case-insensitive & invalid name rejection prior to client I/O, provenance/metric/`configuration_json`/post-create drop checks, `ChromaCollectionNotFoundError` & `ChromaConnectionError` mapping, and zero import-time / `__init__`-time `chromadb.HttpClient` calls.
- **Collection-Only (`test_22`–`test_24`):** Exact `nyayaai_constitution_v2` target enforcement, all 7 provenance fields + `hnsw:space` + fresh server metadata check, zero document insertions & zero embedding calls, compatible existing collection passthrough, incompatible existing collection rejection, v1 protection, and internal lock enforcement.
- **Canary (`test_25`–`test_28`):** `max_batches=1` (`50` chunks) & `max_batches=2` (`100` chunks), rejection of `0`/negative/`bool`/non-int values, `801`-chunk canary (`50` indexed, `751` remaining) + idempotent resume (`50` skipped, `751` indexed, `16` batches, `0` remaining), duplicate ID pre-write rejection, and failure stopping subsequent batches.
- **CLI (`test_29`):** Subprocess internal-lock non-bypassability (`PHASE_2B_LIVE_EXECUTION_ENABLED=False`), all invalid flag combinations returning exit code `2`, injected-mock separation between `--create-collection-only` and `--execute --max-batches 1`, and lazy factory wiring test under monkeypatched `CLI_LIVE_CLIENT_WIRING_ENABLED=True`.

### Full Offline Regression Run (`pytest --noconftest ... -v`)
Executed strictly offline using mocks/fakes (`100 passed` in `81.33s`, `0` failed, `0` skipped):
- `tests/test_v2_vector_indexer.py`: `62 passed` (`37` existing + `25` new parametrized/unit tests)
- `tests/test_constitution_chunker_v2.py`: `19 passed`
- `tests/test_audit_constitution.py`: `11 passed`
- `tests/test_retrieval_evaluation_v2.py`: `8 passed`

### Dry-Run CLI Output Verification
Ran `.\.venv\Scripts\python.exe scripts/index_constitution_v2.py` cleanly offline (exit `0`):
- `phase_2b_live_execution_enabled`: `false`
- `cli_live_client_wiring_enabled`: `false`
- `input_chunk_count`: `801`
- `source_derived_chunk_count`: `800`
- `synthetic_chunk_count`: `1`
- `estimated_batch_count`: `17` (`batch_size=50`)
- `scalar_metadata_valid`: `true`
- `validation_errors`: `[]`

---

## 7. Safety Validation & Remaining Limitations

- **Safety Locks & Hygiene Verified:**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and `CLI_LIVE_CLIENT_WIRING_ENABLED = False`.
  - `801`-chunk corpus (`chunks.jsonl`, `chunk_stats.json`), historical Phase 2A evaluation artifacts, `.env`, Docker files, and `vector_retriever.py` were not modified during Phase 2C.6.
  - `git diff --check -- backend/` exited `0` (`trailing_ws_lines: []`, `ends_with_blank: False` across all modified/added Python files).
- **Remaining Limitations:**
  - **H-2 (Environment):** Local ChromaDB (`127.0.0.1:8002`) was not running during preflight/implementation; live Gate C read-only check still awaits user starting Docker/ChromaDB.
  - **M-1 (Account/Quota):** Gemini account tier, live RPM/TPM/RPD quotas, official pricing, and exact Gemini token count for Schedule I (`1,596` BGE-M3 proxy tokens) still require user confirmation in Google AI Studio / Cloud Console before live gates.
  - **L-2 (Concurrency):** `_ProcessFileLock` remains local-host file-based (single machine).

---

## 8. Files Changed

| File | Action | Purpose |
|---|---|---|
| [chroma_v2_adapter.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py) | Created | Isolated `ChromaV2ClientAdapter` enforcing `embedding_function=None`, v1 protection, and provenance checks |
| [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py) | Updated | Added `V2CollectionCreationResult`, `create_v2_collection_only()`, `max_batches` canary cap, and `remaining_chunks_count` |
| [\_\_init\_\_.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/__init__.py) | Updated | Exported adapter classes, constants, and `V2CollectionCreationResult` |
| [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py) | Updated | Added `--create-collection-only`, `--max-batches`, `--chroma-host`, `--chroma-port`, and strict gate validation |
| [test_v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_v2_vector_indexer.py) | Updated | Added 25 offline unit/CLI tests (`test_17`–`test_29`) covering adapter, collection-only, canary, and CLI controls |
| [phase2c_6_adapter_canary_implementation.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_6_adapter_canary_implementation.md) | Created | Phase 2C.6 implementation & offline verification report |

---

## 9. Confirmation of Zero External I/O

Confirmed strictly offline execution throughout Phase 2C.6:
- Zero Gemini API calls or `count_tokens` calls.
- Zero embedding generation requests.
- Zero live ChromaDB connections, collection creations, document writes, or deletions.
- Zero Docker commands run and zero `.env` or v1 corpus edits.
- Zero Git staging, commits, pushes, resets, or clean operations.
- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and `CLI_LIVE_CLIENT_WIRING_ENABLED = False` preserved.

---

`READY FOR PHASE 2C.7 INDEPENDENT CODE REVIEW`
