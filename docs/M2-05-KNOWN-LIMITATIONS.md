# M2-05 Known Limitations & Open Owner Gates (Updated M2-05.2)

## Blocked External / Infrastructure Items
1. **GHCR ChromaDB image pull failure:** `ghcr.io/chroma-core/chroma@sha256:1e0b73a1...` redirects to `pkg-containers.githubusercontent.com` (`185.199.111.154:443`), where both `docker pull` and `docker manifest inspect` fail with `EOF` / `wsarecv` connection reset. Docker Hub's `chromadb/chroma:1.0.0` manifest (`sha256:19dd8733...`) is reachable, but differs in digest and was **not** substituted without owner approval and compatibility testing. Live HTTP testing ran against local `chromadb 1.5.9` `chroma.exe` separately.
2. **IPC (1860) PDF blocked by portal HTML gate:** Automated fetches from `indiacode.nic.in` return a `6,818`-byte HTML page (no bypass attempted); `mha.gov.in` returned `404`. `ipc_1860` remains `source_missing` (`chunk_count=0`). A dedicated IPC section-boundary parser is not yet implemented pending official PDF inspection.

## Pending Owner Decisions / Authorizations
3. **Full-corpus Gemini embedding indexing not yet executed:** Capacity/cost report completed (`1,251` total chunks, est. `$0.0365–$0.0530` total @ `$0.15/1M` tokens). Both execution locks remain `False`. Single-chunk check needed for `const_v2_06548f868809b3968e9521e2` (`6,276` chars — borderline vs `2,048`-token limit under `chars ÷ 3` heuristic). No `nyayaai_chroma_data` Docker volume is currently mounted on this engine (only the `2026-12-07` cold backup archive exists on disk).
4. **Human legal review pending:** All `9` candidate queries in `m205_multilingual_eval_candidates.json` remain `candidate_pending_human_review` (stored under gitignored `/backend/data/evaluation/`).
5. **Other PostgreSQL tests on reused volumes:** `test_postgres_concurrent_claim_and_skip_locked_recovery` is now isolated and self-cleaning (verified on both dirty `nyaya_m205_db` and fresh `nyaya_m205_clean`); other legacy PG tests (`leader_lock`, `leadership_loss`, `od21_key_rotation`, `test_m204_document_pipeline.py`) were not modified and still leave inserted rows unless run against a disposable DB.

## Deferred / Preserved State
6. **BNSS (2023) deferred:** Deferred by owner decision to a later milestone (PDF in `backend/data/legal_docs/` left untouched).
7. **BGE-M3 deferred:** Deferred by owner decision; Gemini `gemini-embedding-001` is primary.
8. **Local dev DB preserved:** `localhost:5432/nyayaai_db` (`PostgreSQL 19.0`) remains at additive revision `a8d3f1c9e4b2` per owner approval (zero data dropped).
9. **Pre-existing staged Git entries:** `111` unrelated staged entries remain intact in the Git index; never run plain `git commit` or `git add .`.
