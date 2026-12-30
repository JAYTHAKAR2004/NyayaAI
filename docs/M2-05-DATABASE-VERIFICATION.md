# M2-05 Database Verification (Updated M2-05.2)

## 1. Local Development PostgreSQL — Preserved Untouched
- **Target:** `localhost:5432/nyayaai_db` (`PostgreSQL 19.0 on x86_64-windows`)
- **Owner decision:** **Preserve revision `a8d3f1c9e4b2`** (zero downgrade, reset, or modification).
- **Verified state (read-only):** `13` tables, `users=2`, all other tables `0`, `ALEMBIC_VERSION=[('a8d3f1c9e4b2',)]`.

## 2. Isolated PostgreSQL 16 Verification (`127.0.0.1:15435`)
- **M2-05 (prior verified):** `PostgreSQL 16.16`, Alembic `upgrade head` → `downgrade c4a9e2b7d103` → `upgrade head` (`u1=0 d1=0 u2=0`), final `a8d3f1c9e4b2 (head)` — **PASS**.
- **SQLite migration roundtrip (`test_m205_hybrid_rag.py` + `test_document_storage_migration.py`):** **PASS**.
- **M2-05.1 `verify_pg16_m205.py` (`LegalSource`/`RetrievalIndexVersion` CHECK/UNIQUE/FK CRUD):** **PASS** (`VERIFY_PG_EXIT=0`, `PG_CRUD_AND_CONSTRAINTS_OK=True`).
  - `PG_TABLES` (13): `alembic_version`, `complaints`, `conversations`, `document_storage_intents`, `documents`, `legal_assessments`, `legal_provisions`, `legal_sources`, `message_citations`, `messages`, `retrieval_index_versions`, `storage_blobs`, `users`
  - `LS_INDEXES`: `ix_legal_sources_doc_type_status`, `ix_legal_sources_document_type`, `ix_legal_sources_source_key`
  - `RIV_INDEXES`: `ix_retrieval_index_source_kind_status`, `ix_retrieval_index_versions_source_id`
  - `RIV_FKS`: `[(['source_id'], 'legal_sources', ['id'])]`
  - `LS_CHECKS`: `ck_legal_sources_chunk_count_nonneg`, `ck_legal_sources_ingestion_status`
  - `RIV_CHECKS`: `ck_retrieval_index_chunk_count_nonneg`, `ck_retrieval_index_kind`, `ck_retrieval_index_status`

## 3. M2-05.2 Concurrency Test Isolation Fix
- **Root cause (discovered in M2-05.1):** `test_postgres_concurrent_claim_and_skip_locked_recovery` previously failed on the reused persistent volume `nyayaai-m205-verify_m205_postgres_data` (`AssertionError: assert UUID('bf7af99b-562a-4c60-8d3c-9bf3f2effa9a') == UUID('b1e72753-4e14-483a-980d-4eb1f79724c2')`) because the database held `10` accumulated rows from prior runs (starting at `created_at = 2026-12-30 04:29:28.494243+00`), and the test neither excluded pre-existing active/stale IDs nor cleaned up rows it inserted.
- **Fix applied in [test_document_worker_v2.py](../backend/tests/test_document_worker_v2.py) (zero production code modified):**
  - Preserved `recover_one_stale_job()` production semantics untouched (reuses its existing `exclude_ids: frozenset[UUID]` parameter).
  - Snapshots pre-existing `processing`/`queued` document IDs before seeding, uses unique UUID PKs and `_seed_user()` email, passes `exclude_ids=preexisting_ids`, and deletes strictly its own created `documents`/`users` rows in `finally`.
  - Added regression test `test_postgres_skip_locked_recovery_ignores_preexisting_stale_rows` confirming an older sentinel stale row (2 hours old) and a `FOR UPDATE`-locked row are both skipped while only the unlocked target row is recovered.
- **Dirty reused DB verification (`nyaya_m205_db`, zero pre-existing records deleted):**
  - `DIRTY_DB_DOCS_BEFORE=10` → **`2 passed, 15 deselected in 0.67s`** → `DIRTY_DB_DOCS_AFTER=10` (`DIRTY_ISOLATION_EXIT=0`).
- **Fresh disposable DB verification (`nyaya_m205_clean`, dropped after run):**
  - `alembic upgrade head` (empty → `a8d3f1c9e4b2`) succeeded.
  - **`7 passed, 19 deselected in 1.69s`** (`CLEAN_PG_ADMISSION_EXIT=0`, `CLEAN_DB_DROPPED=True`):
    1. `test_postgres_advisory_leader_lock_mutual_exclusion` — **PASS**
    2. `test_postgres_leadership_loss_via_terminated_backend` — **PASS**
    3. `test_postgres_concurrent_claim_and_skip_locked_recovery` — **PASS**
    4. `test_postgres_skip_locked_recovery_ignores_preexisting_stale_rows` — **PASS** *(new regression test)*
    5. `test_postgres_od21_key_rotation_cas_rollback_and_cancellation` — **PASS**
    6. `test_live_redis_admission_atomic_limits_renew_expiry_and_release` — **PASS**
    7. `test_postgres_upload_idempotency_quota_complaint_fence_rotation_and_deletion` — **PASS**
- **Note:** Remaining pre-existing PostgreSQL tests in `test_document_worker_v2.py` (`leader_lock`, `leadership_loss`, `od21_key_rotation`) and `test_m204_document_pipeline.py` were not altered to stay strictly in scope; `nyaya_m205_clean` was verified absent from `pg_database`.
