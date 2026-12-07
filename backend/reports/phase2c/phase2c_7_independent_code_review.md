# NyayaAI — Phase 2C.7: Independent Read-Only Code Review of `ChromaV2ClientAdapter` & Canary Controls

- **Audit Scope:** Phase 2C.6 implementation ([chroma_v2_adapter.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py), [v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py), [\_\_init\_\_.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/__init__.py), [index_constitution_v2.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py), [test_v2_vector_indexer.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_v2_vector_indexer.py), [phase2c_6_adapter_canary_implementation.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_6_adapter_canary_implementation.md), [live_indexing_approval_checklist.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md))
- **Branch:** `feature/constitution-audit-v2` (base commit `88cd0ce`)
- **Audit Mode:** Strictly read-only adversarial code inspection, offline mock probes, and offline test execution
- **Internal Locks Verified:** `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48)), `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:56](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L56))
- **Final Verdict:** `NOT APPROVED — FINDINGS REQUIRE REMEDIATION`
  *(Note: Even after remediation and approval for review, review approval is **not** authorization to execute live indexing.)*

---

## 1. Executive Summary

Independent adversarial verification of the Phase 2C.6 implementation confirms that the core safety architecture — `embedding_function=None` enforcement, v1 `nyayaai_legal_documents` rejection before client calls, 7-field + `hnsw:space` + `configuration_json` validation, collection-creation-only non-writing enforcement, canary `max_batches` capping, idempotent resume, and dual execution locks — is **sound and well-tested (`100 passed` offline)**.

However, adversarial inspection and offline mock probes identified **three Medium code findings (`M-1`, `M-2`, `M-3`)** and **three Low maintainability/operational findings (`L-1`, `L-2`, `L-3`)**:
1. **`M-1`:** `ChromaV2ClientAdapter` and CLI `--execute` permit non-v2 collection names other than `nyayaai_constitution_v2` (unlike `create_v2_collection_only()` and CLI `--create-collection-only`).
2. **`M-2`:** Lazy factory calls `_build_live_chroma_adapter()` and `_build_live_embedding_service()` in `index_constitution_v2.py` execute outside `try/except`, causing unhandled `ValueError` stack traces (e.g., if `GOOGLE_API_KEY` is missing) instead of clean error messages and exit code `2`.
3. **`M-3`:** `ChromaV2ClientAdapter` has dead `_is_connection_error()` branches that wrap **every** non-`NotFound` / non-`AlreadyExists` exception (including `TypeError`) into `ChromaConnectionError`, masking programming bugs.

Because Audit A criterion 4 and Audit D criterion 8 failed cleanly under adversarial probes, Phase 2C.6 requires targeted remediation (`M-1`–`M-3`) before approval for live-indexing review.

---

## 2. Audit A — Chroma Adapter (`chroma_v2_adapter.py`)

| # | Audit Requirement | Result | Code Evidence & Adversarial Verification |
|---|---|---|---|
| 1 | No import-time ChromaDB connections | **PASS** | Zero top-level `chromadb` imports; `chromadb` imported lazily inside `_default_http_client_factory()` ([chroma_v2_adapter.py:39-43](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L39-L43)). `test_17` AST + subprocess probe confirmed `HttpClient` is never invoked on import or `__init__`. |
| 2 | `embedding_function=None` on every create/get | **PASS** | `get_collection()` passes `embedding_function=None` ([line 205](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L205)); `create_collection()` passes `embedding_function=None` ([line 239](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L239)) (`test_18`). |
| 3 | v1 rejection occurs before any client call | **PASS** | Both `get_collection()` ([line 202](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L202)) and `create_collection()` ([line 232](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L232)) invoke `validate_target_collection_name(name)` before `_get_client()` (`test_19`). |
| 4 | Target collection restricted to `nyayaai_constitution_v2` | **FAIL (`M-1`)** | `validate_target_collection_name()` rejects v1 and invalid syntax, **not** arbitrary third collection names. Adversarial Probe 1 confirmed `adapter.create_collection("nyayaai_unexpected_other_v2", metadata=...)` succeeded (`PROBE1_ADAPTER_ALLOWS_NON_V2_NAME: nyayaai_unexpected_other_v2`). |
| 5 | All 7 provenance fields validated | **PASS** | `validate_collection_provenance()` validates all 7 provenance keys on pre-create ([line 233](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L233)) and handle verification ([lines 186–191](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L186-L191)). |
| 6 | `hnsw:space` validated | **PASS** | Checked via `validate_collection_provenance()` ([v2_vector_indexer.py:331,369-373](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L331-L373); `test_20`). |
| 7 | Fresh server metadata retrieved after creation | **PASS** | `create_collection()` returns `self.get_collection(target, validate_provenance=True, check_sample_dimension=False)` ([lines 252–256](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L252-L256); `test_20` dropped-metadata check). |
| 8 | Configuration metadata mismatch rejected | **PASS** | `_validate_returned_handle()` passes `collection_configuration=getattr(collection, "configuration_json", None)` ([line 190](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L190)) to `validate_collection_provenance()`. |
| 9 | Connection errors handled safely | **PARTIAL (`M-3`)** | Connection errors raise `ChromaConnectionError` cleanly, **but** dead `if _is_connection_error(exc): ... raise ChromaConnectionError` branches ([lines 124–130, 139–145, 153–159, 207–217, 244–250](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L124-L159)) catch all unexpected errors identically (Probe 2 confirmed `TypeError` is masked as `ChromaConnectionError`). |
| 10 | Existing incompatible collections never overwritten | **PASS** | `_is_already_exists_error` re-raises at [lines 242–243](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L242-L243); adapter has no delete, reset, or update methods (`test_23`). |

