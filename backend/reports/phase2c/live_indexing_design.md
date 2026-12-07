# NyayaAI Phase 2C — Live Indexing Technical Design & Safety Architecture

- **Document Type:** Design-Only Specification (No Live Execution Performed)
- **Branch:** `feature/constitution-audit-v2`
- **Target Collection:** `nyayaai_constitution_v2`
- **Protected Legacy Collection:** `nyayaai_legal_documents` (MUST remain read-only / unmodified)
- **Internal Execution Lock Status:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (Locked)
- **Source Corpus:** [chunks.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunks.jsonl) (`801` chunks: `800` source-derived + `1` synthetic Article `238` record)

---

## 1. Executive Summary & Architectural Baseline

This document defines the live-execution architecture, ChromaDB `1.5.9` client wrapper, rate-limit/quota budgeting, failure recovery protocol, and post-indexing integrity checks required before indexing Constitution Chunker v2 into `nyayaai_constitution_v2`.

### Inspected Code & Data Baseline
- **V2 Indexer Engine ([v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py)):** Enforces target validation (`validate_target_collection_name`), immutable `target_collection` and `provenance` properties, 7-field + `hnsw:space` + `configuration_json` provenance verification (`validate_collection_provenance`), fresh server-side `get_collection()` refreshes (`_refresh_and_validate_collection`), pre-write real/finite/dimension vector checks (`validate_embedding_vectors`), atomic lockfile concurrency guard (`_ProcessFileLock`), bounded retry/backoff/pacing (`_embed_batch_with_retry`), and three live-execution gates (`assert_live_execution_authorized`).
- **Embedding Service ([embedding_service.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py)):** Already satisfies `EmbeddingProviderProtocol` (`provider = "gemini"`, `model_name = "gemini-embedding-001"`, `embed_documents(texts)`), reading `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL_NAME`, and `GOOGLE_API_KEY` from `.env`. Requires zero modifications for Phase 2C.
- **Legacy Vector Retriever ([vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py)):** Hardcodes `collection_name="nyayaai_legal_documents"`, stores no provenance metadata, and must **never** be imported or invoked by v2 indexing.
- **Chunk Corpus ([chunk_stats.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunk_stats.json) & `chunks.jsonl`):**
  - `801` total chunks (`1` Preamble, `666` Articles covering `505/505` audited Articles, `114` Schedule chunks across Schedules I–XII, `19` Appendix chunks across Appendices I–III [`Appendix I: 16`, `II: 2`, `III: 1`], `1` synthetic Article `238` explanatory record).
  - Measured character & word counts across all `801` chunks: `690,697` total characters (`min=64`, `avg=862.3`, `max=6,276` chars) and `115,627` total words.

---

## 2. Live Execution Architecture & Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor Operator as "Operator / Reviewer"
    participant CLI as "index_constitution_v2.py"
    participant Gate as "Live Execution Gates"
    participant Lock as "_ProcessFileLock (OS Temp)"
    participant Indexer as "V2VectorIndexer"
    participant Chroma as "ChromaV2ClientAdapter (127.0.0.1:8002)"
    participant Gemini as "EmbeddingService (gemini-embedding-001)"

    Operator->>CLI: "Gate 1-3 Approved: Run --dry-run pre-flight"
    CLI->>Indexer: "dry_run(chunks.jsonl)"
    Indexer-->>Operator: "801 chunks, 0 dupes, 17 batches, 0 I/O"

    Operator->>CLI: "Gate 4-5 Approved: --execute --max-batches 1 (Canary)"
    CLI->>Gate: "Check PHASE_2B_LIVE_EXECUTION_ENABLED + os.environ + --execute"
    Gate-->>CLI: "Authorized"
    CLI->>Lock: "Acquire atomic O_CREAT|O_EXCL lockfile"
    CLI->>Chroma: "list_collections() / get_collection(embedding_function=None)"
    alt Collection does not exist
        Indexer->>Chroma: "create_collection('nyayaai_constitution_v2', meta+hnsw:space, ef=None)"
        Indexer->>Chroma: "Fresh get_collection('nyayaai_constitution_v2', ef=None)"
        Indexer->>Indexer: "Verify 7 fields + hnsw:space + configuration_json"
    else Existing v2 collection (Resume)
        Indexer->>Chroma: "Fresh get_collection('nyayaai_constitution_v2', ef=None)"
        Indexer->>Indexer: "Verify provenance + 3072 sample vector dim (NumPy-safe)"
    end

    loop Per Batch (Batch 1 Canary, then Batches 2-17 upon Gate 6 Approval)
        Indexer->>Chroma: "Fresh get_collection() + verify handle & provenance"
        Indexer->>Chroma: "get(ids=batch_ids, include=[]) -> skip existing IDs"
        Indexer->>Gemini: "embed_documents(batch_texts) with bounded retry"
        Gemini-->>Indexer: "list[list[float]]"
        Indexer->>Indexer: "Validate count, 3072 dims, non-bool Real, finite"
        Indexer->>Chroma: "Fresh get_collection() + collection.add(...)"
        Indexer->>Indexer: "Sleep pace_seconds=32 before next batch"
    end

    Indexer->>Chroma: "Final fresh get_collection() + validate persisted metadata"
    Lock-->>CLI: "Release descriptor & unlink lockfile"
    CLI-->>Operator: "V2IndexResult + Gate 7 Post-Run Integrity Checks"
