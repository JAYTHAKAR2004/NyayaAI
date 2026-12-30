# M2-05 Infrastructure, ChromaDB & Gemini Capacity Report (Updated M2-05.2)

## 1. Docker & Isolated Compose Stack
- Config: [docker-compose.m205.yml](../infrastructure/m205-verify/docker-compose.m205.yml) + [.env.example](../infrastructure/m205-verify/.env.example) (`COMPOSE_CONFIG_EXIT=0`).
- **Status:** Docker Desktop running (`DockerServer=29.10.2`); `nyayaai-m205-postgres` (`127.0.0.1:15435`) and `nyayaai-m205-redis` (`127.0.0.1:16379`) healthy.
- **Redis live test (`NYAYA_TEST_REDIS_URL=redis://127.0.0.1:16379/0`):** **PASS** (`5 passed, 3 warnings in 5.03s`; 3 `InsecureKeyLengthWarning` for 29-byte test HMAC key).

## 2. ChromaDB GHCR Pull Failure Investigation (Pinned Image Unchanged)
- **Pinned image (kept untouched in `docker-compose.m205.yml` and `backend/docker-compose.chroma.yml`):**
  `ghcr.io/chroma-core/chroma@sha256:1e0b73a187a28757c572acba508c46f48c9e8b0acaf5c20e6d95cdedce1acdf6`
- **Observed failure (M2-05.2 direct probe):**
  - `ghcr.io/v2/` itself responds (`HTTP/1.1 405 Method Not Allowed`).
  - Blob fetch redirects to `https://pkg-containers.githubusercontent.com/ghcr1/blobs/sha256:a221f3391b5eabc5b0b293b65958a28f10d7015be67e4d8cc33a5e4e60e6f3ca?...` (`185.199.111.154:443`).
  - Both `docker pull` (`EOF`) and `docker manifest inspect` (`wsarecv: An existing connection was forcibly closed by the remote host`) fail on that CDN blob path (`PULL_EXIT=1`).
- **Alternative registry check (read-only manifest inspect; NOT substituted):**
  - `registry-1.docker.io/v2/` responds cleanly (`HTTP/1.1 401 Unauthorized` Bearer challenge).
  - `docker manifest inspect -v chromadb/chroma:1.0.0` succeeds and returns `linux/amd64` digest `sha256:19dd87334f64383b2d386cd4216b5331044642f62688e8397c12da4e38bec990` (compressed main layers: `28.2 MB` + `107.7 MB`).
  - **Compatibility caution:** The Docker Hub digest (`19dd8733...`) differs from the pinned GHCR digest (`1e0b73a1...`). Per policy, no Compose file was modified; switching requires owner approval plus heartbeat, schema, and `chromadb==1.5.9` client compatibility verification.
- **Local ChromaDB `1.5.9` HTTP verification (`chroma.exe`, separate from Docker):** **PASS** (prior M2-05 / M2-05.1): heartbeat, CRUD, dimension-mismatch rejection, restart persistence, unavailable error handling (`port 18099`), and 4-chunk live Gemini `3072`-dim hybrid RRF proof.
- **Current Docker volume state:** `docker volume ls --filter name=chroma` returned **empty** on the active Docker engine. Historical cold backup archive [nyayaai_chroma_actual_data_20261207.tar.gz](../backend/backups/chroma/nyayaai_chroma_actual_data_20261207.tar.gz) (`11,985,919` bytes) remains on disk separately.

## 3. Gemini `gemini-embedding-001` Live Connectivity (**PASS**)
- `PROVIDER=gemini`, `MODEL=gemini-embedding-001`, `EXPECTED_V2_DIM=3072` (`DIM_MATCH=True`, matches `DEFAULT_V2_DIMENSION=3072`).
- Single query: finite `float`, `L2 norm = 1.0`. Batch (3 multilingual texts): `[3072, 3072, 3072]`, finite `float`.
- Cross-lingual cosine sanity (EN Art 21 query): EN Art 21=`0.7882`, HI Art 21=`0.7256`, GU Art 32=`0.6414` *(sanity only, NOT full-corpus accuracy)*.
- Invalid credential test: `GoogleGenerativeAIError`, `LEAKED_KEY=False`.

## 4. Gemini Full-Corpus Indexing Capacity & Cost Report (**No Full Indexing Executed**)

### 4.1 Verified Pricing & Model Limits (Google Gemini API)
- **Model:** `gemini-embedding-001` (output dimension `3,072`, matches `DEFAULT_V2_DIMENSION=3072`).
- **Paid Tier pricing:** **`$0.15` per 1M input tokens** (verified from Google Gemini API pricing; Free Tier also exists with lower rate limits).
- **Per-input token limit:** **`2,048` tokens** per text input.
- **Online RPM/TPM limits:** Account/tier-specific in Google AI Studio (not programmatically readable locally without `gcloud`/billing access; see [phase2c_17_gate6_full_indexing.md](../backend/reports/phase2c/phase2c_17_gate6_full_indexing.md)). Batch API (async JSONL) supports up to `1,000,000` rows / `1 GB` per job if later needed.

### 4.2 Measured Repository Corpus Statistics (Directly Measured)