---

## 3. Audit B — Collection-Only Mode (`v2_vector_indexer.py:946-1004`)

| # | Audit Requirement | Result | Code Evidence |
|---|---|---|---|
| 1 | Cannot insert documents | **PASS** | `create_v2_collection_only()` never calls `collection.add()` (`test_22`: `add_calls == []`, `existing_count == 0`). |
| 2 | Cannot generate embeddings | **PASS** | Does not require, inspect, or call `self.embedding_service` (`test_22`: `emb.calls == []`). |
| 3 | Validates provenance before creation | **PASS** | `_provenance` validated at construction (`V2EmbeddingProvenance.__post_init__`), and adapter `create_collection()` validates metadata pre-call ([chroma_v2_adapter.py:233](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L233)). |
| 4 | Checks collection metadata after creation | **PASS** | Executes `_refresh_and_validate_collection(target, check_sample_dim=False)` at [line 981](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L981) and verifies `isinstance(persisted_metadata, dict)` at [lines 991–995](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L991-L995) (`test_24`). |
| 5 | Existing compatible collection behavior safe | **PASS** | Runs `_refresh_and_validate_collection(target, check_sample_dim=True)` ([line 973](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L973)), returning `created=False, already_existed=True` without writes (`test_23`). |
| 6 | Existing incompatible collection fails closed | **PASS** | Incompatible metadata/`hnsw:space` raises `ProvenanceValidationError` from `_refresh_and_validate_collection()` with zero mutations (`test_23`). |
| 7 | Cannot bypass internal execution lock | **PASS** | Enforces `assert_live_execution_authorized(execute=execute)` at [line 956](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L956) and exact `target == DEFAULT_V2_COLLECTION` at [lines 958–961](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L958-L961) (`test_22`, `test_24`). |

---

## 4. Audit C — Canary and Resume Safety (`v2_vector_indexer.py:1006-1116`)

