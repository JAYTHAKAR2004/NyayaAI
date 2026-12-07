# NyayaAI — Phase 2C.11: Final Live-Indexing Readiness Review

- **Approved Code Baseline:** Phase 2C.9 Independent Adversarial Re-Audit = `APPROVED FOR LIVE-INDEXING PREFLIGHT REVIEW` ([phase2c_9_independent_re_audit.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_9_independent_re_audit.md))
- **Prior Preflight Baseline:** Phase 2C.10 Operational Preflight ([phase2c_10_operational_preflight.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_10_operational_preflight.md))
- **Branch & Commit:** `feature/constitution-audit-v2` (commit `d12239e`)
- **Target v2 Collection:** `nyayaai_constitution_v2`
- **Protected v1 Collection:** `nyayaai_legal_documents` (`800` records, `3072` dims — strictly read-only / isolated)
- **Execution Locks Verified (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Audit Mode:** Strictly read-only final readiness review (zero Gemini calls, zero `count_tokens`, zero ChromaDB writes/creations, zero secrets or payment identifiers exposed).
- **Final Verdict:** `READY FOR EXPLICIT LIVE-INDEXING AUTHORIZATION`
  *(Notice: A `READY` verdict confirms readiness for user gate-by-gate authorization only — it is **NOT** permission to execute Gemini API calls, collection creation, or vector indexing.)*

---

## 1. Reconciliation of Phase 2C.10 Blockers

| Blocker ID | Description | Phase 2C.10 Status | Phase 2C.11 Reconciled Status & Evidence |
|---|---|---|---|
| **H-1** | Missing `ChromaV2ClientAdapter`, CLI wiring, create-only & `--max-batches` canary controls | **CLOSED** | Implemented in Phase 2C.6, hardened in Phase 2C.8 (`M-1`–`M-3`, `L-1`–`L-3`), approved in Phase 2C.9 (`120` pytest tests + `4` standalone scripts passing). |
| **H-2** | ChromaDB server availability & live v1/v2 baseline verification (`127.0.0.1:8002`) | **CLOSED** | Independently verified via read-only HTTP probe in Phase 2C.11: heartbeat succeeded, `collections == ["nyayaai_legal_documents"]`, v1 `count == 800`, sample dim `== 3072`, `nyayaai_constitution_v2` raises `NotFoundError` (does not exist). |
| **M-1 (2C.5)** | Gemini account tier, RPM/TPM/RPD quotas, prepaid credits, pricing & exact token counts | **PARTIALLY RECONCILED / GATE-2 CHECKLIST** | Google AI Studio **Tier 1** limits (`3,000 RPM`, `1M TPM`, `Unlimited RPD`) recorded as **screenshot-verified (not independently API-verified)**; **₹500 prepaid credit purchase** recorded as **user-confirmed** (project-to-billing linkage, official pricing, and exact Gemini token counts remain unverified offline and must be confirmed before Gate 2 / Gate 5). |
| **M-2 (2C.5)** | Unpinned Docker server version vs `chromadb==1.5.9` client & implicit `output_dimensionality` | **OBSERVED / MONITORED AT GATE 4** | Live ChromaDB server reports `server_version == "1.0.0"` vs installed client `1.5.9`; all read-only operations + `configuration_json` succeeded cleanly. Gate 4 (`--create-collection-only`, `0` vectors) explicitly verifies 8-key metadata persistence on server `1.0.0` before any Gemini call; `validate_embedding_vectors()` enforces `3072` dim pre-write. |

---

## 2. Verified Live ChromaDB Isolation & `800`-Record v1 Baseline

Executed a strictly read-only inspection via `chromadb.HttpClient(host="127.0.0.1", port=8002)` (`chromadb==1.5.9`, zero creations or mutations):

| Read-Only Check | Independently Verified Result |
|---|---|
| `client.heartbeat()` | `1796643829008912856` (`reachable: True`) |
| `client.get_version()` | `"1.0.0"` |
| `client.list_collections()` | `["nyayaai_legal_documents"]` (`1` collection total) |
| `nyayaai_legal_documents.count()` | **`800`** |
| `nyayaai_legal_documents` sample embedding dim | **`3072`** |
| `nyayaai_legal_documents.metadata` | `None` (`null` — original embedding provider/model remains historical `UNKNOWN`) |
| `nyayaai_legal_documents.configuration_json` | `hnsw.space == "l2"`, `embedding_function == None` |
| `nyayaai_legal_documents` sample metadata keys | `["chunk_id", "chunk_index", "file_path", "page_number", "source", "total_pages"]` |
| `get_collection("nyayaai_constitution_v2", embedding_function=None)` | `NotFoundError: Collection [nyayaai_constitution_v2] does not exist` |

**Code-Level Isolation Confirmation:** `ChromaV2ClientAdapter` ([chroma_v2_adapter.py:61-68](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L61-L68)), `V2VectorIndexer.create_v2_collection_only()`, and CLI `--create-collection-only` / `--execute` ([index_constitution_v2.py:164,222](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L164-L222)) permit **only** exact `"nyayaai_constitution_v2"`, reject `"nyayaai_legal_documents"` case-insensitively before client I/O, pass `embedding_function=None` consistently, and never import legacy [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py).

---

## 3. Account Tier, Quota & Prepaid Credit Evidence (Epistemic Boundaries)

- **Tier 1 Limits — Screenshot-Verified (NOT Independently API-Verified):**
  - User-provided Google AI Studio evidence shows **Tier 1** active with displayed Gemini Embedding 1 limits: **`3,000 RPM`**, **`1M TPM`**, and **`Unlimited RPD`**.
  - Because this phase performs zero live Gemini API calls, these limits are treated as **screenshot-verified operational evidence**, not API-probed guarantees.
- **Prepaid Credits (₹500) — User-Confirmed (Project Billing Linkage Unverified):**
  - User confirmed successful purchase of **₹500** in prepaid credits (no payment IDs or API keys inspected or recorded).
  - **Strict Qualification:** Do **not** assume the full ₹500 balance is currently available to or linked with the specific Google Cloud project owning `GOOGLE_API_KEY` in `backend/.env` until billing linkage is explicitly verified in Google AI Studio / Cloud Console before Gate 2 / Gate 5.

---

## 4. Remaining Pricing, Token-Count, Billing-Linkage & Operational Uncertainties

1. **API-Key-to-Billing-Project Linkage:** Unconfirmed offline whether `GOOGLE_API_KEY` inside `backend/.env` belongs to the exact Tier 1 project funded by the ₹500 prepaid credits.
2. **Official Live Pricing & Currency Conversion:** Current `gemini-embedding-001` billing rate (USD per 1M input tokens), INR conversion/tax handling, and exact charge per batch cannot be verified offline; no exact Gemini cost is fabricated here.
3. **Exact Gemini Server-Side Token Counts:** Offline `BAAI/bge-m3` SentencePiece counts across the `801`-chunk corpus (`165,120` proxy tokens total; max `1,596` proxy tokens on Schedule I `const_v2_06548f868809b3968e9521e2`) are **proxy estimates, NOT exact Gemini token counts**, and `auto_truncate=False` is unsupported in `google-genai==3.7.0` Gemini Developer API mode.
4. **ChromaDB Client `1.5.9` vs Server `1.0.0` Write Persistence:** Read-only methods and `configuration_json` reads succeeded against server `1.0.0`; Gate 4 (`--create-collection-only`, `0` vectors) will directly test whether `create_collection(..., embedding_function=None)` persists all 8 metadata keys + `hnsw.space == "l2"` cleanly on server `1.0.0` before any Gemini call occurs.
5. **Operational Concurrency & Recovery Limits:** `_ProcessFileLock` (`%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`) protects single-host writers only (does not block external multi-host writers); `SIGKILL` leaves a stale `.lock` requiring manual verification before resume; an embedding-to-add concurrency window exists; and `nyayaai_chroma_data` should be backed up before Gate 4.

---

## 5. Recalculated Safe Staged Canary & Rollout Plan

All stages below use the existing `801`-chunk corpus (`800` source-derived + `1` synthetic Article `238`), `batch_size=50`, `17` total batches, and unmodified safety defaults (`MAX_CANARY_BATCHES = 50`, `pace_seconds=32.0`), without inventing exact Gemini token counts or costs:

| Stage | Command Mode (When Separately Authorized) | API Requests / Scope | Chunks Processed / Remaining | Safety & Verification Gate |
|---|---|---|---|---|
| **Pre-Gate Prep** | Read-only volume backup + console check | `0` API calls | `0` / `801` | Back up `nyayaai_chroma_data`; confirm `GOOGLE_API_KEY` belongs to Tier 1 project with active ₹500 credit linkage. |
| **Gate 4 (Collection-Only)** | `--create-collection-only` | `0` Gemini calls (`create_collection` only) | `0` vectors written / `801` remaining | Unlock `PHASE_2B_LIVE_EXECUTION_ENABLED = True`, `CLI_LIVE_CLIENT_WIRING_ENABLED = True`, `NYAYAAI_ENABLE_V2_INDEXING=true`. Verify server `1.0.0` persists all 7 provenance fields + `hnsw:space="l2"` + `configuration_json`, `count() == 0`, and `nyayaai_legal_documents.count() == 800`. |
| **Gate 5 (1-Batch Canary)** | `--execute --max-batches 1` | **`1` Gemini request** (~`6.2%` of corpus; `0` pacing sleeps) | **`50` indexed** / **`751` remaining** | Bounded single-batch blast radius (`~6.2%` of chunks). Pause immediately after Batch `1`: verify `nyayaai_constitution_v2.count() == 50`, `3072`-dim finiteness, scalar metadata (`chunk_id`, `is_synthetic`), lock cleanup, v1 `count() == 800`, and live Google AI Studio billing/quota metering deduction before approving Gate 6. |
| **Gate 6 (Resume Remainder)** | `--execute` (no `--max-batches`) | **`16` Gemini requests** (`15 × 50 + 1 × 1`) | `50` skipped + **`751` indexed** / **`0` remaining** | Idempotent resume via `_filter_existing_batch()`. Existing `pace_seconds=32.0` (`15` gaps = `480s` / `8.0 min` pacing -> `~8.5–9.5 min` total runtime, `~1.8–2.0 RPM`) stays ~`1,500×` under screenshot-verified `3,000 RPM` Tier 1 cap. |
| **Gate 7 (Final Audit & Relock)** | Read-only verification + lock restoration | `0` API calls | `801` v2 verified (`800` + `1`) | Verify `nyayaai_constitution_v2.count() == 801`, exact ID set, provenance, `3072`-dim finiteness, and `nyayaai_legal_documents.count() == 800` + `metadata is None`; unset `NYAYAAI_ENABLE_V2_INDEXING` and restore **BOTH** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` (`v2_vector_indexer.py:48`) and `CLI_LIVE_CLIENT_WIRING_ENABLED = False` (`index_constitution_v2.py:57`). |

---

## 6. Confirmation of Read-Only Safety Restrictions

Verified throughout Phase 2C.11:
- Zero Gemini API calls or `count_tokens` calls made.
- Zero embeddings generated.
- Zero ChromaDB collections created, modified, updated, or deleted (`127.0.0.1:8002` inspected read-only once cleanly).
- Zero edits to execution locks (`PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`), source code, tests, corpus files, `.env`, Docker files, or existing reports.
- Zero Git staging, commits, pushes, resets, cleans, or checkouts.
- Zero API key strings or payment identifiers exposed.

---

`READY FOR EXPLICIT LIVE-INDEXING AUTHORIZATION`
