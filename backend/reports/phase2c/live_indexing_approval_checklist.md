# NyayaAI Phase 2C — Stage-Gated Live Indexing Approval Checklist

- **Target Collection:** `nyayaai_constitution_v2`
- **Protected Collection:** `nyayaai_legal_documents` (`800` vectors — read-only / never touch)
- **Prerequisites:** Phase 2B.3 Read-Only Security Audit = `APPROVED FOR LIVE INDEXING REVIEW`; Phase 2C.3 Independent Corpus & Split Audit = `APPROVED FOR LIVE INDEXING APPROVAL REVIEW`

> [!IMPORTANT]
> **Sequential Gate Policy:** Approvals are **strictly per-gate**. Approving Gate 1 or Gate 4 does **NOT** authorize Gate 5 (first batch) or Gate 6 (remaining batches). Every gate must be verified and explicitly signed off before advancing.

---

## Gate 1 — Gemini API Usage Authorization

**Scope:** Authorize using Google Gemini `gemini-embedding-001` (`3072` dimensions) exclusively for the offline-validated `801` chunks (`800` source-derived + `1` synthetic Article `238` record) of `chunks.jsonl`.

- [ ] Confirm `.env` has `EMBEDDING_PROVIDER=gemini`, `EMBEDDING_MODEL_NAME=gemini-embedding-001`, and a valid `GOOGLE_API_KEY` (without printing secret values).
- [ ] Confirm offline `dry_run` CLI (`python scripts/index_constitution_v2.py`) reports `0` duplicates, `17` batches, and `validation_errors: []`.
- [ ] **Resolved Oversized-Chunk Verification (Phase 2C.2 / 2C.3):** Confirm former oversized Appendix I parent `const_v2_0d042a88bafa3438bd05eed7` is absent from `chunks.jsonl` and replaced by the 4 audited legal-aware child chunks (`<= 1,052` BGE-M3 proxy tokens each), mitigating silent Developer API truncation (`auto_truncate=False` is unsupported in `google-genai==3.7.0` Developer API mode).
- [ ] Verify offline token preflight confirms `0` chunks exceed the `1,800`-token safety ceiling or `2,048` limit (`1,596` max BGE-M3 proxy tokens on Schedule I `const_v2_06548f868809b3968e9521e2`; max Article chunk `368` proxy tokens) — noting that **BGE-M3 counts are offline proxy estimates, NOT exact Gemini token counts**.
- [ ] **Abort Trigger:** Wrong `EMBEDDING_PROVIDER`, missing key, or any chunk exceeding `2,048` tokens.

**Gate 1 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 2 — Expected API Cost & Quota Sign-Off (Estimates)

**Scope:** Acknowledge estimated token consumption, runtime pacing, and billing/quota exposure prior to making any API request.

- [ ] Review measured/estimated volume: `690,697` chars / `115,627` words -> **`165,120` offline BGE-M3 SentencePiece proxy tokens** (**proxy estimate, NOT exact Gemini token counts**; plan for `~165,120–190,000` estimated Gemini tokens with tokenizer variance; max chunk `1,596` BGE-M3 proxy tokens) across **`17` batch requests** (`batch_size=50`: `16 × 50` + `1 × 1`).
- [ ] Confirm active Gemini API tier: `[ ] Free Tier (est. \$0.00)` OR `[ ] Paid Tier (est. ~\$0.025–\$0.030 at ~\$0.15/1M tokens)`.
- [ ] Verify current Google AI Studio / Cloud quota headroom covers `17` requests at `~1.6–1.9 RPM` (`16` gaps × `32s` = `8.53 min` pacing -> `~9–10.5 min` total runtime) and `~12,500` TPM peak.
- [ ] **Abort Trigger:** Quota unknown, paid billing cap not approved, or RPD limit already near exhaustion.

**Gate 2 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 3 — Live ChromaDB Connection & Read-Only Pre-Flight

**Scope:** Verify Docker container `nyayaai-chromadb` on `127.0.0.1:8002` and confirm baseline state of `nyayaai_legal_documents` via **read-only** inspection only.

- [ ] Start/verify container `nyayaai-chromadb` (`127.0.0.1:8002`) with volume `nyayaai_chroma_data`; confirm `client.heartbeat()` succeeds.
- [ ] Read-only verify `nyayaai_legal_documents.count() == 800`, sample vector dimension `== 3072`, and `metadata == None`.
- [ ] Read-only `list_collections()` check: confirm whether `nyayaai_constitution_v2` is absent (clean fresh start) or an interrupted partial collection with matching 8-key provenance.
- [ ] **Abort Trigger:** `nyayaai_legal_documents` count `!= 800`, connection failure, or unexpected `nyayaai_constitution_v2` collection with `metadata=None` / conflicting provenance.

**Gate 3 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 4 — Creation of Isolated Collection `nyayaai_constitution_v2`

**Scope:** Authorize creating `nyayaai_constitution_v2` via `ChromaV2ClientAdapter(..., embedding_function=None)` with zero vectors written yet.