| # | Audit Requirement | Result | Adversarial Code-Path Analysis |
|---|---|---|---|
| 1 | `max_batches=1` cannot process `> 50` chunks | **PASS (`L-1` note)** | With `batch_size=50` (default), `batch_candidates = remaining[start : start + 50]` has `len <= 50` ([line 1057](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1057)), `batches_executed` increments to `1` ([line 1088](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1088)), and the next iteration hits `if validated_max_batches is not None and batches_executed >= validated_max_batches: break` ([lines 1054–1055](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1054-L1055)). *(Note L-1: if caller sets `--batch-size > 50`, batch size controls chunks/batch.)* |
| 2 | `max_batches=2` cannot process `> 100` chunks | **PASS (`L-1` note)** | Loop breaks when `batches_executed == 2` (`<= 100` chunks at `batch_size=50`; `test_26`). |
| 3 | Invalid values, including booleans, rejected | **PASS** | `_validate_max_batches()` ([lines 254–259](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L254-L259)) checks `isinstance(max_batches, bool) or not isinstance(max_batches, int) or max_batches <= 0` before authorization or I/O (`test_25`). |
| 4 | Batch failure prevents later batches | **PASS** | Any non-retryable or retry-exhausted error in `_embed_batch_with_retry()` (`line 1066`) or `collection.add()` (`line 1075`) propagates out of the `for` loop immediately (`test_27`). |
| 5 | Resume cannot duplicate IDs | **PASS** | Pre-loop `_filter_existing_batch(collection, prepared)` ([line 1046](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1046)) + per-batch `_filter_existing_batch` ([line 1061](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1061)) filter already-stored IDs (`test_26`, `test_27`). |
| 6 | Existing IDs rechecked before insertion | **PASS (`L-3` note)** | Rechecked at `line 1061` prior to `_embed_batch_with_retry()`. Not rechecked *after* `embed_documents()` right before `collection.add()` (`line 1075`), which is safe under single-writer `_ProcessFileLock` unless bypassed out-of-band. |
| 7 | Provenance validated before every batch | **PASS** | `_refresh_and_validate_collection(target)` runs pre-embed (`line 1060`), pre-write (`line 1074`), and post-loop (`line 1097`). |
| 8 | Remaining chunk counts accurate | **PASS** | `remaining_chunks_count = max(0, len(prepared) - skipped_count - indexed_count)` ([line 1104](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1104)): `test_27` verified `801 -> 50 indexed / 751 remaining` -> resume `50 skipped / 751 indexed / 0 remaining`. |
| 9 | No unnecessary pacing after final processed batch | **PASS** | Guard at [lines 1090–1095](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L1090-L1095) checks `batches_executed < validated_max_batches`, skipping sleep after canary batch `1` (`test_26`: `sleeps == []`). |
| 10 | Lock cleanup works on exceptions | **PASS** | `_ProcessFileLock.__exit__` ([lines 694–709](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L694-L709)) closes descriptor and unlinks lockfile while preserving exceptions (`test_12`). |
| 11 | Concurrent process behavior safe within documented limits | **PASS (`L-3` note)** | Local OS `O_CREAT | O_EXCL` atomic lock blocks second local writer (`test_12b`); cross-host writers and `SIGKILL` recovery remain documented limitations. |

**Adversarial Canary Continuation Check (Retries / Resume / Exceptions):**
- `_embed_batch_with_retry()` ([lines 933–944](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L933-L944)) retries only the single active batch (`batch_idx = 1`); if attempt `k <= 5` succeeds, `batches_executed` becomes `1`, loop advances to `batch_idx = 2`, and `batches_executed >= 1` breaks immediately without processing batch `2`.
- If retries exhaust or `collection.add()` fails, the exception exits `index_chunks()`, releasing `_ProcessFileLock`; a canary cannot spill into batches `2–17`.

---

## 5. Audit D — CLI Safety (`scripts/index_constitution_v2.py`)

