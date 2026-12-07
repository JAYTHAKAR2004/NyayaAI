# NyayaAI Phase 2B / 2B.2 — Isolated V2 Embedding & Indexing Design

- **Branch:** `feature/constitution-audit-v2`
- **Target v2 Collection:** `nyayaai_constitution_v2`
- **Protected v1 Collection:** `nyayaai_legal_documents`
- **Status:** Remediated & offline-verified (`PHASE_2B_LIVE_EXECUTION_ENABLED = False`; zero live Gemini calls or ChromaDB writes performed).

---

## 1. Architecture Overview

Phase 2B introduces an isolated vector indexing module in [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py) (exported via [__init__.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/__init__.py)) and wires the CLI dry-run path in [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py).

Key architectural choices:
- **Zero coupling to legacy `VectorRetriever`:** Legacy [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py) hardcodes `collection_name="nyayaai_legal_documents"` and remains completely untouched. `V2VectorIndexer` never imports or delegates to `VectorRetriever`.
- **Dependency injection & immutable settings:** `V2VectorIndexer` injects `embedding_service`, `chroma_client`, `sleep_fn`, and `lock_file`, while exposing `target_collection` and `provenance` as read-only properties so configuration cannot mutate mid-run.
- **No import-time I/O:** Importing `app.rag.indexing` executes zero ChromaDB connections, zero dotenv/API initialization, and zero embedding SDK calls.

---

## 2. v1 / v2 Collection Isolation

1. **Constructor & Target Validation (`validate_target_collection_name`):** Defaults strictly to `nyayaai_constitution_v2`, rejects empty/invalid names, and rejects `nyayaai_legal_documents` case-insensitively (`UnsafeTargetCollectionError`).
2. **No Silent Fallback:** Missing `embedding_service` or `chroma_client` raises `RuntimeError` rather than instantiating `VectorRetriever`.
3. **Fresh Per-Batch Handle & Metadata Refresh (`_refresh_and_validate_collection`):** Calls `chroma_client.get_collection(target)` directly after creation, immediately before each batch's embedding call, immediately before each `collection.add(...)`, and before constructing `V2IndexResult`, avoiding stale cached `Collection.metadata` in ChromaDB `1.5.9`.

---

## 3. Embedding Provenance & v1 Status

- **v1 Historical Provenance (`nyayaai_legal_documents`):**
  - Existing vector count: `800`, dimension: `3072`, collection metadata: `null` (`None`)
  - **Original embedding provider / model:** **UNKNOWN** — current `.env` (`EMBEDDING_PROVIDER=gemini`, `EMBEDDING_MODEL_NAME=gemini-embedding-001`) never proves what generated historical v1 vectors.
- **Validated Provenance Construction (`V2EmbeddingProvenance.__post_init__`):** Validates at construction time (before `dry_run` or any I/O) that all 6 string fields are non-empty, `embedding_dimension` is a positive non-bool integer, and `distance_metric` is one of `l2`, `cosine`, or `ip`.
- **Full 7-Field + Mandatory `hnsw:space` & `configuration_json` Validation (`validate_collection_provenance`):** Validates all 7 fields, requires explicit `hnsw:space` in collection metadata matching `distance_metric`, checks `collection.configuration_json` HNSW `space` when available, and uses explicit `None`/`len(...) > 0` checks for ChromaDB `1.5.9` `numpy.ndarray` sample embeddings.

---

## 4. Collection & Chunk Metadata Schema

When live indexing is later approved and creates `nyayaai_constitution_v2`, it persists:

| Key | Value for v2 |
|---|---|
| `embedding_provider` | `gemini` |
| `embedding_model` | `gemini-embedding-001` |
| `embedding_dimension` | `3072` |
| `corpus_version` | `Constitution v2` |
| `chunker_version` | `v2` |
| `source` | `constitution.pdf` |
| `distance_metric` | `l2` |
| `hnsw:space` | `l2` |

Chunk validation rejects empty chunk lists (`ChunkValidationError` before contacting ChromaDB), duplicate IDs, non-finite float metadata (`NaN`, `±Inf` — accurately setting `dry_run().scalar_metadata_valid = False`), non-scalar metadata, and missing boolean `is_synthetic`.

---

## 5. Pre-Write Vector Validation, Retry/Pacing & Concurrency Protection

- **Vector Validation (`validate_embedding_vectors`):** Uses `numbers.Real` (excluding `bool` and `np.bool_`) for `np.float32`/`np.ndarray` compatibility, converts `OverflowError` into `EmbeddingValidationError`, and rejects empty outputs, wrong dimensions, `NaN`, and `±Inf` prior to writes.
- **Structured Error Classification & Retry (`_classify_embedding_error`, `_embed_batch_with_retry`):** Uses structured HTTP status attributes (`status_code`/`code`/`response.status_code`) and word-boundary regexes so `429`/`503` errors containing unrelated `400`/`401`/`403`/`404` digits in request IDs remain retryable with bounded exponential backoff, while genuine `400`/`401`/`403`/`404` and validation errors never retry.
- **Exception-Safe Concurrency & Resume Protection:**
  - `_ProcessFileLock` closes the descriptor and unlinks the lockfile safely if `os.write()` fails inside `__enter__()`, uses `unlink(missing_ok=True)`, and preserves active exceptions if `__exit__` cleanup fails.
  - `create_collection()` race (`already exists`) recovers via `_refresh_and_validate_collection()`.
  - `_filter_existing_batch()` rechecks existing IDs inside the batch loop right before embedding/writing so partial failures and concurrent writes never duplicate completed batches.

---

## 6. Offline Dry-Run Workflow & CLI Safety

Run offline from `backend/`:

```powershell
.\.venv\Scripts\python.exe scripts/index_constitution_v2.py
```

- Handles missing `--chunks-jsonl` files and malformed JSON with clean exit code `2`.
- `--execute` enforces all 3 gates in `assert_live_execution_authorized()` AND explicitly exits `2` (`refusing to fall back to dry-run`) whenever live client wiring is not implemented.
- Keeps `PHASE_2B_LIVE_EXECUTION_ENABLED = False` locked in source code until explicit approval.