- [ ] Confirm `ChromaV2ClientAdapter` passes `embedding_function=None` to both `create_collection()` and `get_collection()`.
- [ ] Confirm collection creation persists all 7 provenance fields (`embedding_provider="gemini"`, `embedding_model="gemini-embedding-001"`, `embedding_dimension=3072`, `corpus_version="Constitution v2"`, `chunker_version="v2"`, `source="constitution.pdf"`, `distance_metric="l2"`) + `hnsw:space="l2"`.
- [ ] Confirm immediate post-create fresh `get_collection("nyayaai_constitution_v2", embedding_function=None)` validates metadata + `configuration_json` (`hnsw.space == "l2"`) cleanly and `count() == 0`.
- [ ] Re-verify read-only `nyayaai_legal_documents.count() == 800`.
- [ ] **Abort Trigger:** Any metadata field missing/dropped, `configuration_json` HNSW space != `l2`, or `embedding_function` registered unexpectedly.

**Gate 4 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 5 — First Embedding Batch (Canary: Batch 1 of 17, `50` Chunks)

**Scope:** Authorize embedding and writing **ONLY Batch 1 (`50` chunks)** into `nyayaai_constitution_v2`, then pause for inspection before approving remaining batches.

- [ ] Unlock `PHASE_2B_LIVE_EXECUTION_ENABLED` and set `NYAYAAI_ENABLE_V2_INDEXING=true` in the execution shell only.
- [ ] Run Batch 1 (`50` chunks) and confirm `_ProcessFileLock` acquires and releases cleanly.
- [ ] Verify post-canary state via fresh `get_collection()`:
  - `nyayaai_constitution_v2.count() == 50`
  - Sampled embeddings have exact dimension `3072` and finite floats
  - Sampled metadata contains scalar fields + `chunk_id` + boolean `is_synthetic`
  - `nyayaai_legal_documents.count() == 800` (completely untouched)
- [ ] **Abort Trigger:** `400`/`401`/`403` error, dimension `!= 3072`, non-finite values, or unexpected count/metadata mismatch.

**Gate 5 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 6 — Remaining Batch Execution (Batches 2–17, `751` Chunks)

**Scope:** Authorize resuming against `nyayaai_constitution_v2` to embed and index the remaining `751` chunks across Batches 2–17 (`16` new batches: `15 × 50` + `1 × 1`, `pace_seconds=32`).

- [ ] Explicitly confirm Gate 5 canary passed before starting Batch 2–17 resume run.
- [ ] Verify resume output shows `skipped_existing_count == 50` (Batch 1 NOT re-embedded) and `indexed_count == 751` across `16` new batches.
- [ ] Monitor bounded retry/backoff logs if transient `429`/`503` errors occur; stop immediately on permanent errors or provenance drift.
- [ ] Confirm `_ProcessFileLock` is released cleanly (`not lock_path.exists()`).
- [ ] **Abort Trigger:** Any batch attempting to re-embed Batch 1 IDs, retry exhaustion, `ProvenanceValidationError`, or v1 tampering signal.

**Gate 6 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Gate 7 — Final Collection Integrity Verification & Lock Restoration

**Scope:** Final read-only audit of both collections and restoration of safety locks immediately after indexing completes.

- [ ] Verify `nyayaai_constitution_v2.count() == 801` and exact ID set equality against the approved `801`-chunk JSONL corpus.
- [ ] Verify exact record breakdown: `1` chunk with `is_synthetic == True` (Article `238` explanatory record) and `800` chunks with `is_synthetic == False`.
- [ ] Verify fresh `get_collection()` metadata retains all 7 provenance fields + `hnsw:space="l2"` + `configuration_json` consistency and `3072`-dim finite embeddings.
- [ ] Verify `nyayaai_legal_documents.count() == 800` and `metadata == None` (zero impact on v1).
- [ ] Unset `NYAYAAI_ENABLE_V2_INDEXING` in shell and restore `PHASE_2B_LIVE_EXECUTION_ENABLED = False` so accidental live re-runs remain blocked.

**Gate 7 Decision:** `[ ] APPROVED  [ ] REJECTED` — **Approver / Timestamp:** `____________________`

---

## Overall Live-Indexing Go / No-Go Sign-Off

| Stage | Target State | Decision | Approver | Date/Time |
|---|---|---|---|---|
| Design & Audit Review (Pre-Gate) | Phase 2B.3 + Phase 2C.3 Audited + Phase 2C Reconciled | **READY FOR MANUAL REVIEW** | — | — |
| Gates 1–4 (API, Cost/Quota, Chroma, Collection) | Safe empty `nyayaai_constitution_v2` verified | `[ ] GO  [ ] NO-GO` | | |
| Gate 5 (Canary 50 Chunks) | `50` vectors verified, `0` errors | `[ ] GO  [ ] NO-GO` | | |
| Gates 6–7 (Full `801` Chunks & Relock) | `801` v2 + `800` v1 untouched + locked | `[ ] COMPLETE` | | |