| # | Audit Requirement | Result | Code Evidence |
|---|---|---|---|
| 1 | Execution modes mutually exclusive | **PASS** | `mode_group = parser.add_mutually_exclusive_group()` defines `--dry-run`, `--create-collection-only`, `--execute` ([lines 102–120](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L102-L120)). |
| 2 | Invalid flag combinations fail safely | **PASS** | `_validate_cli_options()` ([lines 124–134](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L124-L134)) rejects `--max-batches` outside `--execute`, `--max-batches <= 0`, empty `--chroma-host`, and out-of-range `--chroma-port` with exit code `2` (`test_29`). |
| 3 | `--create-collection-only` cannot index documents | **PASS** | Branch ([lines 160–216](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L160-L216)) constructs `V2VectorIndexer` without `embedding_service` and invokes `create_v2_collection_only(execute=True)` only (`test_29`). |
| 4 | `--max-batches` respected end-to-end | **PASS** | Forwarded to `indexer.index_chunks(..., max_batches=args.max_batches)` at [line 254](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L254) (`test_29`). |
| 5 | CLI execution lock cannot be bypassed | **PASS** | Both `--create-collection-only` (`line 169`) and `--execute` (`line 220`) call `assert_live_execution_authorized(execute=True)` reading `PHASE_2B_LIVE_EXECUTION_ENABLED` + `os.environ` (`test_16`, `test_29`). |
| 6 | `CLI_LIVE_CLIENT_WIRING_ENABLED=False` respected | **PASS** | Constant `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([line 56](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L56)) refuses un-injected execution (`exit 2`, `"refusing to fall back to dry-run"`, [lines 176–181, 228–233](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L176-L233); `test_16`). |
| 7 | `--dry-run` remains offline | **PASS** | Default path ([lines 281–317](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L281-L317)) invokes `dry_indexer.dry_run()` only (`test_14`, `test_16`). |
| 8 | Invalid inputs produce meaningful exit codes | **PARTIAL (`M-2`, `M-1`)** | Bad CLI args/files return exit `2`, **but**: (a) `_build_live_chroma_adapter()` (`lines 182–186, 235–239`) and `_build_live_embedding_service()` (`line 241`) run **outside** `try/except`, so missing `GOOGLE_API_KEY` or invalid adapter setup raises an uncaught `ValueError` traceback instead of exit code `2` (Probe 3: `PROBE3_UNCAUGHT_EXCEPTION: ValueError GOOGLE_API_KEY is not configured.`); (b) `--execute` does not restrict `--target-collection` strictly to `nyayaai_constitution_v2` (unlike `--create-collection-only` at `line 161`). |
| 9 | No live mode executed during audit | **PASS** | Zero live CLI invocations performed; only `--dry-run` and mocked subprocess lock/flag failures executed. |

---

## 6. Audit E — Regression and Integrity Verification

- **Four Offline Test Suites (`pytest --noconftest tests/test_v2_vector_indexer.py tests/test_constitution_chunker_v2.py tests/test_audit_constitution.py tests/test_retrieval_evaluation_v2.py -v`):**
  - **`100 passed` in `72.46s` (`0` failed, `0` skipped)**:
    - `tests/test_v2_vector_indexer.py`: `62 passed`
    - `tests/test_constitution_chunker_v2.py`: `19 passed`
    - `tests/test_audit_constitution.py`: `11 passed`
    - `tests/test_retrieval_evaluation_v2.py`: `8 passed`
- **Corpus & Dry-Run Integrity (`chunks.jsonl` / `chunk_stats.json` / `V2VectorIndexer().dry_run()`):**
  - Verified exact output: `801` total chunks (`chunk_stats["total_chunks"] == 801`), `800` source-derived, `1` synthetic Article `238` explanatory record, `17` batches (`batch_size=50`), `validation_errors == []`.
- **Artifact Immutability (`git status --short`):**
  - Zero modifications to historical Phase 2A benchmark artifacts (`eval_results_detailed.json`, `eval_summary.json`, `comparison_report.md`, `q59_relevance_baseline.json`, `constitution_eval_v1.json`) or v1 corpus.

---

## 7. Severity-Ranked Findings

### Critical
*None.*

### High
*None.*

### Medium

- **M-1 — Target Collection Restriction Missing in `ChromaV2ClientAdapter` and CLI `--execute`**
  - **Locations:** [chroma_v2_adapter.py:202,232](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L202-L232), [index_constitution_v2.py:218-255](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L218-L255)
  - **Evidence:** While `V2VectorIndexer.create_v2_collection_only()` and CLI `--create-collection-only` strictly enforce `target == "nyayaai_constitution_v2"`, `ChromaV2ClientAdapter` (`get_collection`/`create_collection`) and CLI `--execute` only run `validate_target_collection_name()`, allowing arbitrary non-v1 names such as `"nyayaai_unexpected_other_v2"` (reproduced in Probe 1).
  - **Required Remediation:** Restrict `ChromaV2ClientAdapter` (defaulting `allowed_target: str = DEFAULT_V2_COLLECTION` or explicit exact-target check matching `nyayaai_constitution_v2`) and require `--target-collection == nyayaai_constitution_v2` in CLI `--execute` (or remove non-v2 targets unless explicitly parameterized for isolated unit tests via `V2VectorIndexer`).

- **M-2 — Uncaught Live Factory Exceptions in `index_constitution_v2.py`**
  - **Locations:** [index_constitution_v2.py:182-186](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L182-L186), [index_constitution_v2.py:234-242](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L234-L242)
  - **Evidence:** When `CLI_LIVE_CLIENT_WIRING_ENABLED=True` and `embedding_service` / `chroma_client` are omitted, `_build_live_chroma_adapter()` and `_build_live_embedding_service()` run outside the surrounding `try/except` blocks. Probe 3 confirmed that a missing `GOOGLE_API_KEY` (`EmbeddingService` raising `ValueError`) crashes `main()` with an uncaught traceback instead of printing `ERROR: ...` and returning exit code `2`.
  - **Required Remediation:** Move client factory construction inside the guarded `try/except` blocks in both `--create-collection-only` and `--execute`, returning exit code `2` cleanly on configuration/dependency errors (`ValueError`, `ImportError`, `ChromaConnectionError`), and add an offline unit test covering missing-key CLI handling.

- **M-3 — Overly Broad Exception Wrapping (`ChromaConnectionError`) in `chroma_v2_adapter.py`**
  - **Locations:** [chroma_v2_adapter.py:124-130, 139-145, 153-159, 207-217, 244-250](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/chroma_v2_adapter.py#L124-L250)
  - **Evidence:** Each `except Exception as exc:` block checks `if _is_connection_error(exc): raise ChromaConnectionError(...)`, and in the fallthrough immediately raises `ChromaConnectionError` anyway — making `_is_connection_error()` dead logic and masking non-transport programming errors (`TypeError`, `AttributeError`, unexpected SDK assertions) as network outages (reproduced in Probe 2: `TypeError` mapped to `ChromaConnectionError`).
  - **Required Remediation:** Raise `ChromaConnectionError` only when `_is_connection_error(exc)` (or known `httpx`/`httpcore`/`chromadb` transport failure) matches; let `ChromaCollectionNotFoundError` / already-exists checks handle domain states cleanly and allow genuine `TypeError`/`AttributeError` defects to propagate rather than disguising them as ChromaDB connection failures. Add an offline regression test confirming `TypeError` is not swallowed as `ChromaConnectionError`.

### Low

- **L-1 — Configurable `--batch-size` Could Exceed `50` Chunks per Canary Batch:** `V2VectorIndexer` and CLI expose `--batch-size` (default `50`), so `max_batches=1` limits batches rather than hard-capping `50` chunks if an operator explicitly passes `--batch-size 200`. Consider warning or enforcing `batch_size <= 50` during canary runs.
- **L-2 — Checklist & Report Minor Sync Items:** [live_indexing_approval_checklist.md:105](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/live_indexing_approval_checklist.md#L105) should also remind the operator to restore `CLI_LIVE_CLIENT_WIRING_ENABLED = False` alongside `PHASE_2B_LIVE_EXECUTION_ENABLED = False` at Gate 7; [phase2c_6_adapter_canary_implementation.md:7](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/phase2c/phase2c_6_adapter_canary_implementation.md#L7) cites line `55` for `CLI_LIVE_CLIENT_WIRING_ENABLED = False` instead of actual line `56`.
- **L-3 — Documented Single-Host Lock & `SIGKILL` Residue:** `_ProcessFileLock` guards one host only and requires manual stale lock removal after `SIGKILL`; `_filter_existing_batch` does not re-check after `embed_documents()`.

---

## 8. Audit F — Approval Gate Readiness & Unresolved Dependencies

Current code is **not yet approved** for live-indexing approval review due to `M-1`, `M-2`, and `M-3`. Once those three Medium fixes (plus offline tests) pass remediation review, the remaining external/operational prerequisites before Gate 1 live authorization are:

1. **ChromaDB Service Availability:** Local ChromaDB at `127.0.0.1:8002` must be started by the user and verified read-only (server version, `nyayaai_legal_documents` count/dim/`metadata=None`, and `nyayaai_constitution_v2` absence).
2. **Gemini Quota & Billing Verification:** User must confirm in Google AI Studio / Google Cloud Console whether the `GOOGLE_API_KEY` project is Free Tier or Paid Tier, verify current pricing, and confirm RPM/TPM/RPD quota headroom for `17` embedding requests (`~1.6–1.9 RPM`).
3. **Exact Gemini Token Counts Unavailable Offline:** Offline `BAAI/bge-m3` proxy counts (`165,120` total; max `1,596` on Schedule I `const_v2_06548f868809b3968e9521e2`) remain estimates rather than exact server-side Gemini token counts, while `auto_truncate=False` is unsupported in `google-genai==3.7.0` Developer API mode.
4. **Concurrency & Recovery Risks:** Single-host `_ProcessFileLock` limitations, `SIGKILL` stale-lock manual recovery, and non-retried `collection.add()` drop recovery procedures remain active operational constraints.

---

## 9. Confirmation of Read-Only Safety Restrictions

Verified throughout Phase 2C.7:
- Zero Gemini API or `count_tokens` calls made.
- Zero embeddings generated.
- Zero ChromaDB server connections, collection creations, document insertions, updates, or deletions performed.
- Zero Docker start/stop/restart commands run.
- Zero `.env`, source code, test, corpus, or existing report edits performed.
- Zero Git staging, commits, pushes, resets, or clean operations performed.
- Both execution locks remain untouched and `False`: `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, `CLI_LIVE_CLIENT_WIRING_ENABLED = False`.

---

`NOT APPROVED — FINDINGS REQUIRE REMEDIATION`
