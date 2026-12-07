# NyayaAI — Phase 2C.10: Live-Indexing Operational Preflight Report

- **Approved Code Baseline:** Phase 2C.9 Independent Adversarial Re-Audit = `APPROVED FOR LIVE-INDEXING PREFLIGHT REVIEW` ([phase2c_9_independent_re_audit.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_9_independent_re_audit.md))
- **Branch & Commit:** `feature/constitution-audit-v2` (commit `d12239e`)
- **Target v2 Collection:** `nyayaai_constitution_v2`
- **Protected v1 Collection:** `nyayaai_legal_documents` (strictly read-only / isolated)
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Audit Scope:** Strictly read-only operational readiness assessment (zero Gemini API calls, zero `count_tokens`, zero ChromaDB writes, zero Docker commands).
- **Final Verdict:** `NOT READY — OPERATIONAL BLOCKERS REMAIN`
  *(A READY verdict — once achieved after clearing blockers — is still NOT authorization to execute live indexing.)*

---

## 1. Executive Summary

Following the Phase 2C.9 technical approval of all implementation controls (`ChromaV2ClientAdapter`, `create_v2_collection_only()`, `MAX_CANARY_BATCHES = 50`, CLI exception/target hardening, `120` passing pytest tests, and `4` passing standalone scripts), this operational preflight assessed live infrastructure and account readiness.

Code and offline corpus gates are **READY** (`801` unique chunks, `800` source-derived + `1` synthetic Article `238`, `17` batches, `0` validation errors). However, **two external operational blockers remain active**:
1. **`H-2` (ChromaDB Offline):** Local ChromaDB on `127.0.0.1:8002` is **not running / unreachable**, preventing live read-only confirmation of server version, `nyayaai_legal_documents` baseline integrity, and `nyayaai_constitution_v2` absence.
2. **`M-1` (Account Quota, Billing & Exact Token Count Unverified):** Google AI Studio / Cloud account tier (Free vs Paid), active RPM/TPM/RPD headroom, official pricing, and exact server-side Gemini token counts remain **UNKNOWN** offline.

---

## 2. Task 1 — ChromaDB Service Availability & Read-Only Collection Inspection

Performed a strictly read-only HTTP probe using `chromadb.HttpClient(host="127.0.0.1", port=8002)` (`chromadb==1.5.9` installed in `backend/.venv`):

| Check | Result | Evidence |
|---|---|---|
| Reachability (`127.0.0.1:8002`) | **UNREACHABLE (BLOCKING — H-2)** | `ValueError: Could not connect to a Chroma server. Are you sure it is running?` |
| ChromaDB Server Version | **UNVERIFIED LIVE** | Server offline; installed Python client SDK is `chromadb==1.5.9` |
| Existing Collections (`list_collections()`) | **UNVERIFIED LIVE** | Cannot enumerate server collections while `127.0.0.1:8002` is down |
| `nyayaai_constitution_v2` Status | **UNVERIFIED LIVE** | Must be verified absent (clean start) or compatible before Gate 4 |
| Docker Compose Definition | **INSPECTED ONLY** | [docker-compose.chroma.yml:1-16](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L1-L16) defines `nyayaai-chromadb`, `127.0.0.1:8002:8000`, `IS_PERSISTENT: "TRUE"`, volume `nyayaai_chroma_data`, and unpinned `image: ghcr.io/chroma-core/chroma:latest` |

*Docker was not started, stopped, or modified.* Once the user starts `nyayaai-chromadb`, Gate 3 requires running a read-only check (`heartbeat()`, `get_version()`, `list_collections()`, and `get_collection("nyayaai_legal_documents", embedding_function=None)`) to clear **H-2**.

---

## 3. Task 2 — Existing v1 Collection (`nyayaai_legal_documents`) Isolation & Status