```

---

## 3. Live Embedding Configuration, Quota & Cost Estimates

> [!NOTE]
> Token counts, wall-clock duration, quota headroom, and billing figures below are **ESTIMATES** derived from offline measurements of `chunks.jsonl`. Offline `BAAI/bge-m3` SentencePiece counts are **proxy estimates only — NOT exact Gemini token counts**, because Gemini uses a separate proprietary server-side tokenizer. Actual API pricing, rate limits, and token counts must be confirmed against the operator's active Google AI / Gemini billing tier during Approval Gate 2.

| Parameter | Planned Live Value | Basis / Verification |
|---|---|---|
| Embedding Provider | `gemini` | Verified in `.env` (`EMBEDDING_PROVIDER=gemini`) and `EmbeddingService` |
| Embedding Model | `gemini-embedding-001` | Verified in `.env` (`EMBEDDING_MODEL_NAME=gemini-embedding-001`) |
| Expected Vector Dimension | `3072` | Matches Gemini `gemini-embedding-001` default & `DEFAULT_V2_DIMENSION` |
| Input Chunk Count | `801` (`800` source-derived + `1` synthetic) | Measured from `reports/constitution_chunks_v2/chunks.jsonl` & `chunk_stats.json` |
| Batch Size | `50` | Configured default in `V2VectorIndexer` & `VectorRetriever` |
| Planned API Batch Calls | `17` (`16 × 50` + `1 × 1` chunks) | `ceil(801 / 50) = 17` HTTP batch embedding requests |
| Inter-Batch Pacing | `32.0s` between batches | `16` gaps × `32s` = `512s` (`8.53` min) pacing; **~9–10.5 min** total runtime incl. network |
| Retry / Backoff Policy | `max_retries=5`, `base_backoff=2.0s`, `max_backoff=60.0s` | Honors `retry in Xs` up to `60s`; bounded exponential backoff on `429`/`500`/`502`/`503`/`504`/timeouts |

### Estimated Token Volume & API Cost (ESTIMATES)
- **Measured Corpus Size:** `690,697` characters / `115,627` words (`avg = 862.3` chars/chunk).
- **Offline Subword Tokenizer Proxy Total (`BAAI/bge-m3` `tokenizer.json`, `250,002` vocab, `local_files_only`):** **`165,120` proxy tokens** (`avg = 206.1` proxy tokens/chunk; **proxy estimate, NOT exact Gemini token counts**). Allowing for tokenizer variance vs. Gemini's proprietary server-side tokenizer, plan for **`~165,120–190,000` estimated Gemini tokens** (`~10,300–12,000` estimated tokens per 50-chunk batch).
- **Estimated API Cost (verify live Google AI pricing before Gate 2):**
  - **Free Tier (`gemini-embedding-001`):** `\$0.00` estimated (subject to Google AI Free Tier RPM/TPM/RPD quotas; `17` requests spread across `~9–10.5` minutes equates to `~1.6–1.9 RPM`, well below typical Free Tier RPM caps).
  - **Paid Tier (illustrative online rate ~`\$0.15` per 1M input tokens):** `~\$0.025–\$0.030` estimated (`< \$0.10` even with moderate transient retries).
- **Oversized-Chunk Status (Resolved in Phase 2C.2 & Audited in Phase 2C.3):** The former oversized Appendix I parent (`const_v2_0d042a88bafa3438bd05eed7`) was replaced via legal-aware splitting into 4 child chunks (`<= 1,052` BGE-M3 proxy tokens each). Across all `801` chunks, **`0` chunks** exceed `1,800` or `2,048` BGE-M3 proxy tokens; the maximum chunk is Schedule I (`const_v2_06548f868809b3968e9521e2`) at **`1,596` BGE-M3 proxy tokens**. See **Section 3A** below.

---

## 3A. Phase 2C.1 / 2C.2 — Offline Proxy Token Preflight & Resolved Appendix I Split

### 1. Exact Gemini API / SDK Path & Official Limits
- `EmbeddingService.embed_documents()` ([embedding_service.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py#L74-L79)) invokes `langchain-google-genai==4.5.4` `GoogleGenerativeAIEmbeddings.embed_documents()`, which calls `google-genai==3.7.0` `Client.models.embed_content(model=self.model, contents=[...], config=config)` in **Gemini Developer API mode** (`GOOGLE_API_KEY`).
- Official `gemini-embedding-001` input limit: **`2,048` tokens per individual input string**.
- **Silent Truncation & `auto_truncate` Finding:**
  - Google's embedding service silently truncates inputs exceeding `2,048` tokens by default unless `autoTruncate=false` is enforced on supported Enterprise/Vertex endpoints.
  - Although `google.genai.types.EmbedContentConfig` exposes an `auto_truncate` field:
    1. `GoogleGenerativeAIEmbeddings._build_config()` only passes `task_type`, `title`, and `output_dimensionality` (it never exposes `auto_truncate`).
    2. Static inspection of `google-genai==3.7.0` (`google.genai.models`, lines 776–780) shows passing `auto_truncate` in Gemini Developer API mode raises `ValueError: auto_truncate parameter is only supported in Gemini Enterprise Agent Platform mode, not in Gemini Developer API mode.`
  - **Mandatory Mitigation:** Automatic truncation **cannot** be turned off server-side via the Gemini Developer API. Therefore, Phase 2C live indexing enforces a **client-side `< 2,048` token safety margin** (`<= 1,800` BGE-M3 proxy tokens to absorb tokenizer variance) prior to `embed_documents()`. (If ever run against Vertex AI / Enterprise Agent Platform mode, explicitly pass `auto_truncate=False` as well.)

### 2. Offline BGE-M3 Proxy Token Results Across All `801` Chunks
Measured offline using the cached SentencePiece BPE tokenizer (`BAAI/bge-m3` `tokenizer.json`, loaded strictly locally with zero network/API calls). **Disclaimer:** These BGE-M3 subword measurements are **proxy estimates only, NOT exact Gemini token counts**, because `google-genai==3.7.0` does not bundle a local offline `gemini-embedding-001` tokenizer:

| Metric / Threshold | Result | Details |
|---|---|---|
| Total Chunks Measured | `801` | `666` Article chunks (`505/505` Articles), `114` Schedule, `19` Appendix (`I: 16`, `II: 2`, `III: 1`), `1` Preamble, `1` Synthetic |
| Total Offline BGE-M3 Proxy Tokens | `165,120` | `avg = 206.1` proxy tokens/chunk (`690,697` chars; `115,627` words) — **proxy estimate, NOT exact Gemini token count** |
| **Maximum Chunk Proxy Token Count** | **`1,596` proxy tokens** | Schedule I `I. THE STATES` (`const_v2_06548f868809b3968e9521e2`, `6,276` chars, PDF pp. 286–291) |
| Chunks `> 2,048` Offline Proxy Tokens | **`0`** | Cleared in Phase 2C.2 (verified in Phase 2C.3) |
| Chunks `> 1,800` Offline Proxy Tokens | **`0`** | All `801` chunks fall under the `1,800`-proxy-token safety ceiling |
| Chunks `> 1,500` Offline Proxy Tokens | **`1`** | Schedule I `I. THE STATES` (`const_v2_06548f868809b3968e9521e2`, `1,596` proxy tokens) |
| Maximum Article Chunk | `368` proxy tokens | Article `240` (`const_v2_07271a6fc7a187cc5402393e`, `1,394` chars) — all `666` Article chunks are `<= 368` proxy tokens |
| Schedule IV Dot-Leader Chunk | `566` proxy tokens | `const_v2_a957428d0c1d49bdec6c2aa8` (`2,673` chars, pp. 304–306) — safely under `2,048` |

### 3. Completed Legal-Aware Split Resolution (Phase 2C.2 / Audited in Phase 2C.3)
The Phase 2C.2 implementation split `const_v2_0d042a88bafa3438bd05eed7` (Appendix I, `PART III` / `THE THIRD SCHEDULE`, PDF pp. 384–390) cleanly in [schedule_appendix_chunker.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/chunking/v2/schedule_appendix_chunker.py) and regenerated the corpus (`801` total chunks = `800` source-derived + `1` synthetic). Phase 2C.3 independently confirmed the former parent ID is absent from `chunks.jsonl`, all other chunks remain byte-for-byte identical, and the four deterministic children reconstruct the parent body losslessly:

1. **`const_v2_ab8347cdd007e748085682ce`** — `Agreement extracts — 16 May 1974` (`pp. 384–385`, `1,797` chars, **`468` BGE-M3 proxy tokens**).
2. **`const_v2_1b3af71daf3c979e25624932`** — `Protocol extracts — West Bengal` (`pp. 385–387`, `3,132` chars, **`888` BGE-M3 proxy tokens**).
3. **`const_v2_fad39b894b1eadd449695c6e`** — `Protocol extracts — Meghalaya and Assam` (`pp. 387–390`, `3,429` chars, **`1,052` BGE-M3 proxy tokens**).
4. **`const_v2_2940c1456a8abe865a1933e1`** — `Exchangeable enclaves list` (`p. 390`, `536` chars, **`174` BGE-M3 proxy tokens**).

- **Lineage & Metadata Preserved:** All four children carry `unit_type="appendix_section"`, `appendix_number="I"`, `appendix_title`, `is_synthetic=False`, `parent_chunk_id="const_v2_0d042a88bafa3438bd05eed7"`, `sub_chunk_index` (`0`–`3`), `sub_chunk_total=4`, monotonic non-overlapping source spans/page ranges, and deterministic `const_v2_...` IDs.
- **Maintainability Assessment (L-3):** Explicit targeting via `OVERSIZED_APPENDIX_I_PARENT_ID = "const_v2_0d042a88bafa3438bd05eed7"` is intentionally retained for Chunker `v2.0` to avoid risking unintended splits on Schedule I (`1,596` proxy tokens) or other boundary-sensitive chunks.

---

## 3B. Retrieval Evaluation Reconciliation (Historical Phase 2A Baseline vs. 801-Chunk Corpus)

- **Historical Phase 2A Saved Artifacts (Preserved Unmodified):** The original Phase 2A benchmark artifacts — [eval_results_detailed.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/retrieval_eval_v1_vs_v2/eval_results_detailed.json), `eval_summary.json`, `comparison_report.md`, `q59_relevance_baseline.json`, and `constitution_eval_v1.json` — are intentionally **preserved verbatim** as the historical `798`-chunk Phase 2A baseline prior to the Phase 2C.2 Appendix I split. Relevance judgments and query definitions are untouched.
- **Independent `801`-Chunk In-Memory BM25 Evaluation (Phase 2C.3):** Running the same evaluation queries in-memory against the updated `801`-chunk corpus yielded identical aggregate accuracy with two benign lower-rank BM25 shifts caused by minor IDF adjustments across the `3` net added Appendix I chunks:
  - **Slice A v2 MRR:** `0.893162` (unchanged)
  - **Slice B v2 MRR:** `0.8500` (unchanged)
  - **Slice C synthetic result:** `1.0` (unchanged)
  - **Lower-rank BM25 changes:** `Q052` showed lower-rank ties across ranks `3–6`, and `Q057` shifted from rank `5` to rank `6`; top-level / aggregate MRR metrics remained unchanged.

---

## 4. ChromaDB `1.5.9` Live Client Design (`ChromaV2ClientAdapter`)

Because ChromaDB `1.5.9`'s `Client.create_collection()` and `Client.get_collection()` default to `embedding_function=DefaultEmbeddingFunction()` (which registers a `"default"` embedding function inside `configuration_json` and rejects mismatches), the future live CLI wrapper must provide a thin `ChromaV2ClientAdapter` implementing `ChromaClientProtocol`:

| Setting / Method | Required Live Specification |
|---|---|
| ChromaDB Version | `1.5.9` (Docker container `nyayaai-chromadb`, persistent volume `nyayaai_chroma_data`) |
| Endpoint Configuration | `chromadb.HttpClient(host=host, port=port)` defaulting to `host="127.0.0.1"`, `port=8002` (parameterizable via `CHROMA_HOST` / `CHROMA_PORT` / CLI flags) |
| `list_collections()` | Calls `client.list_collections()` cleanly (read-only lookup of collection names) |
| `create_collection(name, metadata)` | Calls `validate_target_collection_name(name)` first, then `client.create_collection(name=name, metadata=metadata, embedding_function=None)` |
| `get_collection(name)` | Calls `client.get_collection(name=name, embedding_function=None)` so server metadata & `configuration_json` are fetched fresh without loading or attaching `DefaultEmbeddingFunction()` |
| Target Collection | `nyayaai_constitution_v2` |
| Protected v1 Collection | `nyayaai_legal_documents` (`800` vectors, `3072` dims, `metadata=null`, original model `UNKNOWN`) — **forbidden** from all v2 write/create/update paths |

### Mandatory Collection Provenance & HNSW Contract (8 Keys + `configuration_json`)
On creation, `V2EmbeddingProvenance().to_collection_metadata()` persists:
1. `embedding_provider`: `"gemini"`
2. `embedding_model`: `"gemini-embedding-001"`
3. `embedding_dimension`: `3072`
4. `corpus_version`: `"Constitution v2"`
5. `chunker_version`: `"v2"`
6. `source`: `"constitution.pdf"`
7. `distance_metric`: `"l2"`
8. `hnsw:space`: `"l2"` (also cross-checked against `collection.configuration_json["hnsw"]["space"]` when ChromaDB `1.5.9` populates it)

Every `create_collection()` call is immediately followed by `_refresh_and_validate_collection()` (`get_collection(name, embedding_function=None)`), and every batch executes two fresh server-side metadata/name refreshes (immediately before `embed_documents` and immediately before `collection.add`).

---

## 5. Safety Boundaries

1. **Multi-Layer Execution Lock (All Required Simultaneously):**
   - Internal library lock: `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48)).
   - Secondary CLI wiring lock: `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57); refuses un-injected `--create-collection-only` / `--execute` with exit code `2` and zero fallback to dry-run).
   - Process environment opt-in: `os.environ["NYAYAAI_ENABLE_V2_INDEXING"] == "true"`.
   - Explicit CLI mode flag (`--create-collection-only` or `--execute`, with optional `--max-batches` capped at `MAX_CANARY_BATCHES = 50`).
2. **Strict Target & v1 Isolation:** `ChromaV2ClientAdapter`, `create_v2_collection_only()`, and CLI `--create-collection-only` / `--execute` enforce exact target `nyayaai_constitution_v2`; `validate_target_collection_name()` rejects `nyayaai_legal_documents` regardless of case or whitespace before any client call, and `_assert_collection_handle_and_provenance()` verifies exact handle names on every handle returned by ChromaDB.
3. **Immutable Run Configuration:** `V2VectorIndexer.target_collection` and `V2VectorIndexer.provenance` are read-only properties validated at construction (`V2EmbeddingProvenance.__post_init__`).
4. **Zero Fallback Between Legacy & v2:** Neither `VectorRetriever` nor v1 vectors (`nyayaai_legal_documents`) are ever queried, reused, appended to, or imported.

---

## 6. Safety, Failure & Recovery Matrix

### Action Classification
- **Auto-Retryable (Safe to Retry `embed_documents`):** Rate limits (`429`, `RESOURCE_EXHAUSTED`, `"rate limit"`, `"too many requests"`) and transient transport errors (`500`, `502`, `503`, `504`, `TimeoutError`, `ConnectionError`, `"remoteprotocolerror"`, `"incomplete chunked read"`). Retries NEVER wrap `collection.add()`, preventing duplicate writes.
- **Stop Immediately (Do Not Retry — Operator Intervention Required):** Auth/config errors (`400`, `401`, `403`, `404`, `invalid_api_key`, `permission_denied`, `unauthenticated`, `invalid argument`), retry exhaustion, invalid/non-finite vectors (`EmbeddingValidationError`), malformed/duplicate chunks (`ChunkValidationError`), missing/drifted provenance or HNSW config (`ProvenanceValidationError`), v1 or wrong handle mismatch (`UnsafeTargetCollectionError`), and active process lockfile (`ConcurrentIndexingError`).

| Failure Mode | Detection Point | System Behavior | Operator Recovery Procedure |
|---|---|---|---|
| **Pre-flight validation failure** (bad chunks, duplicates, NaN metadata, bad provenance) | `dry_run()` / pre-lock `index_chunks()` | Exits before creating collection or calling Gemini/ChromaDB | Inspect `validation_errors`, fix input/config, re-run `dry_run()` |
| **HTTP `429` Rate Limit / Quota** | `_embed_batch_with_retry()` | Bounded backoff (`max(2^(n-1)*base, retry_in_s)` clamped to `60s`) up to `max_retries=5` | Wait for backoff; if exhausted, stop & resume after quota window resets (`_filter_existing_batch` skips completed batches) |
| **Transient `500`/`502`/`503`/`504` / Network Reset** | `_embed_batch_with_retry()` | Bounded exponential backoff (`2s, 4s, 8s, 16s`) | If exhausted, verify Gemini & network health, then re-run; partial batches remain intact |
| **ChromaDB `add()` failure after `embed_documents()`** | Batch write step (`collection.add`) | Raises immediately, releases `_ProcessFileLock`; earlier batches stay committed | Check `nyayaai-chromadb` health/disk, then re-run; failed batch IDs are re-embedded on resume, earlier batches skipped |
| **Permanent `400`/`401`/`403`/`404` / Bad Key** | `_classify_embedding_error()` | Stops immediately on attempt 1 (zero retries), releases lockfile | Fix `.env` `GOOGLE_API_KEY` / payload limit issue (e.g., oversized chunk > 2048 tokens) before resuming |
| **Invalid Vectors (`NaN`/`Inf`/wrong dim)** | `validate_embedding_vectors()` | Rejects before `collection.add()`; zero corrupted vectors stored | Inspect model output/API change; do NOT force write |
| **Interrupted Run (`Ctrl+C` / `SIGINT`)** | Python exception unwinding | `__exit__` closes fd & unlinks lockfile cleanly while preserving exception | Simply re-run with identical provenance; `_filter_existing_batch` resumes cleanly without re-embedding existing IDs |
| **Process Lock Stuck After `SIGKILL`** | Next run hits `ConcurrentIndexingError` | Blocks concurrent run rather than risking split-brain writes | 1. Verify zero running Python indexer PIDs (`Get-Process` / `ps`). 2. Inspect PID inside `%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`. 3. Delete stale `.lock` file manually. 4. Re-run resume. |
| **Unexpected Collection Metadata / `hnsw:space` Drift** | `_refresh_and_validate_collection()` | Stops immediately before embedding or `collection.add()` | Inspect `nyayaai_constitution_v2` metadata & `configuration_json` read-only; reconcile or recreate isolated v2 collection (never touch v1) |
| **Protected v1 Collection Targeted** | `validate_target_collection_name()` / handle check | Refuses immediately (`UnsafeTargetCollectionError`, exit `2`) | Verify `--target-collection nyayaai_constitution_v2` |

### Operational & Concurrency Limitations (L-3)
- **Single-Host Process Lock Scope:** `_ProcessFileLock` (`%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`) only prevents concurrent indexer processes on the **same local host**. It does not guard against external multi-host writers, direct HTTP scripts, or separate containers connecting to `127.0.0.1:8002`.
- **Embedding-to-Add Concurrency Window:** `_filter_existing_batch()` runs before `_embed_batch_with_retry()`, leaving a window during the Gemini HTTP call where an out-of-band external writer bypassing the local lockfile could mutate `nyayaai_constitution_v2` before `collection.add()`.
- **`SIGKILL` Stale Lockfile & Manual Prerequisites:** An uncatchable kill bypasses `__exit__`; before deleting a stale `.lock` file and resuming, operators must confirm zero running indexer processes (`Get-Process` / `ps`), verify the stored PID is inactive, and inspect `nyayaai_constitution_v2` read-only (count + provenance). Once verified, re-running resumes idempotently via `_filter_existing_batch()`.

---

## 7. Expected Outputs & Post-Indexing Integrity Checks

### Expected `V2IndexResult` (Full `801`-Chunk Completion)
- `target_collection`: `"nyayaai_constitution_v2"`
- `total_input_chunks`: `801`
- `skipped_existing_count`: `0` (on fresh run; equals prior count on resume)
- `indexed_count`: `801` (or `50` on Gate 5 Canary + `751` on Gate 6 Remainder)
- `synthetic_indexed_count`: `1` (the Article `238` explanatory record)
- `batches_executed`: `17`
- `collection_metadata`: Verified fresh server dict containing all 7 provenance fields + `"hnsw:space": "l2"`
- `executed`: `True`

### Read-Only Post-Indexing Integrity Verification Queries
Run via read-only `chromadb.HttpClient(host="127.0.0.1", port=8002)` inspection after Gate 6 completes:
1. `col_v2 = client.get_collection("nyayaai_constitution_v2", embedding_function=None)`:
   - `col_v2.count() == 801`
   - `set(col_v2.get(include=[])["ids"]) == expected_801_ids_from_chunks_jsonl`
   - All `801` stored records have `is_synthetic in {True, False}` with exact counts: `1` record with `is_synthetic == True` (`unit_type == "synthetic_explanatory_record"`, Article `238`) and `800` records with `is_synthetic == False`.
   - Sample `col_v2.get(limit=5, include=["embeddings"])`: `len(emb) == 3072` for all sampled vectors, every float finite (`math.isfinite`).
   - `validate_collection_provenance(col_v2.metadata, expected, existing_vector_dimension=3072, collection_configuration=col_v2.configuration_json)` passes with 0 errors.
2. `col_v1 = client.get_collection("nyayaai_legal_documents", embedding_function=None)`:
   - `col_v1.count() == 800` (byte/count-identical pre- vs. post-run)
   - `col_v1.metadata is None` (unmodified)

---

## 8. Explicit Go / No-Go Criteria for Future Live Execution Approval

- **GO Conditions (ALL required):**
  1. Phase 2C.2 Appendix I split (`const_v2_0d042a88bafa3438bd05eed7` -> 4 legal-aware child chunks, `801` corpus total) is confirmed complete and independently audited in Phase 2C.3 (`0` chunks exceeding `1,800` or `2,048` BGE-M3 proxy tokens; max chunk is Schedule I at `1,596` BGE-M3 proxy tokens — noting BGE-M3 counts are offline proxy estimates, NOT exact Gemini token counts).
  2. Dry-run CLI (`scripts/index_constitution_v2.py`) passes with `validation_errors == []` and zero duplicate chunk IDs.
  3. Live `nyayaai-chromadb` reachable at `127.0.0.1:8002`; read-only check confirms `nyayaai_legal_documents.count() == 800`.
  4. All 7 gates in [live_indexing_approval_checklist.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md) explicitly approved step-by-step (Gate 5 canary verified before Gate 6 remainder).
- **Automatic NO-GO Conditions (ANY stops execution):**
  1. Any corpus regression re-introducing a chunk exceeding the offline safety ceiling (`> 1,800` BGE-M3 proxy tokens) or failing the Phase 2C.3 corpus integrity audit (note: `auto_truncate=False` is unsupported in Gemini Developer API mode).
  2. `nyayaai-chromadb` unreachable or `nyayaai_legal_documents.count() != 800`.
  3. Existing `nyayaai_constitution_v2` has `metadata=None`, missing `hnsw:space`, or conflicting provenance/dimension.
  4. Auth error (`401`/`403`), chunk token-limit `400`, or non-finite/wrong-dimension vectors.
  5. Any uncertainty on quota/billing ceiling before execution.
