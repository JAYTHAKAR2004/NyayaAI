# NyayaAI — M2-12 Indexing Preflight & Dry-Run Plan

**Milestone:** M2-12 — Legal Corpus Governance & Expansion Preparation  
**Date:** 2027-01-01  
**Execution Mode:** **`DRY_RUN = True` (Default & Enforced; `authorized = False`)**  
**Zero Gemini calls, zero ChromaDB mutations, zero PostgreSQL writes performed.**

## Dry-Run Manifest Comparison (Heuristic vs Historical Exact Canary-Excluded)

| Parameter | M2-12 Proportional Offline Estimate | Historical M2-05.7 Exact-Excluded Estimate |
| :--- | ---: | ---: |
| Constitution total / canary / remaining | `801` / `50` / **`751`** (`16` batches) | `801` / `50` / **`751`** (`16` batches) |
| BNS 2023 total / canary / remaining | `450` / `50` / **`400`** (`8` batches) | `450` / `50` / **`400`** (`8` batches) |
| Total remaining chunks / batches (`batch_size=50`) | **`1,151`** / **`24`** | **`1,151`** / **`24`** |
| Embedding model / dimension | `gemini-embedding-001` / `3,072` | `gemini-embedding-001` / `3,072` |
| Est. remaining chars / words | `976,450` / `165,727` | `972,546` / `164,926` |
| Est. input tokens (`low / mid / high`) | `223,731` / `244,112` / `325,483` | `222,650` / `243,136` / `324,182` |
| Est. cost USD @ `$0.15 / 1M` *(Estimate ONLY — NOT confirmed billing)* | `$0.0336` / `$0.0366` / `$0.0488` | `$0.0334` / `$0.0365` / `$0.0486` |
| Raw `float32` vector payload | `13.49 MiB` | `13.49 MiB` |
| Disk headroom note (`2027-01-01`) | `C:` **`12.73 GB`** free, `D:` **`138.38 GB`** free | Expect `~400 MB–1.0 GB` ChromaDB footprint w/ HNSW/WAL |

## Operational Strategy (When Separately Authorized)
- **Batch size:** `50` chunks/batch (`15×50 + 1×1` Const; `8×50` BNS).
- **Rate-limit strategy:** Default conservative `32s` pacing between batches (`~11.7 min` total pacing + API latency); adjustable only after owner confirms Gemini billing tier limits.
- **Retry strategy:** Fail fast on `400`/`401`/`403`/`404`; exponential backoff `2–60s` (`max_retries=5`) on `429`/`5xx`.
- **Idempotency:** `_ProcessFileLock` prevents concurrent writers; `_filter_existing_batch()` skips the `100` existing canary IDs without re-embedding.
- **Hard Safety Locks (Currently Disabled):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False`
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False`
  - `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False`
  - `NYAYAAI_ENABLE_V2_INDEXING`: unset