| Corpus | Status | Source File (Bytes) | Chunk File (Bytes) | Chunks (Unique IDs) | Total Chars | Total Words | Avg / Min / Max Chars | Synthetic Chunks |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Constitution of India v2 | `indexed_bm25` | `constitution.pdf` (`3,389,876`) | `chunks.jsonl` (`2,436,143`) | `801` (`801` unique) | `690,697` | `115,627` | `862.29` / `64` / `6,276` | `1` (Art `238`) |
| BNS 2023 (Act 45 of 2023) | `indexed_bm25` | `bns_2023_official_gazette_original.pdf` (`1,382,923`) | `bns_chunks.jsonl` (`756,609`) | `450` (`450` unique) | `369,976` | `64,482` | `822.17` / `101` / `4,181` | `0` |
| **Combined Active Total** | `indexed_bm25` | `4,772,799` B | `3,192,752` B | **`1,251`** | **`1,060,673`** | **`180,109`** | — | `1` |
| IPC 1860 (Act 45 of 1860) | `source_missing` | Not available | — | `0` | `0` | `0` | — | — |
| BNSS 2023 | Deferred | `BNSS PDF` (`2,033,181`) | Unchunked | Excluded | — | — | — | — |

- `constitution_v2` `chunks.jsonl` SHA-256: `2a96f1ca41c060387468f43408e8a9c5c4850f77305c6d11cdf62f0448e34a58`.
- `bns_2023` `bns_chunks.jsonl` SHA-256: `523a4040a133a2ccb599c2d52e8c7a28b4cdbdcb575383ddbb821def18de628c` (manifest).
- **Historical canary note:** [phase2c_17_gate6_full_indexing.md](../backend/reports/phase2c/phase2c_17_gate6_full_indexing.md) recorded `50` Constitution v2 chunks (`33,316` chars) previously indexed into the backed-up `nyayaai_chroma_data` archive (`751` chunks / `657,381` chars remaining relative to that archive). Because no `nyayaai_chroma_data` volume is currently mounted on this Docker engine, both fresh-full and post-backup-remaining estimates are listed below.

### 4.3 Estimated Tokens, API Volume, Cost, Duration & Storage (Estimates — Not Measured Billing)
Token ranges use three explicit heuristics: **Low** (`words × 1.35`), **Mid** (`chars ÷ 4`), **High** (`chars ÷ 3` conservative legal-punctuation bound). API batching reflects `V2VectorIndexer` defaults (`batch_size=50`, `pace_seconds=32.0`).

| Scope | Chunks | Est. Tokens (Low / Mid / High) | Est. Cost USD @ `$0.15/1M` | Batches (`@50`) | Pacing Wait (excl. API latency) | Raw `float32` Vectors (`3072`-d) | Est. Chroma Disk (`2×–3×` HNSW/SQLite) |
| :--- | ---: | :--- | :--- | ---: | ---: | ---: | ---: |
| Constitution v2 (full fresh) | `801` | `156,096` / `172,674` / `230,232` | `$0.0234` / `$0.0259` / `$0.0345` | `17` | `512 s` (`8.53 min`) | `9.39 MiB` | `18.77–28.16 MiB` |
| Constitution v2 (remaining post-backup) | `751` | `148,568` / `164,345` / `219,127` | `$0.0223` / `$0.0247` / `$0.0329` | `16` | `480 s` (`8.00 min`) | `8.80 MiB` | `17.60–26.40 MiB` |
| BNS 2023 (full fresh) | `450` | `87,051` / `92,494` / `123,325` | `$0.0131` / `$0.0139` / `$0.0185` | `9` | `256 s` (`4.27 min`) | `5.27 MiB` | `10.55–15.82 MiB` |
| **Combined (full fresh)** | **`1,251`** | **`243,147` / `265,168` / `353,558`** | **`$0.0365` / `$0.0398` / `$0.0530`** | **`26`** | **`800 s` (`13.33 min`)** | **`14.66 MiB`** | **`29.32–43.98 MiB`** |

- **Actual wall-clock duration estimate:** Add ~`1.5–4 s` per batch for Gemini API round-trips (~`14–15 min` total for `1,251` chunks at default `pace_seconds=32.0`, excluding retries).
- **Single-chunk token-limit warning:** `const_v2_06548f868809b3968e9521e2` is **`6,276` chars** (`~1,569` tokens at `chars ÷ 4`, but **`~2,092` tokens** at `chars ÷ 3` vs the `2,048`-token Gemini limit). Verify exact token count before running full Constitution v2 indexing.
- **Retry & failure handling (verified in [v2_vector_indexer.py](../backend/app/rag/indexing/v2_vector_indexer.py)):**
  - Permanent errors (`400`/`401`/`403`/`404`, invalid key, validation failures): fail immediately, zero retries.
  - Rate limits (`429`, `RESOURCE_EXHAUSTED`) & transient errors (`500`/`502`/`503`/`504`, timeout, connection reset): exponential backoff (`max_retries=5`, `base_backoff_seconds=2.0`, `max_backoff_seconds=60.0`), honoring server `retry in Xs` hints.
  - Idempotent batching: `_filter_existing_batch()` queries existing IDs before every embed/write call, so interrupted runs resume without re-embedding persisted chunks.
  - Single-writer guard: atomic `O_CREAT | O_EXCL` `_ProcessFileLock` prevents concurrent writers.
  - Triple live-execution lock currently **OFF** (`PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`, `NYAYAAI_ENABLE_V2_INDEXING`).
- **Versioned collection migration strategy:**
  1. Never mutate protected `nyayaai_legal_documents` (v1).
  2. Write new model/corpus generations to a new versioned collection (e.g., `nyayaai_constitution_v2`, separate `nyayaai_bns_v1` / versioned key in `retrieval_index_versions`) with all 7 provenance fields (`embedding_provider`, `embedding_model`, `embedding_dimension`, `corpus_version`, `chunker_version`, `source`, `distance_metric`) + `hnsw:space` + `embedding_function=None`.
  3. Reconcile BM25 vs ChromaDB versions via `LegalCorpusRegistry.reconcile_index_versions()` before promotion.
  4. Flip active alias/config and `retrieval_index_versions.status='active'` only after canary verification, count/dimension checks, and rollback snapshot backup.
  5. Keep prior collection read-only for fast rollback until sign-off.
