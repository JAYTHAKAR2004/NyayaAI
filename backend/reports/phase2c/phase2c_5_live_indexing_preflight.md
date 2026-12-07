# NyayaAI — Phase 2C.5: Live-Indexing Preflight Audit

- **Branch:** `feature/constitution-audit-v2`
- **Latest Verified Commit:** `88cd0ce` (`feat(rag): complete constitution v2 indexing preparation`)
- **Prior Gates:** Phase 2C.3 = `APPROVED FOR LIVE INDEXING APPROVAL REVIEW`; Phase 2C.4 = `READY FOR PHASE 2C.5 LIVE-INDEXING PREFLIGHT`
- **Target Collection:** `nyayaai_constitution_v2`
- **Protected Legacy Collection:** `nyayaai_legal_documents` (strictly read-only / untouched)
- **Internal Execution Lock:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
- **Audit Mode:** Strictly read-only preflight inspection (zero Gemini calls, zero `count_tokens`, zero ChromaDB writes/creations)
- **Final Verdict:** `NOT READY — PREFLIGHT FINDINGS REQUIRE RESOLUTION`

---

## 1. Executive Summary

This preflight audit evaluates local configuration, token and cost risks, live ChromaDB `127.0.0.1:8002` availability, `V2VectorIndexer` safety controls, `801`-chunk corpus integrity, and the seven-gate manual approval structure prior to any live Gemini embedding or ChromaDB indexing.

| Gate | Assessment Area | Status | Key Outcome |
|---|---|---|---|
| **Gate A** | Gemini API Configuration & Account Readiness | **PARTIAL / UNKNOWN QUOTA** | Local config resolves to `gemini` / `gemini-embedding-001` in Gemini Developer API mode (`GOOGLE_API_KEY` set in `backend/.env`), but account tier, live RPM/TPM/RPD quotas, and live pricing are **UNKNOWN** offline. |
| **Gate B** | Cost & Token Risk Assessment | **OFFLINE VERIFIED / LIVE UNKNOWN** | `801` chunks (`17` batches of `50`), `690,697` chars, `115,627` words, `165,120` BGE-M3 proxy tokens (`add_special_tokens=False`; max `1,596` on Schedule I). Exact Gemini token counts and live billing tier/pricing remain **UNKNOWN** offline. |
| **Gate C** | ChromaDB Availability & Isolation | **FAIL / BLOCKED** | (1) `127.0.0.1:8002` is **unreachable / not running** (`ValueError: Could not connect to a Chroma server. Are you sure it is running?`), preventing live verification of server version, `nyayaai_legal_documents`, and `nyayaai_constitution_v2` absence; (2) `ChromaV2ClientAdapter` (`embedding_function=None`) and live `--execute` CLI wiring are **not yet implemented**. |
| **Gate D** | Indexer Safety Audit | **PASS (LIBRARY) / WIRING INCOMPLETE** | All 15 library-level safety controls in `V2VectorIndexer` pass inspection (37 unit/security tests in `test_v2_vector_indexer.py`); operational CLI wiring, Gate 4 create-only mode, and Gate 5 `--max-batches` canary flag are missing. |
| **Gate E** | Data Integrity & Recovery Assessment | **PASS** | `801` unique chunk IDs (`800` source-derived + `1` synthetic Art. `238`), Appendix I parent replaced by `4` deterministic children, `0` duplicate IDs, `0` scalar metadata errors, offline CLI `--dry-run` clean (`17` batches, `validation_errors: []`), 7-scenario recovery plan prepared. |
| **Gate F** | Seven-Gate Execution Approval Checklist | **PREPARED** | Seven sequential per-gate approval controls prepared. Approval of preflight does **NOT** authorize executing any gate. |

**Preflight Verdict:** **`NOT READY — PREFLIGHT FINDINGS REQUIRE RESOLUTION`**. Live execution cannot proceed until (1) `ChromaV2ClientAdapter` + canary/create-only CLI wiring are implemented and offline-tested, (2) the user starts ChromaDB at `127.0.0.1:8002` for read-only Gate C verification, and (3) the user confirms Google AI account tier, pricing, and quota headroom.

---

## 2. Gate A Findings — Gemini API Configuration & Account Readiness

Inspected [embedding_service.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py), [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py), [config.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/core/config.py), [backend/.env.example](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/.env.example), [requirements.txt](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/requirements.txt), and `langchain-google-genai==4.5.4` / `google-genai==3.7.0` package metadata (and presence-only key checks on `backend/.env`, printing zero secret values).