- **Code & Configuration Isolation (Verified):**
  - `ChromaV2ClientAdapter` (`get_collection`, `create_collection`, `_validate_returned_handle` in [chroma_v2_adapter.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py)), `V2VectorIndexer.create_v2_collection_only()`, and CLI `--create-collection-only` / `--execute` ([index_constitution_v2.py:164,222](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L164-L222)) enforce exact target `"nyayaai_constitution_v2"` and reject `"nyayaai_legal_documents"` case-insensitively before any client I/O.
  - Legacy [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py#L28) (which targets `nyayaai_legal_documents`) is never imported or called by v2 indexing (`test_15`), and remained untouched in Phase 2C.10.
- **Live Server Baseline (Unverified Offline):** Because `127.0.0.1:8002` is unreachable, live `nyayaai_legal_documents` count (`800` documented preflight baseline), sample dimension (`3072`), and `metadata is None` remain unconfirmed against the running volume and must be verified read-only at Gate 3.

---

## 4. Task 3 — Gemini API Configuration Review (Zero Secrets, Zero API Calls)

Presence-only inspection of `backend/.env` (no secret values printed or logged) and [embedding_service.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py):

| Parameter | Observed State | Notes |
|---|---|---|
| `backend/.env` exists | `True` | Root `.env` absent (`False`) |
| `GOOGLE_API_KEY` | Present & non-empty (`true`) | Value never read/printed; `EmbeddingService.__init__` raises `ValueError` if missing |
| `EMBEDDING_PROVIDER` | `"gemini"` | Matches `DEFAULT_V2_PROVIDER = "gemini"` |
| `EMBEDDING_MODEL_NAME` | `"gemini-embedding-001"` | Matches `DEFAULT_V2_MODEL = "gemini-embedding-001"` |
| `EMBEDDING_DIMENSION` (`.env`) | Unset (`None`) | `gemini-embedding-001` defaults to `3072`; `validate_embedding_vectors()` enforces exact `3072` dim pre-write |
| API Mode | **Gemini Developer API** | `GOOGLE_CLOUD_PROJECT` unset (`False`), `GOOGLE_GENAI_USE_VERTEXAI` unset (`None`); uses `langchain-google-genai==4.5.4` + `google-genai==3.7.0` |
| Server-Side `auto_truncate` | Unsupported in Developer API mode | `google-genai==3.7.0` rejects `auto_truncate=False` in Developer API mode; client corpus safety (`<= 1,596` BGE-M3 proxy tokens) mitigates silent truncation |

---

## 5. Task 4 — Unverified Account Quota, Billing & Token-Cost Information

All external Google account metrics remain **UNVERIFIED / UNKNOWN** offline (no Gemini API or `count_tokens` call permitted):

1. **Account Billing Tier (UNKNOWN):** Cannot determine locally whether the project owning `GOOGLE_API_KEY` is on the **Free Tier** (`\$0.00` estimated if unbilled) or **Paid Tier**.
2. **RPM / TPM / RPD Quota Headroom (UNKNOWN):** Cannot verify active rate/daily quotas for `gemini-embedding-001` against the planned **`17` batch requests** (`1` canary batch + `16` remaining batches at `32.0s` pacing = `~1.6–1.9 RPM`, `~9–10.5 min` estimated runtime).
3. **Official Live Pricing (UNVERIFIED):** Any paid figure (e.g., illustrative `~\$0.025–\$0.030` across `~165,120–190,000` estimated tokens assuming `\$0.15 / 1M` input tokens) is an **illustrative estimate only** and must be verified against official Google AI pricing (`https://ai.google.dev/gemini-api/docs/pricing`).
4. **Exact Gemini Server-Side Token Counts (UNKNOWN):** Offline `BAAI/bge-m3` SentencePiece measurements (`165,120` proxy tokens total, max `1,596` proxy tokens on Schedule I `const_v2_06548f868809b3968e9521e2`) are **proxy estimates only — NOT exact Gemini token counts**, because Gemini's proprietary tokenizer can differ slightly.

**Operator Verification Required Before Gate 2:** Sign in to Google AI Studio (`https://aistudio.google.com/` -> API Keys / Usage & Rate Limits) and linked Google Cloud Console (APIs & Services -> Generative Language API -> Quotas & System Limits + Billing -> Budgets & alerts) to confirm account tier, active billing cap, official pricing, and RPM/TPM/RPD quota headroom.

---

## 6. Task 5 — v2 Collection Configuration & Safety Gates Verification

- **Adapter & Target Contract:** `ChromaV2ClientAdapter` defaults `host="127.0.0.1"`, `port=8002`, enforces exact `"nyayaai_constitution_v2"` target (`_validate_adapter_target_collection`), and passes `embedding_function=None` on both `create_collection()` and `get_collection()`.
- **Proposed 8-Key Metadata (`V2EmbeddingProvenance().to_collection_metadata()`):**
  - `embedding_provider`: `"gemini"`
  - `embedding_model`: `"gemini-embedding-001"`
  - `embedding_dimension`: `3072`
  - `corpus_version`: `"Constitution v2"`
  - `chunker_version`: `"v2"`
  - `source`: `"constitution.pdf"`
  - `distance_metric`: `"l2"`
  - `hnsw:space`: `"l2"` (plus `configuration_json` HNSW `space` cross-check)
- **Active Multi-Layer Execution Gates (All Verified Intact):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
  - Environment gate required: `NYAYAAI_ENABLE_V2_INDEXING=true` in `os.environ`
  - Canary batch ceiling: `MAX_CANARY_BATCHES = 50` ([v2_vector_indexer.py:49](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L49))
  - Offline dry-run verified directly: `801` input chunks, `801` unique IDs, `800` source-derived, `1` synthetic Article `238`, `batch_size=50`, `17` batches, `scalar_metadata_valid=True`, `validation_errors=[]`.

---

## 7. Task 6 — Backup, Recovery, Canary & Idempotent-Resume Procedures Review

Reviewed [live_indexing_design.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_design.md) and [live_indexing_approval_checklist.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md):

1. **Pre-Indexing Volume Backup:** Before authorizing Gate 4 collection creation, snapshot/back up the `nyayaai_chroma_data` Docker volume offline so `nyayaai_legal_documents` (`v1`) has an independent point-in-time recovery copy.
2. **Staged Canary Rollout (Strictly Per-Gate Approval):**
   - **Gate 4:** `--create-collection-only` creates empty `nyayaai_constitution_v2` (`0` vectors, `0` Gemini calls) and verifies 8-key provenance + `configuration_json`.
   - **Gate 5:** `--execute --max-batches 1` indexes only Batch `1` (`50` chunks, `751` remaining) and exits cleanly; operator verifies `count() == 50`, `3072`-dim finiteness, scalar metadata, and `nyayaai_legal_documents` intact.
   - **Gate 6:** `--execute` resumes Batches `2–17` (`skipped_existing_count == 50`, `indexed_count == 751`, `16` new batches, `32s` pacing).
   - **Gate 7:** Read-only final audit (`count == 801`, exact ID set, provenance, v1 intact), unset `NYAYAAI_ENABLE_V2_INDEXING`, and restore BOTH `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and `CLI_LIVE_CLIENT_WIRING_ENABLED = False`.
3. **Recovery & Concurrency Safeguards (Documented Limits):**
   - `_ProcessFileLock` (`%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`) provides **single-host only** protection (external multi-host writers are not prevented); `SIGKILL` requires verifying zero active indexer PIDs, inspecting lock PID, deleting stale `.lock` manually, and running read-only inspection before resuming.
   - An embedding-to-add window exists between `_filter_existing_batch()` pre-embed and `collection.add()` post-embed; `collection.add()` is intentionally non-retried and idempotent resume skips committed IDs.

---

## 8. Task 7 — Reassessment of All Phase 2C.5 Operational Blockers

| Phase 2C.5 ID | Finding / Dependency | Phase 2C.10 Status | Evidence / Current State |
|---|---|---|---|
| **H-1** | Missing `ChromaV2ClientAdapter`, CLI wiring, create-only & `--max-batches` canary controls | **CLOSED** | Implemented in Phase 2C.6, hardened in Phase 2C.8 (`M-1`–`M-3`, `L-1`–`L-3`), approved in Phase 2C.9 (`120` pytest + `4` scripts passing). |
| **H-2** | ChromaDB server unreachable at `127.0.0.1:8002` | **OPEN (BLOCKING)** | Still unreachable during Phase 2C.10 read-only probe (`ValueError: Could not connect to a Chroma server. Are you sure it is running?`). |
| **M-1 (2C.5)** | Google account tier, RPM/TPM/RPD quotas, official pricing & exact Gemini token counts unknown | **OPEN (BLOCKING)** | Cannot be established offline; requires operator verification in Google AI Studio / Cloud Console before Gate 2. |
| **M-2 (2C.5)** | Unpinned Docker image `ghcr.io/chroma-core/chroma:latest` & implicit `output_dimensionality` | **OPEN (NON-BLOCKING NOTE)** | Verify running ChromaDB server version matches `chromadb==1.5.9` at Gate 3; `validate_embedding_vectors()` enforces `3072` dim pre-write. |
| **L-1 / L-2 / L-3 (2C.5)** | `.env.example` RAG vars, single-host `_ProcessFileLock`, `SIGKILL` recovery, embed-to-add window | **MITIGATED / DOCUMENTED** | Operational limits & manual prerequisites documented candidly in Phase 2C checklist and design docs (`L-2` & `L-3` Phase 2C.8). |

---

## 9. Confirmation of Read-Only Safety Restrictions

Verified throughout Phase 2C.10:
- Zero ChromaDB collections created, modified, updated, or deleted (`127.0.0.1:8002` checked read-only once and found offline).
- Zero Gemini API calls, `count_tokens` calls, or embedding generations performed.
- Zero writes or edits to `nyayaai_legal_documents` (`v1`), `chunks.jsonl`, `chunk_stats.json`, historical Phase 2A artifacts, `.env`, Docker files, source code, tests, or existing reports.
- Zero API key secrets printed or exposed.
- Zero Git `add`, `commit`, `push`, `reset`, `clean`, `restore`, or `checkout` operations executed.
- Both execution locks remain untouched and `False`: `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`.

---

`NOT READY — OPERATIONAL BLOCKERS REMAIN`