1. **Configured Embedding Model:** `gemini-embedding-001`.
   - `backend/.env` specifies `EMBEDDING_PROVIDER=gemini` and `EMBEDDING_MODEL_NAME=gemini-embedding-001`.
   - [embedding_service.py:19-37](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py#L19-L37) defaults `EMBEDDING_PROVIDER` to `"gemini"` and `EMBEDDING_MODEL_NAME` to `"gemini-embedding-001"`; [v2_vector_indexer.py:37-38](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L37-L38) enforces `DEFAULT_V2_PROVIDER = "gemini"` and `DEFAULT_V2_MODEL = "gemini-embedding-001"` via `validate_embedding_service_provenance()` ([lines 394–420](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L394-L420)).
2. **Configured Embedding Dimensions:** `3072` (`DEFAULT_V2_DIMENSION = 3072` in [v2_vector_indexer.py:39](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L39)).
   - `EMBEDDING_DIMENSION` is not set in `backend/.env`.
   - `EmbeddingService.__init__` ([lines 39–42](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py#L39-L42)) instantiates `GoogleGenerativeAIEmbeddings(model=self.model_name, google_api_key=api_key)` without passing `output_dimensionality`, relying on Gemini's default output size for `gemini-embedding-001`.
3. **API Mode:** **Gemini Developer API** (not Vertex AI).
   - `backend/.env` has `GOOGLE_CLOUD_PROJECT` unset and `GOOGLE_GENAI_USE_VERTEXAI` unset.
   - `EmbeddingService` passes only `model` and `google_api_key` to `GoogleGenerativeAIEmbeddings` (`langchain-google-genai==4.5.4`), which delegates to `google-genai==3.7.0`. Inspecting `GoogleGenerativeAIEmbeddings._build_config` shows it constructs `EmbedContentConfig(task_type=..., title=..., output_dimensionality=...)` and never sets `auto_truncate` (which raises `ValueError` in `google-genai==3.7.0` Gemini Developer API mode).
4. **API Key Loading:**
   - [embedding_service.py:17,25-31](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py#L17-L31) calls `load_dotenv()` and reads `os.getenv("GOOGLE_API_KEY")`, raising `ValueError` if missing.
   - Presence-only inspection confirmed `backend/.env` exists and `GOOGLE_API_KEY` is non-empty (value never printed); root `.env` does not exist.
   - Configuration gaps noted: [backend/.env.example:1-8](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/.env.example#L1-L8) omits `GOOGLE_API_KEY`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL_NAME`, `CHROMA_HOST`, `CHROMA_PORT`, and `NYAYAAI_ENABLE_V2_INDEXING`; [config.py:7-30](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/core/config.py#L7-L30) uses `extra="ignore"` and does not model RAG/Gemini/Chroma variables; bare `load_dotenv()` assumes the process starts in `backend/` (or a parent where `.env` is discovered).
5. **Compatibility with `3072` Dimensions:** `gemini-embedding-001` defaults to `3072` dimensions, matching `DEFAULT_V2_DIMENSION = 3072` and `validate_embedding_vectors()` ([v2_vector_indexer.py:459-463](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L459-L463)), which rejects any non-`3072` embedding vector before writing.
6. **Local Account / Quota Visibility:** **UNKNOWN** locally (no live API calls permitted).
   - **How the user can verify account tier, pricing, and quota before Gate 2:**
     1. Open **Google AI Studio** (`https://aistudio.google.com/`), navigate to **API Keys**, locate the project associated with `GOOGLE_API_KEY`, and check whether its plan is **Free Tier** or **Paid / Pay-as-you-go** (billing linked).
     2. Check **Google AI Studio -> Rate Limits / Usage** for `gemini-embedding-001` to inspect active **RPM** (requests per minute), **TPM** (tokens per minute), and **RPD** (requests per day) limits and remaining daily usage.
     3. If billed through Google Cloud, open **Google Cloud Console -> APIs & Services -> Generative Language API -> Quotas & System Limits** and **Billing -> Budgets & alerts** for the linked project to confirm active billing cap and quota headroom for `17` embedding requests.

---

## 3. Gate B Findings — Cost and Token Risk Assessment

Verified offline directly against [chunks.jsonl](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunks.jsonl), [chunk_stats.json](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/constitution_chunks_v2/chunk_stats.json), `V2VectorIndexer().dry_run(...)`, and locally cached `BAAI/bge-m3` `tokenizer.json`:

| Metric | Verified Offline Value | Basis / Source |
|---|---:|---|
| Total Chunks | `801` (`800` source-derived + `1` synthetic Art. `238`) | `chunks.jsonl`, `chunk_stats.json`, `dry_run()` |
| Batch Size | `50` | `V2VectorIndexer.batch_size` (`v2_vector_indexer.py:719`) |
| Expected Batch Requests | `17` (`16 × 50` + `1 × 1`) | `ceil(801 / 50) = 17` (Gate 5 canary: `1` req / `50` chunks; Gate 6 remainder: `16` reqs / `751` chunks) |
| Total Characters / Words | `690,697` chars / `115,627` words | Direct read of all `801` chunks (`min=64`, `avg=862.3`, `max=6,276` chars) |
| BGE-M3 Proxy Tokens (`add_special_tokens=False`) | **`165,120`** total (`avg = 206.1` / chunk) | Cached `BAAI/bge-m3` SentencePiece tokenizer (**proxy estimate only — NOT exact Gemini token count**) |
| BGE-M3 Proxy Tokens (`add_special_tokens=True`) | `166,722` total (`+2` CLS/EOS tokens per chunk) | Cached `BAAI/bge-m3` SentencePiece tokenizer (**proxy estimate only**) |
| Max Proxy Tokens per Chunk | **`1,596`** (`1,598` w/ special tokens) | `0` chunks `> 1,800`; `0` chunks `> 2,048` |
| Largest Chunk Identity | `const_v2_06548f868809b3968e9521e2` | `unit_type="schedule_section"`, Schedule `I` (`I. THE STATES`, PDF pp. 286–291, `6,276` chars, `1,596` proxy tokens) |
| Expected Pacing & Runtime | `32.0s` between batches | `16` inter-batch gaps × `32s` = `512s` (`8.53 min`) pacing; `~9–10.5 min` estimated wall-clock runtime (`~1.6–1.9 RPM`) |
| Retry / Backoff Policy | `max_retries=5`, `base=2.0s`, `max=60.0s` | Bounded exponential backoff (`2s, 4s, 8s, 16s`) or honors `retry in Xs` clamped to `60s` ([v2_vector_indexer.py:893-921](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L893-L921)) |

### Separated Cost, Quota & Token Uncertainty Scenarios (User Confirmation Required)

> [!IMPORTANT]
> Exact Gemini server-side token counts, active account billing tier, and current official Google AI pricing **cannot** be verified offline without live API/console inspection. All figures below require explicit user verification before Gate 2 sign-off.

1. **Free-Tier Possibility (`\$0.00` estimated):** If the `GOOGLE_API_KEY` belongs to an unbilled Free Tier project, official Gemini Developer API Free Tier requests incur `\$0.00` monetary charge, provided active RPM/TPM/RPD headroom accommodates `17` requests at `~1.6–1.9 RPM` and `~10,300–12,000` estimated tokens per 50-chunk batch.
2. **Paid-Tier Illustrative Estimate (`~\$0.025–\$0.030` estimated — UNVERIFIED):** Under an illustrative paid assumption of `\$0.15` per 1M input tokens (`gemini-embedding-001` standard tier benchmark assumption; **user must confirm current official pricing at `https://ai.google.dev/gemini-api/docs/pricing` before Gate 2**), `~165,120–190,000` estimated tokens would cost `~\$0.025–\$0.030` (`< \$0.10` even with moderate transient retries). Zero-cost vs paid execution depends entirely on whether billing is enabled on the API key's Google Cloud project.
3. **Unknown Account Quota:** Active tier (Free vs Paid), current RPM/TPM/RPD caps, and any prior daily usage on the account are **UNKNOWN** offline. Even on `32s` pacing, a tight Free Tier RPD/TPM limit could trigger `429 RESOURCE_EXHAUSTED`.
4. **Unknown Exact Gemini Token Count:** Because `count_tokens` was NOT called and `google-genai==3.7.0` includes no local `gemini-embedding-001` tokenizer, the exact Gemini token count is **UNKNOWN**. Although `165,120` BGE-M3 proxy tokens and the `1,596`-proxy-token Schedule I ceiling sit `452` tokens below `2,048`, tokenizer divergence remains a non-zero truncation risk because `auto_truncate=False` is unsupported in Developer API mode.

---

## 4. Gate C Findings — ChromaDB Availability and Isolation

Inspected [docker-compose.chroma.yml](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml), [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py), [v2_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/evaluation/v2_indexer.py), [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py), and [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py), plus attempted a **strictly read-only** `chromadb.HttpClient(host="127.0.0.1", port=8002)` connection check (no Docker containers were started or modified).

| # | Gate C Verification Item | Status | Evidence / Observation |
|---|---|---|---|
| 1 | ChromaDB reachable at `127.0.0.1:8002` | **FAIL (Unreachable)** | `chromadb.HttpClient(host="127.0.0.1", port=8002).heartbeat()` raised `ValueError: Could not connect to a Chroma server. Are you sure it is running?`. Docker Compose config exists at [docker-compose.chroma.yml:1-16](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L1-L16) (`127.0.0.1:8002:8000`, persistent volume `nyayaai_chroma_data`, unpinned `ghcr.io/chroma-core/chroma:latest`). |
| 2 | ChromaDB server version | **UNAVAILABLE** | Cannot read server version while offline (installed client SDK in `.venv` is `chromadb==1.5.9`). |
| 3 | Existing collection names | **UNAVAILABLE** | `client.list_collections()` blocked by unreachable server. |
| 4 | Existing v1 collection count (`nyayaai_legal_documents`) | **UNAVAILABLE** | Cannot inspect live v1 count while server is offline (historical documented baseline is `800`; must be confirmed read-only once running). |
| 5 | Existing v1 embedding dimension | **UNAVAILABLE** | Cannot read sample v1 vector while server is offline (historical baseline is `3072` dims, `metadata=null`, model `UNKNOWN`). |
| 6 | Whether `nyayaai_constitution_v2` already exists | **UNAVAILABLE** | Cannot inspect target existence while server is offline. |
| 7 | Support for expected distance metric (`l2`) | **PASS (Config) / LIVE UNVERIFIED** | `V2EmbeddingProvenance` (`SUPPORTED_DISTANCE_METRICS = {"l2", "cosine", "ip"}`, [v2_vector_indexer.py:45,195-206](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L195-L206)) emits `distance_metric="l2"` + `hnsw:space="l2"` and verifies `configuration_json` (`lines 282–293, 375–385`). Live server behavior unverified while offline. |
| 8 | Adapter uses `embedding_function=None` consistently on create & get | **FAIL (NOT IMPLEMENTED — H-1)** | `Select-String` confirmed **`ChromaV2ClientAdapter` does not yet exist** in `backend/app/rag/indexing/` or `backend/scripts/index_constitution_v2.py`. `ChromaClientProtocol` ([v2_vector_indexer.py:139-154](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L139-L154)) relies on an injected wrapper; passing a raw `chromadb.HttpClient` would attach `DefaultEmbeddingFunction()` by default in `chromadb==1.5.9`. |
| 9 | Indexer revalidates collection provenance | **PASS (Library)** | `_refresh_and_validate_collection()` ([v2_vector_indexer.py:831-851](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L831-L851)) fetches fresh `get_collection(target)` after creation (`line 875`), before each batch's embedding (`line 972`), immediately before `collection.add()` (`line 986`), and at final result build (`line 1005`). |
| 10 | v1 collection protected against accidental writes | **PASS (Library)** | `validate_target_collection_name()` ([lines 246–267](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L246-L267)) + `_assert_collection_handle_and_provenance()` ([lines 806–829](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L806-L829)) reject `nyayaai_legal_documents` case-insensitively and check exact handle names before writes. Legacy [vector_retriever.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/retrieval/vector_retriever.py#L28) is never imported. |

---

## 5. Gate D Findings — Indexer Safety Review

Audited [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py), [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py), [test_v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_v2_vector_indexer.py) (37 tests), and [v2_indexing_design.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2b/v2_indexing_design.md):

| # | Safety Control | Status | Code Evidence |
|---|---|---|---|
| 1 | Exact target name `nyayaai_constitution_v2` | **PASS** | `DEFAULT_V2_COLLECTION = "nyayaai_constitution_v2"` ([v2_indexer.py:16](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/evaluation/v2_indexer.py#L16)); read-only `target_collection` property ([v2_vector_indexer.py:754-757](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L754-L757)); CLI default ([index_constitution_v2.py:53](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L53)). |
| 2 | v1 target rejection (case-insensitive & whitespace) | **PASS** | `validate_target_collection_name()` ([lines 246–267](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L246-L267)) delegates to `assert_safe_target_collection()` ([v2_indexer.py:22-31](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/evaluation/v2_indexer.py#L22-L31)); regex `VALID_COLLECTION_NAME_RE` (`line 50`) blocks `..`, spaces, short/empty names (`test_2_3_4`). |
| 3 | All 7 provenance fields checked | **PASS** | `validate_collection_provenance()` ([lines 320–368](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L320-L368)) validates `embedding_provider`, `embedding_model`, `embedding_dimension`, `corpus_version`, `chunker_version`, `source`, `distance_metric` (`test_5`). |
| 4 | `hnsw:space` validated | **PASS** | Emitted in `to_collection_metadata()` (`line 205`) and verified non-empty, in `SUPPORTED_DISTANCE_METRICS`, and equal to `distance_metric` (`lines 331, 369–373`). |
| 5 | `configuration_json` validated | **PASS** | `_extract_hnsw_space_from_configuration()` (`lines 282–293`) checks `hnsw.space` / `hnsw_configuration.space` / `hnsw:space` against `distance_metric` whenever present (`lines 375–385, 828`). |
| 6 | Existing collection metadata freshly retrieved & validated | **PASS** | `_refresh_and_validate_collection()` (`lines 831–851`) calls `get_collection(target)` on creation (`line 875`), on existing collection with `check_sample_dim=True` (`line 860`), pre-embed (`line 972`), pre-add (`line 986`), and final check (`line 1005`). Uses explicit `is not None and len(...) > 0` for NumPy compatibility (`line 844`, `test_8`). |
| 7 | Collection identity checked before writes | **PASS** | `_assert_collection_handle_and_provenance()` (`lines 815–823`) verifies `collection.name == target` and `!= nyayaai_legal_documents` right before `collection.add()` (`line 986`, `test_11`). |
| 8 | Safe & idempotent resume behavior | **PASS** | `_filter_existing_batch()` (`lines 877–891`) queries existing IDs both up-front (`line 961`) and inside the batch loop pre-embed (`line 973`, `test_8`, `test_12`). |
| 9 | Duplicate IDs rejected | **PASS** | `validate_chunks_for_v2_indexing()` (`lines 536–539`) catches duplicates; `index_chunks()` raises `ChunkValidationError` (`lines 953–957`) before acquiring `_ProcessFileLock` or calling ChromaDB. |
| 10 | Vector dimensions & finite numeric values validated | **PASS** | `validate_embedding_vectors()` (`lines 432–479`, `test_7`) checks sequence type, count, dimension `3072`, `numbers.Real` excluding `bool`/`np.bool_`, float64 overflow, and `math.isfinite()` pre-write (`lines 979–983`). |
| 11 | Bounded retry behavior | **PASS** | `_classify_embedding_error()` & `_embed_batch_with_retry()` (`lines 602–652, 893–921`, `test_9`, `test_9b`) retry only structured/word-boundary `429`/`500`/`502`/`503`/`504` and transport errors up to `max_retries=5` (max `60s` backoff), and never retry `400`/`401`/`403`/`404` or wrap `collection.add()`. |
| 12 | Safe lockfile cleanup | **PASS** | `_ProcessFileLock` (`lines 655–709`, `test_12`, `test_12b`) uses atomic `os.open(..., O_CREAT | O_EXCL | O_WRONLY)`, cleans up fd/file if `os.write()` fails in `__enter__()`, uses `unlink(missing_ok=True)`, and preserves active exceptions in `__exit__()`. |
| 13 | `execute=True` requires all independent safety gates | **PASS** | `assert_live_execution_authorized()` (`lines 576–587`, `test_13`) requires `PHASE_2B_LIVE_EXECUTION_ENABLED=True` + `os.environ["NYAYAAI_ENABLE_V2_INDEXING"]=="true"` + `execute=True` (no `env=` parameter bypass). |
| 14 | Dry-run makes zero external calls | **PASS** | Verified directly by running `.\.venv\Scripts\python.exe scripts/index_constitution_v2.py`: exited `0` offline (`801` chunks, `17` batches, `validation_errors: []`, `0` network calls; `test_14`). |
| 15 | Internal lock keeps live execution blocked | **PASS** | `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48)); CLI `--execute` also explicitly refuses (`exit 2`, [index_constitution_v2.py:86-98](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L86-L98)). |

### Remaining Race Conditions & Operational Limitations Identified
1. **Unwired Live CLI & Missing `ChromaV2ClientAdapter` (High — H-1):** [index_constitution_v2.py:93-98](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L93-L98) cannot run live indexing yet, and no `ChromaV2ClientAdapter` exists to guarantee `embedding_function=None`.
2. **Missing Gate 4 / Gate 5 Execution Scoping Controls (High — H-1):** Neither `V2VectorIndexer.index_chunks()` nor `index_constitution_v2.py` supports `--create-collection-only` (Gate 4) or `--max-batches 1` (Gate 5 canary pause after `50` chunks) yet.
3. **Host-Local Lockfile Scope & `SIGKILL` Residue (Low — L-2):** `_ProcessFileLock` uses a local temp lockfile (`%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`), which does not block a second writer on another machine targeting the same ChromaDB endpoint, and remains on disk if terminated via `SIGKILL`.
4. **Embed-to-Add Interleaving Window (Low — L-2):** `_filter_existing_batch()` runs at `line 973` (before `embed_documents()`), not immediately before `collection.add()` (`line 987`). Inside single-writer lock protection this is safe, but an external out-of-band writer bypassing the lock during embedding could collide on `collection.add()`.
5. **Non-Idempotent `collection.add()` Transport Drop:** `collection.add()` is intentionally non-retried to avoid duplicate adds; if the HTTP response fails after the ChromaDB server commits a batch, the caller raises and recovery relies on `_filter_existing_batch` skipping those committed IDs on resume.

---

## 6. Gate E Findings — Data Integrity and Recovery Plan

### Verified Corpus Integrity (`801` Chunks)
Direct inspection of `chunks.jsonl`, `chunk_stats.json`, `chunk_audit_report.md`, and live `V2VectorIndexer().dry_run(...)` confirmed:
- **Exact Counts:** `801` unique chunk IDs (`0` duplicates), `800` source-derived records (`is_synthetic == False`), and `1` synthetic Article `238` explanatory record (`const_v2_a32e6ae2c2fe8aea7d7041cd`, `article_number="238"`, `is_synthetic == True`).
- **Appendix I Split Verification:** Former oversized parent `const_v2_0d042a88bafa3438bd05eed7` is **absent** (`PARENT_PRESENT: False`) and replaced by the exact `4` deterministic children (`const_v2_ab8347cdd007e748085682ce`, `const_v2_1b3af71daf3c979e25624932`, `const_v2_fad39b894b1eadd449695c6e`, `const_v2_2940c1456a8abe865a1933e1`).
- **Schema & Structural Integrity:** `scalar_metadata_valid = True`, `validation_errors = []`, `estimated_batch_count = 17`; `chunk_audit_report.md` confirms `505/505` Articles pass zero-text-loss (`0` missing/duplicate/unmatched chars), `0` header/front-matter/footnote leaks, and `0` uncertain boundaries (only 3 pre-audited page-wrap footnote markers on Arts. `80`/`214`/`332A` and 1 ambiguous clause marker on Art. `243ZL`, none structural defects).

### Seven-Scenario Recovery Plan (Design Only — No Recovery Executed)

| Scenario | Failure Signal | Safe Recovery Procedure |
|---|---|---|
| **1. Partial Indexing Failure** (`429` exhaustion / `503` / `collection.add()` drop on batch `k`) | `V2VectorIndexer` raises after `k-1` batches committed; `_ProcessFileLock.__exit__` releases lock | Inspect error (wait out quota window or verify `127.0.0.1:8002` health), confirm partial count on `nyayaai_constitution_v2` via read-only `get_collection()`, then re-run; `_filter_existing_batch()` skips committed batches without re-embedding them. |
| **2. Process Interruption** (`Ctrl+C` / `SIGINT`) | `KeyboardInterrupt` unwinds `with _ProcessFileLock(...)` cleanly | Wait for clean exit, re-run with identical `V2EmbeddingProvenance` and `chunks.jsonl`; committed batches stay intact and skipped on resume. |
| **3. Stale Lockfile Recovery** (`SIGKILL` / power loss) | Next run raises `ConcurrentIndexingError` | 1. Verify zero Python indexer processes exist (`Get-Process`). 2. Inspect PID inside `%TEMP%\nyayaai_v2_index_nyayaai_constitution_v2.lock`. 3. Delete stale lockfile manually. 4. Re-run idempotent resume. |
| **4. Duplicate Batch Prevention** | Resume or double-invocation risk | Pre-run duplicate ID check rejects bad inputs pre-lock; `_ProcessFileLock` blocks concurrent local processes; `_filter_existing_batch()` filters existing IDs both before the loop and per-batch pre-embed. |
| **5. Provenance Mismatch** | `ProvenanceValidationError` on metadata, `hnsw:space`, `configuration_json`, or vector dim | Stop immediately (`0` writes). Run read-only inspection of `nyayaai_constitution_v2.metadata` and `configuration_json` to find what changed; reconcile provenance expectations or recreate isolated `nyayaai_constitution_v2` if malformed (never modify v1). |
| **6. Collection Corruption** (wrong dims, non-finite vectors, partial schema mismatch) | `EmbeddingValidationError` or read-only post-gate check failure | Stop immediately. Do not append into corrupted state. Quarantine/delete ONLY `nyayaai_constitution_v2` after explicit operator authorization and restart fresh from Gate 4. |
| **7. v1 Protection** (`nyayaai_legal_documents`) | Any `UnsafeTargetCollectionError` or count/metadata change | Hard-coded target rejection + handle-name assertions block v1 writes. Run read-only `count()`, `metadata is None`, and sample dimension checks on `nyayaai_legal_documents` before Gate 4, after Gate 5, and at Gate 7. |

---

## 7. Gate F — Seven-Gate Live Execution Approval Checklist

> [!CAUTION]
> **Authorization Boundary:** Approval of this Phase 2C.5 preflight report confirms readiness status only — it does **NOT** authorize executing any of the seven gates below. Each gate requires explicit, separate user approval after all prerequisites (`H-1`, `H-2`, `M-1`) are resolved.

| Gate | What Will Happen | External API Usage? | ChromaDB Writes? | Expected Risk | Required User Approval | Stop Conditions |
|---|---|---|---|---|---|---|
| **Gate 1: Gemini API Usage Authorization** | Confirm `.env` (`EMBEDDING_PROVIDER=gemini`, `EMBEDDING_MODEL_NAME=gemini-embedding-001`, valid `GOOGLE_API_KEY`), offline dry-run (`801` chunks, `17` batches), `0` chunks `> 1,800` BGE-M3 proxy tokens (`max = 1,596`), and adapter/CLI wiring ready. | **No** | **No** | **Low** — configuration/key mismatch or unsplit text issue caught offline. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Missing/invalid `GOOGLE_API_KEY`, wrong provider/model, or dry-run validation error. |
| **Gate 2: Cost & Quota Authorization** | Review `690,697` chars, `115,627` words, `165,120` BGE-M3 proxy tokens (`17` batches × `32s` pacing = `8.53 min` pacing / `~9–10.5 min` total), confirm console tier (Free `\$0.00` est. vs Paid `~\$0.025–\$0.030` est.), official pricing, and RPM/TPM/RPD quota headroom. | **No** | **No** | **Medium** — unknown live quota exhaustion (`429`) or unexpected paid billing if tier not verified in console. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Unknown account tier, unapproved billing cap, or RPD/TPM quota insufficient for `17` batches. |
| **Gate 3: ChromaDB Live Preflight Authorization** | Read-only check against user-started `127.0.0.1:8002`: confirm heartbeat, server version, `nyayaai_legal_documents` count/dim/metadata (`800` / `3072` / `None`), and whether `nyayaai_constitution_v2` is absent. | **No** | **No** | **Low** — service unreachable or unexpected existing v2/v1 baseline mismatch. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Server unreachable, `nyayaai_legal_documents` count `!= 800`, or unexpected `nyayaai_constitution_v2` with conflicting provenance. |
| **Gate 4: Isolated v2 Collection Creation Authorization** | Execute `--create-collection-only` via `ChromaV2ClientAdapter(..., embedding_function=None)` creating empty `nyayaai_constitution_v2` with all 7 provenance fields + `hnsw:space="l2"`, followed by fresh `get_collection()` check and v1 re-check. | **No** | **Yes** (`create_collection` only, `0` vectors) | **Low** — ChromaDB `1.5.9` `configuration_json` / `hnsw:space` mismatch or accidental `DefaultEmbeddingFunction` attachment. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Missing/dropped provenance key, `hnsw.space != "l2"`, unexpected EF config, or v1 count drift. |
| **Gate 5: First 50-Chunk Canary Authorization** | Temporarily unlock `PHASE_2B_LIVE_EXECUTION_ENABLED` + `NYAYAAI_ENABLE_V2_INDEXING=true` + `--execute --max-batches 1` to embed & write Batch `1` of `17` (`50` chunks), then inspect count=`50`, dim=`3072`, finiteness, scalar metadata, lock release, and v1 intact. | **Yes** (`1` Gemini batch call, `50` chunks) | **Yes** (`50` vectors added to `nyayaai_constitution_v2`) | **Medium** — first live API spend/quota hit (`400`/`401`/`403`/`429`), silent truncation risk on long inputs, or dim mismatch. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Any `4xx` error, retry exhaustion, dim `!= 3072`, non-finite float, `count() != 50`, or v1 change. |
| **Gate 6: Remaining 751-Chunk Indexing Authorization** | Only after Gate 5 passes: resume against `nyayaai_constitution_v2` (`skipped_existing_count == 50`) to embed & write Batches `2–17` (`16` batches, `751` chunks, `32s` pacing). | **Yes** (`16` Gemini batch calls, `751` chunks) | **Yes** (`751` vectors added to `nyayaai_constitution_v2`) | **Medium** — mid-run `429` exhaustion, network drop after server write, or Schedule I (`1,596` proxy tokens) silent truncation risk if Gemini tokenizer exceeds `2,048`. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Attempt to re-embed Batch 1 IDs, retry exhaustion, `ProvenanceValidationError`, or v1 tampering signal. |
| **Gate 7: Final Integrity Verification & Lock Restoration Authorization** | Read-only check verifying `nyayaai_constitution_v2.count() == 801`, exact ID set equality (`800` source-derived + `1` synthetic Art. `238`), provenance/HNSW metadata, `3072`-dim finiteness, and `nyayaai_legal_documents` intact; restore `PHASE_2B_LIVE_EXECUTION_ENABLED = False` and unset env var. | **No** | **No** | **Low** — lock accidentally left open if restoration step skipped. | `[ ] APPROVED  [ ] REJECTED` (Approver / Timestamp) | Count `!= 801`, ID/synthetic count mismatch, provenance drift, v1 modified, or lock remains `True`. |

---

## 8. Severity-Ranked Findings

### Critical
*None.*

### High
- **H-1 — Missing `ChromaV2ClientAdapter`, Live CLI Execution Wiring, and Canary/Create-Only Flags**
  - **Evidence:** `Select-String` across `backend/app/rag/indexing/` and `backend/scripts/index_constitution_v2.py` shows `ChromaV2ClientAdapter` does not exist yet; [index_constitution_v2.py:86-98](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L86-L98) explicitly refuses `--execute` with exit code `2` and has no `--create-collection-only` (Gate 4) or `--max-batches` (Gate 5) options; `V2VectorIndexer.index_chunks()` ([v2_vector_indexer.py:923-928](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L923-L928)) also lacks a `max_batches` cap. Without `ChromaV2ClientAdapter` explicitly passing `embedding_function=None`, ChromaDB `1.5.9` attaches `DefaultEmbeddingFunction()`.
  - **Impact:** Live Gates 4, 5, and 6 cannot be executed safely as designed until adapter and CLI gating are implemented and unit-tested offline.

- **H-2 — Live ChromaDB Server Unavailable During Preflight (`127.0.0.1:8002`)**
  - **Evidence:** Read-only `chromadb.HttpClient(host="127.0.0.1", port=8002)` connection failed with `ValueError: Could not connect to a Chroma server. Are you sure it is running?`.
  - **Impact:** Server version, existing collections, live `nyayaai_legal_documents` baseline (`count`, sample dim, `metadata=None`), and `nyayaai_constitution_v2` absence remain unverified.

### Medium
- **M-1 — Unknown Gemini Account Tier, Live Quota Headroom, Official Pricing, and Exact Gemini Token Counts**
  - **Evidence:** Offline inspection of `backend/.env` cannot distinguish Free Tier vs Paid Tier or confirm RPM/TPM/RPD headroom; `google-genai==3.7.0` includes no offline Gemini tokenizer, and Developer API mode rejects `auto_truncate=False`. Schedule I (`const_v2_06548f868809b3968e9521e2`, `6,276` chars) is `1,596` BGE-M3 proxy tokens (`452` below `2,048`).
  - **Impact:** Cost and `429` exhaustion risk require user verification in Google AI Studio / Cloud Console before Gate 2; exact Gemini token count of Schedule I remains unconfirmed until approved live preflight/execution.

- **M-2 — Unpinned ChromaDB Docker Image & Implicit `output_dimensionality`**
  - **Evidence:** [docker-compose.chroma.yml:4](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/docker-compose.chroma.yml#L4) specifies `image: ghcr.io/chroma-core/chroma:latest` (risking client/server `configuration_json` drift across container pulls relative to `chromadb==1.5.9`); [embedding_service.py:39-42](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/embeddings/embedding_service.py#L39-L42) relies on `gemini-embedding-001` default dimensionality rather than passing `output_dimensionality=3072` explicitly (mitigated post-embed by `validate_embedding_vectors()`).

### Low
- **L-1 — `.env.example` / `Settings` Gap & CWD-Dependent `load_dotenv()`:** [backend/.env.example:1-8](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/.env.example#L1-L8) and [config.py:7-30](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/core/config.py#L7-L30) omit `GOOGLE_API_KEY`, `EMBEDDING_*`, `CHROMA_*`, and `NYAYAAI_ENABLE_V2_INDEXING`; `embedding_service.py:17` calls bare `load_dotenv()` without an explicit path.
- **L-2 — Single-Host Lockfile & Embed-to-Add Window:** `_ProcessFileLock` protects only the local host, leaves a stale lockfile on `SIGKILL`, and `_filter_existing_batch()` runs before `embed_documents()` rather than re-checking right before `collection.add()` (`v2_vector_indexer.py:973-987`).
- **L-3 — Working Tree Hygiene Outside Phase 2C:** `git status --short` shows pre-existing modified/untracked files outside Phase 2C (`frontend/.gitignore:42`, root untracked files `"erve amendment footnotes..."` / `"titution structural audit..."`, legacy chunker experimental scripts, modified `embedding_service.py` / `vector_retriever.py` from prior work).

---

## 9. Unresolved Dependencies

Before a follow-up preflight can return `READY FOR EXPLICIT LIVE-INDEXING APPROVAL` and advance to Gate 1:

1. **[Blocking Code Dependency — H-1]:** Implement and offline-test `ChromaV2ClientAdapter` (enforcing `embedding_function=None` on both `create_collection()` and `get_collection()`) plus Gate 4 create-only (`--create-collection-only`) and Gate 5 canary (`--max-batches`) controls in `V2VectorIndexer` and `backend/scripts/index_constitution_v2.py` — while keeping `PHASE_2B_LIVE_EXECUTION_ENABLED = False`.
2. **[Blocking Environment Dependency — H-2]:** User starts the local ChromaDB container (`127.0.0.1:8002`, e.g., `docker compose -f backend/docker-compose.chroma.yml up -d`) so Gate C read-only inspection can verify server version, `nyayaai_legal_documents` (`count`, sample dim, `metadata=None`), and `nyayaai_constitution_v2` absence.
3. **[Blocking Account Dependency — M-1]:** User verifies in Google AI Studio / Google Cloud Console whether the active project for `GOOGLE_API_KEY` is Free Tier or Paid Tier, confirms official `gemini-embedding-001` pricing, and confirms RPM/TPM/RPD quota headroom for `17` embedding requests (`~1.6–1.9 RPM`).

---

## 10. Explicit Confirmation of All Safety Restrictions

Confirmed respected throughout Phase 2C.5:
- Zero Gemini API calls (`embed_documents`, `embed_query`, `embed_content`).
- Zero Gemini `count_tokens` calls.
- Zero embeddings generated.
- Zero ChromaDB collections created, modified, updated, or deleted (`127.0.0.1:8002` checked read-only once and found unreachable).
- Zero Docker start, stop, or restart commands run.
- Zero modifications to v1 corpus, `chunks.jsonl`, `chunk_stats.json`, Python source files, test files, existing Phase 2A/2B/2C reports, or `.env`.
- Zero API key values printed or exposed.
- Zero Git staging, commits, pushes, resets, or clean operations performed.
- `PHASE_2B_LIVE_EXECUTION_ENABLED = False` preserved untouched in [v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48).

---

`NOT READY — PREFLIGHT FINDINGS REQUIRE RESOLUTION`
