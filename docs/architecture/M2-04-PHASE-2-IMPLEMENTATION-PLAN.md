# NyayaAI — M2-04 Document Management: Phase 2 Implementation Plan & Security Architecture

| Metadata | Value |
| :--- | :--- |
| **Milestone** | M2-04 — Document Management, Secure Upload, Processing & OCR (Phase 2: Backend Implementation & Security Architecture) |
| **Version / Date** | **v4.0** — 2026-12-19 *(reconciled across Adversarial Review Stages 1–7; `v3.0-draft` = 2026-12-18; `v2.x` = `C-01`–`C-20`)* |
| **Status** | Phase 1 foundation **APPROVED**. Unit **2A-1** (`document_crypto.py`, `test_document_crypto.py`, `cryptography==51.0.1` pin) **IMPLEMENTED & TESTED** (`30 passed`). Architecture **`v4.0`** reconciles `C-21`–`C-30` and `P-01`–`P-24` as **PROPOSED / CONDITIONAL / OPEN** — **NOT YET APPROVED FOR UNIT 2A-3+**. **`C-25` / `P-16`** require empirical Linux `ext4`/`xfs` proof; **`C-27`** is `SOURCE NOT AVAILABLE`; `OD-01`–`OD-23` remain **unapproved** unless explicitly noted. |
| **Design input** | Claude architecture proposal (`claude-proposal.txt.txt`, §A–§C.7 only — sections **D–M** were **not supplied** and are marked `PENDING CLAUDE PROPOSAL`, §20). Adversarial Review Stages 1–7 completed in review thread (literal `.txt` snapshots cited in prompts are **not** stored on disk in this workspace). |
| **Branch Baseline** | `feature/redis-rate-limiter` (HEAD `9e72a02`; Phase 1 single migration head verified: `f2b5d7e8a9c1`; Python `3.12.6`, SQLite `3.45.3`; `111` unrelated pre-existing staged entries preserved). |
| **Scope Split** | Phase 2 = **backend only**. Frontend work is **Phase 3 (deferred)**. |
| **Deployment Tier (Proposed, `OD-22`)** | **Model 1 — Single-node Linux production** (`ext4`/`xfs`, local PostgreSQL `synchronous_commit=on`). PostgreSQL HA failover and object storage are **out of scope / deferred** (`P-18`). |
| **Licensing Default** | Apache/BSD-compatible PDF stack (`pypdf` + `pypdfium2`); AGPL `PyMuPDF` excluded unless licensed (`OD-01`). |

> [!IMPORTANT]
> **Explicit Non-Claims (Mandatory Operating Rules for `v4.0`):**
> 1. A grace period alone **never** makes blob deletion safe (`C-22`).
> 2. An unknown database transaction outcome **never** means rollback (`C-01`, `C-14`, `C-21`).
> 3. Cancelling `asyncio.to_thread()` **never** terminates the underlying OS thread (`P-14`, `P-19`).
> 4. `synchronous_commit = on` **never** guarantees synchronous replication without non-empty `synchronous_standby_names` (`P-18`).
> 5. Unlinking a file on Linux **never** revokes an already-open file descriptor (`C-30`, `P-17`).
> 6. `seccomp` filters syscall numbers/scalar arguments — it **never** reliably inspects executable or file pathname strings (`C-11`, §10.3).
> 7. A cleanup operation is **never** complete while an uploader may still publish a blob associated with that intent (`C-25`, `P-16`).
>
> Figures marked **[UNVERIFIED]** are design hypotheses pending named Linux/PostgreSQL tests or benchmarks (`AGENTS.md` §4.3).

### Revision History
| Version | Date | Summary |
| :--- | :--- | :--- |
| `v2.x` | Pre-2026-12-18 | `C-01`–`C-20` baseline (filesystem JSON journals, stripe locks, `txid_status` — now **SUPERSEDED**, §6.S–§8.S) |
| `v3.0-draft` | 2026-12-18 | Claude proposal §A–§C.7 integration + consistency audit marking `C-25` blocker & `C-26`–`C-30` open |
| **`v4.0`** | **2026-12-19** | **Unit 2A-2 reconciliation** of Adversarial Review Stages 1–7 (`C-21`–`C-30`, `P-01`–`P-24`, `OD-01`–`OD-23`), Phase 1 verified repo facts, and completed Unit 2A-1 (`document_crypto.py`) |

---

## 0. Document Control, Decision Status & Supersession Map

**Status vocabulary used throughout:**
- **APPROVED** — Owner-approved decision (Phase 1 foundation and §1 preserved requirements).
- **PROPOSED** — Proposed design (from the Claude proposal §A–§C.7 or this plan; **requires owner approval** before implementation).
- **Verified repository fact** (`[V-OK]` or cited to an inspected file/line) — Confirmed directly from the current repository.
- **Unverified assumption** (`[UNVERIFIED]` / `[V]`) — Not yet confirmed by repository inspection, runtime probe, or Linux benchmark.
- **OPEN** — Unresolved architectural issue / finding (**design incomplete; do not implement**).
- **SUPERSEDED** — Historical design kept only for traceability (§6.S, §7.S, §8.S, and §5 Windows history); **must not be implemented**.
- `PENDING CLAUDE PROPOSAL` / `PENDING ARCHITECTURE DECISION` — Content not supplied / decision not yet approved.

See §19.3 for the consolidated classification matrix.

### 0.1 What the Claude proposal changed
| # | Decision (PROPOSED unless noted) | Replaces | Where |
| :-- | :--- | :--- | :--- |
| 1 | PostgreSQL is the single source of truth for blob-affecting operations | Filesystem journals + `txid` probing | §6 |
| 2 | New table `document_storage_intents` *(expanded to 2-table `storage_blobs` + `document_storage_intents` in `v4.0`, `C-29`, `OD-10`)* | "No schema change" (old §3.5) | §3.5, §6.2 |
| 3 | Filesystem JSON journals removed | `.intents/*.json` (old §6.3) | §6.S |
| 4 | CAS state transitions fence upload finalization vs cleanup | `txid_status` resolution (old §6.4) | §6.5 |
| 5 | Unique `(user_id, idempotency_key)` serializes duplicate uploads; **random** stored `document_id` | UUIDv5 deterministic id, per-document journal (`C-23`) | §6.7 |
| 6 | Unique, never-reused blob keys | — (tightens §4) | §6.2 (I2) |
| 7 | 4096/256 stripe-lock files removed | Stripe pool (`C-13` old design) | §7, §7.S |
| 8 | No-clobber publication via `link()` / `O_EXCL` | Same mechanism; `rename` fallbacks dropped | §5 |
| 9 | Linux = only supported production storage platform | Windows handle-relative NTFS strategy | §5, §20 |
| 10 | Windows dev integration via Docker Desktop/WSL2 (Linux containers); native Windows only for unit tests with fakes | Windows native storage | §5, §20 |
| 11 | Parsing in a separate isolated Linux container | (already §10.3; retained) | §10 |
| 12 | Keys and DB credentials never enter the parser container | (retained) | §10 |
| 13 | PDF/image parsing and Tesseract run as two stages under a small supervisor | Single runner | §10.7 |
| 14 | Direct `tesseract` CLI via stdin/stdout; `pytesseract` dropped (`OD-11`) | `pytesseract` | §2, §10.7 |
| 15 | DB-derived cancellation + `CANCEL` frame + socket-bound job lifetime + SIGKILL of process group | In-process `cancel_event` only | §10.7 (summary; full text `PENDING`) |
| 16 | Deletion = one transaction (delete row + insert PURGE intent); asynchronous purge | Journal + stripe-lock deletion (old §8) | §8 |
| 17 | Copy-on-write key rotation; both payloads + `encryption_key_version` switched by one CAS transaction | Journaled rotation | §6.8 |
| 18 | `document_type` removed from the upload API (`OD-14`) | Allowlisted `document_type` field | §9 |

### 0.2 Previous corrections: what happened to each
| Finding | Disposition in v3.0 |
| :--- | :--- |
| `C-01`, `C-14` upload/ambiguous commit/idempotency | **Mechanism superseded** → intent CAS fence (§6). Requirement (never delete on uncertainty; retain until authoritative) **retained and strengthened**. |
| `C-02`, `C-15` no-clobber publication | **Retained** (Linux `link()`/`O_EXCL`; fail-closed probe). Windows/non-NTFS fallbacks demoted to historical (§5). |
| `C-03`, `C-05`, `C-06`, `C-07`, `C-08` | **Retained** unchanged (§10, §11, §4/§14). |
| `C-04`, `C-13` leases / lock lifecycle | **Mechanism superseded** → DB row locks/CAS; no lock files exist, so the unlink race cannot occur (§7). |
| `C-09` multipart bounds | **Retained and amended** (§9). |
| `C-10` Windows TOCTOU | **Retained** as documented limitation; Windows native storage no longer a target (§5.4). |
| `C-11`, `C-16`, `C-17`, `C-18` | **Retained**; `C-24` correction added (§10.3). |
| `C-12` Phase 1 names | **Retained** (§3). |
| `C-19` crash-safe deletion | **Mechanism superseded** → `storage_blobs` + `PURGE` intents + 3-phase per-doc account deletion (§8); `C-26`, `C-30` reconciled conditionally (`OD-17`, `OD-19`, `OD-23`). |
| `C-20` API contract | **Retained**; amended for `document_type` removal (`OD-14`) and idempotency errors (`OD-13`, §12.3). |
| `C-21`–`C-24` | Addressed in proposed design, **pending owner review** (§6.5, §6.6, §6.7, §10.3, §19.2). |
| `C-25`, `C-26`, `C-28`–`C-30` | **Reconciled conditionally** in `v4.0` (§6–§8, §19.1) — **`C-25`/`P-16` blocked on empirical Linux `ext4`/`xfs` proof**; **`C-28` pending Linux benchmark**; all require owner sign-off. |
| `C-27` | **`SOURCE NOT AVAILABLE` — BLOCKED** (§19.1; never fabricated). |
| `P-01`–`P-24` | Independent Stage 1–7 adversarial findings tracked in §19.3. |

---

## 1. Executive Summary & Scope

Phase 2 adds, on top of the approved Phase 1 foundation: encrypted private blob storage, an OS-level isolated parse/OCR sandbox, crash-safe upload/delete/rotation protocols, streaming multipart ingestion, and `/api/v1/documents` REST routes. Phase 1 code and migrations are **not modified**.

### Approved Requirements Preserved (unchanged)
| Requirement | Value |
| :--- | :--- |
| OCR languages | English, Hindi, Gujarati (`DOCUMENT_OCR_LANGUAGES="eng+hin+guj"`, packs `eng`, `hin`, `guj`) |
| Formats | PDF (`.pdf`), PNG (`.png`), JPEG (`.jpg`/`.jpeg`→`.jpg`), DOCX (`.docx`). **Legacy `.doc` rejected.** |
| Not introduced | **No WebP, no plain-text uploads, no 100-page PDFs** (earlier draft text mentioning them was erroneous and is removed) |
| Max PDF pages | **50** (`DOCUMENT_MAX_PDF_PAGES`) |
| Max file size | **15 MiB** (`DOCUMENT_MAX_FILE_SIZE_BYTES`) |
| Per-user quota | **100 MiB** (`DOCUMENT_MAX_USER_QUOTA_BYTES`), **50 documents** (`DOCUMENT_MAX_USER_COUNT`) |
| Max image pixels | **25,000,000** (`DOCUMENT_MAX_IMAGE_PIXELS`) |
| Encryption | AES-256-GCM, private local storage (`storage_backend='local'`) |
| Vector DB | No automatic private-document indexing into ChromaDB |
| Phase 1 schema / worker | Preserved exactly (§3) |

### Core Guarantees → Section map
1. Multi-tenant isolation: JWT + `Document.user_id == current_user.id` (+ `Complaint.user_id` on link) — §12, `T-11`.
2. Zero plaintext at rest — §4.
3. Atomic no-clobber publication with fail-closed capability probe (`C-02`, `C-15`) — §5.
4. Concurrency coordination through PostgreSQL row locks/CAS — no lock files exist (`C-04`, `C-13`, `C-28`, PROPOSED) — §7.
5. PostgreSQL storage lifecycle: **2-table model** (`storage_blobs` + `document_storage_intents`, `OD-10`, `C-29`) with durable idempotency, ambiguous-commit CAS fencing (`C-01`, `C-14`, `C-21`–`C-23`), and `staging/<staging_dir_id>/` capability fence (`C-25`/`P-16` **blocked on Linux `ext4`/`xfs` empirical proof**) — §6.
6. Crash-safe deletion & privacy: single-doc `DELETE` + `PURGE` intent, **3-phase per-doc account deletion** (`C-26`, `P-21`, `P-23`, `OD-23`), and **Option A best-effort reader semantics** (`C-30`, `P-17`, `OD-17`) — §8.
7. Real OS-level parser sandbox (`C-03`, `C-05`, `C-11`, `C-16`, `C-24`) — §10.
8. Bounded IPC, image, memory, and **two-layer hybrid admission budgets** (`C-06`, `C-07`, `C-17`, `C-18`, `C-28`, `P-19`, `OD-20`) — §7, §10–§11.
9. One canonical API contract (`C-20`) and atomic claim/key-version fencing (`P-07`, `P-20`, `P-22`, `OD-18`) — §3.4, §12.

---

## 2. Licensing & Dependency Selection

| Package | Target Version | Role | Licence | Status in `.venv` |
| :--- | :--- | :--- | :--- | :--- |
| `cryptography` | `51.0.1` | AES-256-GCM | Apache-2.0 / BSD | **Pinned in `backend/requirements.txt` & installed (Unit 2A-1)** |
| `pypdf` | `7.2.0` | PDF structure/native text | BSD-3 | Pinned & installed (verified in `.venv`) |
| `pypdfium2` | `5.15.2` | Rasterize scanned PDFs | Apache-2.0/BSD (+ bundled PDFium notices) | Pending Phase 2A |
| `Pillow` | `13.0.0` | Image decode, EXIF strip, bomb guard | HPND | Pending Phase 2A |
| ~~`pytesseract`~~ | ~~`0.3.13`~~ | **SUPERSEDED (PROPOSED, `OD-11`):** Claude proposal invokes the `tesseract` CLI directly over stdin/stdout inside the sandbox; `pytesseract` writes temp image files and adds a dependency | — | Not to be installed unless `OD-11` is rejected |
| `python-multipart` | `0.0.35` | `MultipartParser` over `request.stream()` | Apache-2.0 | Pending Phase 2A |
| `defusedxml` | `0.7.1` | Hardened XML for DOCX | PSF-2.0 | Pending Phase 2A |

All pins are targets to be re-verified against the package index at install time (**no installation occurs in this task**). `PyMuPDF` is excluded (AGPL) absent owner approval (`OD-01`). PDFium notices must be retained in `backend/LICENSES/`. `tesseract-ocr >= 5` with `eng`, `hin`, `guj` packs is installed **only** in the sandbox image (§10).

> **Proposal requiring approval (`OD-05`):** the sandbox in §10 uses a Compose sidecar service built from approved infrastructure (Docker/Compose). A `bubblewrap`/`nsjail` alternative is a *new component* and is listed only as a fallback proposal.

---

## 3. Approved Phase 1 Foundation — Actual Repository Names (`C-12`)

Re-inspected in `backend/app/models/document.py`, `backend/app/schemas/documents.py`, `backend/app/core/config.py`, `backend/app/services/document_worker.py` and `backend/migrations/versions/`. **These names are authoritative; Phase 2 must not introduce aliases.**

### 3.1 `Document` model (`documents` table)
| Field | Type / Constraint (actual) |
| :--- | :--- |
| `id` | `Uuid` PK (`uuid.uuid4` default) |
| `user_id` | FK `users.id` `ON DELETE CASCADE`, indexed |
| `complaint_id` | nullable FK `complaints.id` `ON DELETE SET NULL`, indexed |
| `original_filename` | `String(255)` |
| `content_type` | `String(120)` |
| `file_extension` | `String(16)`; CHECK `IN ('.pdf','.png','.jpg','.docx')` (`.jpeg`→`.jpg` via validator) |
| `size_bytes` | `BigInteger`; CHECK `> 0` |
| `sha256_checksum` | `String(64)` |
| `storage_backend` | `String(20)`, default `'local'`; CHECK `IN ('local')` |
| `storage_key` | `String(255)`, **unique** |
| `is_encrypted`, `encryption_algorithm` | `Boolean` default true; `'AES-256-GCM'` (CHECK) |
| `encryption_key_version` | `String(32)`, default `'v1'` (indexed `ix_documents_key_version`) |
| `file_encryption_nonce` | `String(32)`, not null |
| `text_encryption_nonce` | `String(32)`, nullable |
| `processing_status` | `String(32)`; CHECK `IN ('uploaded','queued','processing','processed','failed')` |
| `extraction_method` | nullable; CHECK `IN ('pymupdf_text','ocr_tesseract','docx_xml','mixed_pdf_ocr','none')` |
| `page_count` (≥0), `ocr_applied` | nullable int; bool default false |
| `extracted_text_encrypted` | `Text`, nullable |
| `processing_error` | `String(300)`, nullable |
| `processing_attempts` | `Integer`, default 0, CHECK `>= 0` |
| `processing_started_at`, `processed_at`, `created_at`, `updated_at` | `DateTime(timezone=True)` |

**Names that do NOT exist and must never be used:** `encryption_key_id`, `encryption_nonce`, `status`, `attempt_count`, `worker_claimed_at`, `attempt_id`, `sha256_hash`, `file_size`, `mime_type`, `DOCUMENT_STORAGE_ROOT`, `DOCUMENT_ENCRYPTION_KEYS`, `DOCUMENT_ACTIVE_ENCRYPTION_KEY_ID`. (An earlier draft of this plan used them; that was a defect.)

Migration chain (**verified via `alembic heads` in `backend\.venv`**): `80e574314f2d` → `d1b881c891bc` → `94d725d37f78` → `a7f3c91e4b20` → `c2e4f6a8b1d0` → `e1a4c8d9f2b3` (create `documents`) → **`f2b5d7e8a9c1 (head)`** (single linear head, 7 migrations). Runtime verified: Python `3.12.6`, SQLite `3.45.3` (supports `UPDATE ... RETURNING`).

### 3.2 Encryption helpers, AAD & Unit 2A-1 (`document_crypto.py`)
- File AAD: `build_document_file_aad(document_id, user_id, sha256_checksum, key_version)` → `nyayaai:doc-blob:v1:{document_id}:{user_id}:{sha256}:{key_version}`. **`storage_key` is NOT in the AAD**.
- Text AAD: `build_document_text_aad(document_id, user_id, key_version)` → `nyayaai:doc-text:v1:{document_id}:{user_id}:{key_version}`.
- Nonce: `AES_GCM_NONCE_BYTES = 12`, fresh `os.urandom(12)` per encryption; never reuse `(key, nonce)`.
- Keyring: `DOCUMENT_ENCRYPTION_KEY` (active, `SecretStr`), `DOCUMENT_ENCRYPTION_KEY_VERSION` (active version label, default `v1`), `DOCUMENT_LEGACY_ENCRYPTION_KEYS` (JSON `{version: key}`, may not reuse the active version), resolved by `resolve_document_encryption_keyring()`.
- **Unit 2A-1 (IMPLEMENTED & TESTED — verified repo fact):** `backend/app/services/document_crypto.py` + `backend/tests/test_document_crypto.py` (with `cryptography==51.0.1` pinned in `backend/requirements.txt`) implement `DocumentKeyring`, `EncryptedDocumentBlob`, `EncryptedDocumentText`, `DocumentTextEnvelope` (`v=1`, deterministic JSON), `encrypt_document_bytes`/`decrypt_document_bytes`, and `encrypt_document_text`/`decrypt_document_text` using URL-safe Base64 encoding and constant-time SHA-256 verification. `30 passed` (`19` new + `11` Phase 1 tests). Do **not** alter these contracts in later units.

### 3.3 Schemas (actual): `DocumentOut`, `DocumentDetailOut`, `DocumentTextOut` (`extracted_text`, `limitations: list[str]`), `DocumentProcessRequest` (`force_ocr`), `DocumentListOut` (`items,total,limit,offset,quota_used_bytes,quota_limit_bytes`).
`truncated` / `low_ocr_confidence` are surfaced as stable codes in the existing `limitations` list (`"text_truncated"`, `"low_ocr_confidence"`), **not** as new schema fields. `DocumentDetailOut` fields: `extraction_method`, `processing_attempts`, `processing_error`, `processing_started_at`.

### 3.4 Worker contracts (actual `document_worker.py`) — preserved (plus verified Stage 4–7 gaps)
- Statuses: `uploaded → queued → processing → processed | failed`.
- `mark_document_queued` (from `uploaded`/`failed`, `processing_attempts < max_attempts`), `restore_queued_document`, `claim_document_job` (atomic `UPDATE … WHERE processing_status IN ('uploaded','queued') AND processing_attempts < max`, sets `processing`, `processing_started_at`, increments `processing_attempts`).
- **Fencing (preserved signatures):** `complete_document_job(expected_attempt)` and `mark_document_failed(expected_attempt)` update only if `processing_status == 'processing' AND processing_attempts == expected_attempt`; `rowcount != 1` means the fence was lost.
- `recover_stale_jobs`, `BoundedDocumentWorker` (`DOCUMENT_MAX_CONCURRENT_JOBS=2`, `DOCUMENT_MAX_QUEUED_JOBS=32`, `DOCUMENT_STALE_JOB_SECONDS=300`, `DOCUMENT_MAX_PROCESSING_ATTEMPTS=3`).
- Never share a sync `Session` across threads (`SessionLocal` uses default `expire_on_commit=True` — verified in `backend/app/db/session.py`); roll back failed transactions and record terminal failure in a fresh short-lived session.
- **Verified Phase 1 worker facts driving Phase 2 (`OD-18`, `P-06`, `P-07`, `P-20`, `P-22`, `P-23`):**
  1. Neither `BoundedDocumentWorker` nor `recover_stale_jobs()` is wired into `backend/app/main.py` `_lifespan` yet (only Redis rate limiting + dummy password hash start there).
  2. `BoundedDocumentWorker` is explicitly documented as single-process only (`P-06`).
  3. `claim_document_job()` has **no `RETURNING`** and executes a post-commit `db.get(Document, document_id)` (`P-22`); `_claim_attempt_sync()` discards the row and passes neither `expected_attempt` nor `claimed_key_version` to sync or async processors (`P-20`).
  4. `complete_document_job()` overwrites `encryption_key_version` without an `expected_key_version` predicate (`P-07`; optional Phase 1 backstop `OD-21`).
  5. `recover_stale_jobs()` covers only `'queued'`/`'processing'` (not `'uploaded'` → `U-11`) and updates multiple `documents` rows in one transaction ordered by `created_at ASC` (ties nondeterministic → deadlock risk `P-23` vs `delete_complaint()`, which also omits `passive_deletes=True` on `Complaint.documents`).
- **Resolution without modifying Phase 1 (`OD-18`, PROPOSED):** Phase 2 implements a custom worker conforming to the existing pluggable `DocumentWorkerProtocol` using atomic `UPDATE ... RETURNING` → frozen `ClaimedDocumentJob` and **per-document `SKIP LOCKED` recovery** (never wiring `BoundedDocumentWorker` or calling multi-row `recover_stale_jobs()` in production).
- `PHASE_2B_LIVE_EXECUTION_ENABLED`, `CLI_LIVE_CLIENT_WIRING_ENABLED` defaults stay `False`; Redis rate limiting stays fail-closed.
- Because a deleted row makes every fenced update `rowcount == 0`, deletion during processing is a lost fence by construction (§8).

### 3.5 Schema additions: proposed **2-table** additive model (`OD-10` — owner approval required)
**Evolution from `v2.x` and `v3.0-draft`:**
- `v2.x` claimed no migration was needed (UUIDv5 + filesystem journals) — **SUPERSEDED** (`C-21`–`C-23`).
- `v3.0-draft` proposed one table (`document_storage_intents`) — Stage 2 (`C-29`) showed that conflating physical blob ownership and workflow/idempotency history creates ambiguity between `UPLOAD`/`COMMITTED` and `PURGE`/`CLEANUP_PENDING`.
- **`v4.0` (PROPOSED, `OD-10`):** adds **two** tables in one additive Alembic migration chained after verified head `f2b5d7e8a9c1`: **`storage_blobs`** (physical object authority) and **`document_storage_intents`** (workflow/idempotency/audit history). `storage_blob_readers` is **excluded from the default** under recommended Option A / Protocol 2 (`OD-17`). Phase 1 `documents`, `users`, `complaints`, and all 7 existing migrations remain **unchanged**. If `OD-10` is rejected, the proposal's fallback (`D-03`) was not supplied (`SOURCE NOT AVAILABLE`, §20).

### 3.6 Naming gaps in Phase 1 to carry as constraints
- `DOCUMENT_STORAGE_DIR` is the storage root setting (not `DOCUMENT_STORAGE_ROOT`).
- No parser-timeout setting exists; only `DOCUMENT_OCR_TIMEOUT_SECONDS=30.0`. New Phase 2 settings are **proposals** (§13).
- The `extraction_method` enum has no `pypdf` value. Native PDF text extracted by `pypdf` is recorded as `pymupdf_text` (legacy label; changing the CHECK would need a new migration — `OD-06`). Documentation must call it "native text layer".

---

## 4. Storage Layout, Keyring & Encryption

```text
<DOCUMENT_STORAGE_DIR>/
  objects/<2-hex>/<2-hex>/<uuid_hex>_<csprng_128bit_hex>.enc
  .staging/<uuid_hex>_<csprng_128bit_hex>.part
  # SUPERSEDED (§6.S, do not create): .intents/<operation>-<uuid_hex>.json
  # SUPERSEDED (§7.S, do not create): .locks/stripe-00.lock … stripe-ff.lock    # fixed pool, created once, never unlinked (C-13)
```
- `storage_key` stored in DB is the relative `objects/…` path; never exposed in API responses.
- `.staging/` (called `tmp/` in the Claude proposal — same purpose: in-progress encrypted writes only; final name decided in Phase 2A) and `objects/` must share one filesystem (`.intents/` and `.locks/` are superseded) (`st_dev` check at startup and before publish).
- POSIX modes `0700` dirs / `0600` files; Windows restrictive ACL (service account + Administrators).
- Encryption uses Phase 1 helpers and AAD (§3.2). Any change to `document_id`, `user_id`, `sha256_checksum`, `encryption_key_version`, ciphertext or tag fails GCM authentication **before** parsing. Plaintext checksum is verified against `sha256_checksum` after decryption.
- `extracted_text_encrypted` holds the versioned JSON envelope `{"v":1,"text":…,"truncated":bool,"low_ocr_confidence":bool}` encrypted with the text AAD (no schema change, `C-08`).
- **Key rotation (`rekey_document_blob`; copy-on-write protocol in §6.8)** changes, in one transaction: `storage_key`, `encryption_key_version`, `file_encryption_nonce`, **and** `extracted_text_encrypted` + `text_encryption_nonce` (text AAD includes `key_version`, so the text envelope must be re-encrypted too — omitted in the earlier draft).

---

## 5. Atomic No-Clobber Publication & Filesystem Semantics (`C-02`, `C-10`, `C-15`)

`os.replace()` must never publish a blob. On POSIX `os.rename()` **silently overwrites** and is also forbidden for publication.

> **Amended by the Claude proposal (PROPOSED):** Linux is the only supported production storage platform; production refuses to start on non-Linux. Windows development uses Docker Desktop/WSL2 (Linux containers) for anything touching storage or the sandbox, and fakes for native unit tests. **No Windows-specific storage backend ships.** The Windows/NTFS/ReFS/FAT rows and the Windows `rename_noclobber` fallback in §5.1–§5.4 are retained as **analysis history only**. Caveat: Docker Desktop bind mounts from Windows hosts are 9p/virtiofs-type mounts and are rejected by the probe — integration tests must use a Linux-native volume inside the WSL2 VM. Blobs are addressed by unique, never-reused keys (§6.2 I2), so publication is `link()`/`O_EXCL` with no overwrite and no ABA.

### 5.1 Verified-by-documentation behaviour and what is NOT assumed
| Platform / filesystem | `os.link(src,dst)` | `os.rename(src,dst)` when `dst` exists | Plan status |
| :--- | :--- | :--- | :--- |
| Linux ext4 / xfs (local) | Supported; atomic; `EEXIST` → `FileExistsError` | **Overwrites** (forbidden) | **Production primary.** Must be proven by Phase 2A startup probe + test on the actual deployment filesystem **[UNVERIFIED until run on Linux]** |
| Linux tmpfs/overlayfs | Generally supported; overlayfs hard-link semantics vary | Overwrites | Allowed only if the probe passes; tests may use tmpfs |
| Linux NFS/SMB/FUSE/9p (incl. some Docker Desktop bind mounts) | Not guaranteed atomic / may be unsupported | Overwrites | **Rejected for production** (filesystem-type allowlist from `/proc/self/mountinfo`) |
| Windows NTFS | `os.link` uses `CreateHardLinkW`; fails if target exists (`FileExistsError`) | Python documents `FileExistsError` if `dst` exists | **Development only.** Not yet probed on this host **[UNVERIFIED]** |
| Windows ReFS | Hard-link support depends on ReFS version | As above | Unknown → must pass probe, otherwise fail closed |
| Windows FAT32/exFAT/network shares | **Not supported** (hard links unavailable) | `os.rename` no-clobber may work | Fallback only after probe, dev only |

The facts above are Python/OS documented behaviour, **not measurements taken for this project**. Nothing here is claimed verified until the Phase 2A tests in §15 run on each platform.

### 5.2 Startup capability probe (fail closed)
At application/worker startup (and in a CLI `storage-selfcheck`):
1. Create two probe files in `.staging/`; `os.link(a, objects/probe)` must succeed and `st_nlink == 2`.
2. A second `os.link(b, objects/probe)` **must raise `FileExistsError`** and leave the target's content/inode unchanged.
3. Unlink probes. Record the selected mode `link` in memory.
4. If `os.link` is unsupported (`ENOTSUP`, `EPERM`, `ERROR_NOT_SUPPORTED`, …): **in production → refuse to start** (`StorageCapabilityError`). *(Historical Windows-dev analysis only — superseded by the Linux-only storage proposal above; no Windows storage backend ships:)* earlier drafts considered allowing `rename_noclobber` in development on Windows only (`ENVIRONMENT != production`) **iff** the probe proved `os.rename(src, existing_dst)` raises `FileExistsError` and leaves `dst` intact; otherwise refuse to start.
5. If neither mode is proven, **every upload and rekey fails closed with `503 storage_unavailable`**; no fallback to `os.replace`, `exists()+rename`, or overwrite.
- Linux `renameat2(RENAME_NOREPLACE)` via `ctypes` is an *optional hardening proposal*, not planned (new native-call surface).

### 5.3 Publication sequence & `fsync` durability (`v4.0` — `C-25`, `P-01`, `P-09`, `P-11`, `P-13`, `OD-15`)
1. Verify `st_dev` equality (staging vs objects); mismatch → fail closed. Pre-create and `fsync` the `256` top-level `objects/{00..ff}` shard directories at startup (and `fsync` parent dir whenever creating a nested `{s2}` subdir) so power loss cannot drop shard entries (`P-09`).
2. **After** admission control succeeds (`P-08`), create `staging/<staging_dir_id>/` **strictly once** via `mkdirat(staging_root_fd, staging_dir_id, 0700)` **before `Txn R`** (`P-16`), open `intent_dir_fd = openat(staging_root_fd, staging_dir_id, O_RDONLY|O_DIRECTORY|O_NOFOLLOW)`, and `fsync(staging_root_fd)`.
3. After `Txn R` commits, write `blob.enc` via `openat(intent_dir_fd, "blob.enc", O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW, 0600)`, `fsync(blob_fd)` (**on `EIO`/`ENOSPC`, discard candidate immediately — never retry `fsync` on the same fd**, `P-13`), `close(blob_fd)`, `fsync(intent_dir_fd)`.
4. **Preferred publish syscall (`OD-15`, `P-11`):** `renameat2(intent_dir_fd, "blob.enc", shard_dir_fd, leaf_name, RENAME_NOREPLACE)` via `libc.renameat2` (`use_errno=True`; fail closed on `EINVAL`/`ENOSYS`) — atomic under Linux `lock_rename()`, never overwrites (`EEXIST`), and leaves **no** duplicate hardlink in `staging/` (eliminating `P-01`). Fallback (`linkat`) retains a second hardlink until unlink and relies on Linux `vfs_link` `i_nlink == 0` rejection (must also ensure `PURGE` cleans `staging/<staging_dir_id>/`).
5. **Persist publish before `Txn F` (`P-09`):** `fsync(shard_dir_fd)` **and** `fsync(intent_dir_fd)`.
6. Post-`Txn F` commit: *(if `linkat` fallback used, `unlinkat(intent_dir_fd, "blob.enc", 0)`)*, `close(intent_dir_fd)`, `unlinkat(staging_root_fd, staging_dir_id, AT_REMOVEDIR)` (ignore `ENOENT`), `fsync(staging_root_fd)`.
7. `FileExistsError` (`EEXIST` on 128-bit random suffix) → abort & clean staging → `StorageCollisionError` (`500`). Never call `os.replace()` or overwriting `os.rename()`.

> **Empirical Linux Gate (`UNPROVEN — REQUIRES LINUX EXPERIMENT`):** `openat(dead_dir_fd, "blob.enc", O_CREAT|O_EXCL)` returning `ENOENT` via Linux `S_DEAD`/`IS_DEADDIR`, and concurrent `renameat2`/`unlinkat`/`rmdir` (or `linkat` `i_nlink==0`) serialization are **Linux VFS implementation behaviors** (not portable POSIX guarantees). They **must** pass deterministic tests on the exact target `ext4`/`xfs` kernel before closing `C-25`/`P-16` (or switch to a dedicated single-writer publisher process under `OD-15`). `tmpfs` is non-durable and test-only.

### 5.4 Directory-swap / symlink TOCTOU (`C-10`)
- **Linux production:** component-wise `openat(O_DIRECTORY|O_NOFOLLOW)` chain and `dir_fd`-anchored create/link/open/unlink (`O_NOFOLLOW` on file opens).
- **Windows development *(historical analysis only — superseded; no Windows storage backend ships)*:** restrictive ACL on the storage dir; `CreateFileW(FILE_FLAG_OPEN_REPARSE_POINT)`, reject `FILE_ATTRIBUTE_REPARSE_POINT`, verify `GetFinalPathNameByHandleW` is inside the canonical storage dir.
- **Residual (disclosed):** on Windows, path-based `os.link`/`os.rename`/`os.unlink` keep a narrow window against an actor with write access inside the storage dir (hostile admin / same service SID). **Windows is not a supported multi-tenant production target.**

---

## 6. Storage Lifecycle, Idempotent Upload & Ambiguous-Commit Resolution (`C-01`, `C-14`, `C-21`–`C-23`, `C-25`, `C-26`, `C-29`, `P-01`, `P-07`–`P-09`, `P-16`, `P-21`, `P-24`)

> **PROPOSED `v4.0` (reconciling Claude proposal §C.2–§C.5 + Adversarial Review Stages 1–7); requires `OD-10`, `OD-15`, `OD-16`, `OD-23` approval.** Supersedes the filesystem-journal design in §6.S and the single-table draft in `v3.0-draft`. **`C-25`/`P-16` remain BLOCKED ON EMPIRICAL LINUX `ext4`/`xfs` PROOF.** Do **not** implement storage/upload/cleanup code until the §18 gates clear.

### 6.1 Principle
- **PostgreSQL is the sole authoritative state record**; the filesystem holds only ephemeral `staging/<staging_dir_id>/` directories and published encrypted blobs under `objects/`.
- **Never infer; never delete on uncertainty.** An unknown commit outcome is **never** a rollback. A grace period alone **never** authorizes deletion (`C-22`). A cleanup operation **never** reaches `PURGED`/`DONE` while an uploader can still publish a blob for that intent (`C-25`).
- Time comparisons use the **PostgreSQL clock (`clock_timestamp()` in sweeper loops / `now()` in single-statement txns)** — never application clocks. Leases decide *when to attempt fencing*, never *whether a live process/FD has stopped*.

### 6.2 Proposed 2-Table Model (`OD-10`, `C-29` — Discussion-Only; Zero Phase 1 Changes)

Separates **physical object authority** (`storage_blobs`) from **workflow / idempotency / audit history** (`document_storage_intents`):

| Table | Key Columns & Constraints (Conceptual — Discussion-Only) |
| :--- | :--- |
| **`storage_blobs`** *(1 row per physical object)* | `blob_key` PK (`CHECK` regex `^objects/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{32}_[0-9a-f]{32}\.enc$`, `P-03`); `document_id` `UUID NOT NULL` (**no FK** — survives doc delete); `user_id` `UUID NULL REFERENCES users(id) ON DELETE SET NULL` (**never `CASCADE`**); `staging_dir_id` `UUID NOT NULL UNIQUE`; `state` (`RESERVED\|ACTIVE\|CLEANUP_PENDING\|PURGED\|QUARANTINED`); `lease_expires_at` (`NOT NULL` when `RESERVED`); `purged_at` (`PURGED` iff `NOT NULL`); `quarantine_reason` (`NOT NULL` when `QUARANTINED`); timestamps. Partial unique index: **`uq_storage_blobs_active_doc (document_id) WHERE state='ACTIVE'`**. Indexes on `RESERVED` lease & `CLEANUP_PENDING`. |
| **`document_storage_intents`** *(workflow / idempotency / audit)* | `id` PK; `kind` (`UPLOAD\|ROTATION\|PURGE`); `user_id` `UUID NULL REFERENCES users(id) ON DELETE SET NULL` (**never `CASCADE`**); `document_id` `UUID NOT NULL` (**no FK**); `blob_key` `REFERENCES storage_blobs(blob_key) ON DELETE RESTRICT`; `idempotency_key` `UUID NULL`; `request_fingerprint` `VARCHAR(64) NULL` (SHA-256 hex only; no filename/PII); `state` with **`CHECK` on legal `(kind, state)` pairs**; `idempotency_expires_at`; `audit_expires_at`; `quarantine_reason`; timestamps. Partial unique indexes: **`uq_intents_upload_idempotency (user_id, idempotency_key) WHERE kind='UPLOAD' AND user_id IS NOT NULL AND idempotency_key IS NOT NULL`**, **`uq_intents_one_creator_per_blob`**, **`uq_intents_one_purge_per_blob`**. |

*(Optional `storage_blob_readers` table excluded from default under recommended Option A / Protocol 2, `OD-17`. Optional `BEFORE DELETE` trigger on `documents` is `OD-19`. Retention deletes expired terminal `document_storage_intents` FIRST, then `PURGED` `storage_blobs` with no remaining referencing intents.)*

**Corrected Invariants (`C-29`):**
- **I1 (Single Physical Authority):** Every object in `objects/` has exact cardinality 1 in `storage_blobs`. A `documents.storage_key` references a blob **if and only if** `storage_blobs.state = 'ACTIVE'`. *(Application-enforced for `documents.(id, user_id) == storage_blobs.(document_id, user_id)` because `document_id` intentionally has no FK.)*
- **I2 (No Reuse / No ABA):** `blob_key` is globally unique (`PRIMARY KEY`) and immutable; `PURGED` is strictly terminal.
- **I3 (Safe Deletion Gate):** `objects/<blob_key>` may be unlinked **only** when `storage_blobs.state = 'CLEANUP_PENDING'` AND `staging/<staging_dir_id>/` revocation fence returned `0` or `ENOENT` (abort on `ENOTEMPTY`!) AND `fsync` follows unlink before `PURGED`.
- **I4 (History Separation):** Multiple `document_storage_intents` rows may share a `blob_key` across time (e.g., `UPLOAD`/`COMMITTED` followed by `PURGE`/`DONE`) without contradicting I1–I3.
- **I5 (Orphan Preservation):** Neither table uses `ON DELETE CASCADE` on `user_id` (`C-26`).

> [!CAUTION]
> **CRITICAL GATE — `C-25` / `P-16` (`BLOCKED BY MISSING EVIDENCE` on Target Linux `ext4`/`xfs`)**
>
> **Required invariant:** A cleanup operation must never reach `PURGED`/`DONE` while an uploader can still publish a blob associated with that intent.
>
> Stage 2–7 recommended **Option 1**: `mkdirat(staging/<staging_dir_id>)` strictly once **before `Txn R`** (after admission, `P-08`), holding `intent_dir_fd` open; reconciler runs `unlinkat("blob.enc")` → `rmdir(staging/<sid>)` (abort on `ENOTEMPTY`!) **before** unlinking `objects/<blob_key>` and committing `PURGED`/`DONE`. On Linux `ext4`/`xfs`, `S_DEAD`/`IS_DEADDIR` is intended to fail any resumed `openat(O_CREAT)` with `ENOENT`, and `renameat2(RENAME_NOREPLACE)` (`OD-15`) atomically serializes source removal vs destination publication. **This MUST be empirically verified on the exact target Linux kernel and filesystem** (or replaced by a dedicated single-writer publisher daemon under `OD-15`).

**Legal transitions (`storage_blobs` / `document_storage_intents`):**
- `storage_blobs`: `(none) → RESERVED → ACTIVE → CLEANUP_PENDING → PURGED`; `RESERVED → CLEANUP_PENDING → PURGED`; any non-`PURGED` → `QUARANTINED`.
- `document_storage_intents`: `UPLOAD`/`ROTATION`: `(none) → RESERVED → COMMITTED` or `RESERVED → CLEANUP_PENDING → DONE` (non-terminal → `QUARANTINED`); `PURGE`: `(none) → CLEANUP_PENDING → DONE` (or `QUARANTINED`).
- **Rotation ordering rule (`C-29`):** Because `uq_storage_blobs_active_doc` is non-deferrable, `Txn Rot-F` **must** update `old_blob` out of `ACTIVE` (`→ CLEANUP_PENDING`) **before** updating `new_blob` into `ACTIVE` (or use one `CASE` `UPDATE`).

```mermaid
stateDiagram-v2
    [*] --> RESERVED : Txn R (after admission + pre-created staging/<sid>/ dir_fd)
    RESERVED --> ACTIVE : Txn F (renameat2 + dual fsync + quota/owner checks OK)
    RESERVED --> CLEANUP_PENDING : fence CAS (owner err / expired lease / account del)
    ACTIVE --> CLEANUP_PENDING : DELETE / user del / rotation (old blob FIRST)
    CLEANUP_PENDING --> PURGED : staging rmdir 0/ENOENT (ENOTEMPTY aborts!) + unlink object + fsync
    RESERVED --> QUARANTINED : anomaly / persistent lock_timeout
    ACTIVE --> QUARANTINED : anomaly (no documents row)
    CLEANUP_PENDING --> QUARANTINED : unresolved I/O / anomaly
    PURGED --> [*]
    note right of CLEANUP_PENDING
        C-25 / P-16 EMPIRICAL GATE:
        Requires verified Linux ext4/xfs S_DEAD +
        renameat2(RENAME_NOREPLACE) test before implementation.
    end note
```

### 6.3 Reconciled Upload Protocol (`v4.0` — **Gated on `C-25`/`P-16` & `OD-10`/`OD-15`/`OD-20`**)
1. **Admission (`P-08`, `P-19`, `C-28`):** JWT auth; Redis fail-closed rate limit; require `Idempotency-Key` (UUID); check `Content-Length` cap; acquire local `asyncio.Semaphore` (**released ONLY in event-loop `done_callback` on `exec_future`** — never inside a worker thread!); acquire global Redis Lua slot token (**before `mkdirat`**; fails closed `503` if Redis down when `RATE_LIMIT_BACKEND='redis'`). Start renewal task (`multipart_read_timeout < slot_ttl <= RESERVED lease_expires_at`); renewal failure sets cooperative `abort_event` (cannot interrupt a blocked syscall).
2. **Pre-allocate staging capability (`P-16`):** Generate fresh `intent_id`, `document_id`, `staging_dir_id`, `blob_key`. Call `mkdirat(staging_root_fd, staging_dir_id, 0700)` **strictly once ever**; open `intent_dir_fd = openat(..., O_RDONLY|O_DIRECTORY|O_NOFOLLOW)`; `fsync(staging_root_fd)`. *(Must precede `Txn R`; post-`Txn R` `mkdirat` breaks `C-25`!)*
3. **Reserve (`Txn R` — short, commits before body read):** `SELECT id FROM users WHERE id=:uid AND is_active=true FOR SHARE` (`P-21`; blocks against account deletion's `FOR UPDATE` and bare `UPDATE`!) → per-user advisory xact lock → `INSERT storage_blobs(RESERVED)` + `INSERT document_storage_intents(UPLOAD, RESERVED)` `ON CONFLICT (user_id, idempotency_key) DO NOTHING`. On conflict or inactive user: close `intent_dir_fd`, `rmdir(staging/<sid>)`, return replay/`409`/`422`/`410`/`401`.
4. **Stream, validate, hash & encrypt (`to_thread`):** Bounded `MultipartParser` (`complaint_id` only, §9), magic-byte checks, `document_crypto.encrypt_document_bytes()` (**Unit 2A-1**, one-shot AES-256-GCM, Phase 1 AAD, ~31–32 MiB peak per active upload). Check `abort_event` cooperatively between steps.
5. **Stage & publish (`§5.3`, `P-09`, `P-13`, `OD-15`):** `openat(intent_dir_fd, "blob.enc", O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW, 0600)` → write → `fsync(blob_fd)` (discard on `EIO`/`ENOSPC`; never retry) → `close(blob_fd)` → `fsync(intent_dir_fd)` → `renameat2(intent_dir_fd, "blob.enc", shard_dir_fd, leaf_name, RENAME_NOREPLACE)` → `fsync(shard_dir_fd)` + `fsync(intent_dir_fd)`. If `openat`/`renameat2` returns `ENOENT` (revoked by reconciler) → abort cleanly to self-cleanup.
6. **Finalize (`Txn F` — short, strict §7.1 lock order):**
   - Level 1: `SELECT id FROM users WHERE id=:uid AND is_active=true FOR SHARE` (`P-21`).
   - Level 2: per-user quota advisory xact lock; recheck authoritative 50-doc / 100 MiB quota.
   - Level 3 (if `complaint_id IS NOT NULL`, `P-24`): `SELECT id FROM complaints WHERE id=:cid AND user_id=:uid FOR SHARE` (0 rows → roll back, `404`, clean up `RESERVED` blob!).
   - Level 5: `UPDATE storage_blobs SET state='ACTIVE' WHERE blob_key=:k AND state='RESERVED'` (rowcount must be 1).
   - Level 6: `UPDATE document_storage_intents SET state='COMMITTED', request_fingerprint=:fp WHERE id=:id AND state='RESERVED'` (rowcount must be 1).
   - `INSERT INTO documents (processing_status='uploaded', processing_attempts=0, ...)`; `COMMIT`.
7. **Post-commit staging cleanup & enqueue:** *(if `linkat` fallback used, unlink `blob.enc`)*; close `intent_dir_fd`; `rmdir(staging/<sid>)` (ignore `ENOENT`); `fsync(staging_root_fd)`. Call Phase 1 `mark_document_queued` (missed enqueue healed by `U-11` periodic scan for stale `uploaded` rows). Thread `finally` closes `intent_dir_fd`; event-loop `done_callback` releases `local_sem` and schedules atomic Redis `ZREM token` (`P-19`). Return `201`.

**Known failure at steps 3–6:** owner runs `RESERVED → CLEANUP_PENDING` CAS, executes the exact `unlink` → `rmdir` (`0`/`ENOENT`) → `unlink(objects/K)` → `fsync` sequence, marks `PURGED`/`DONE`.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI (Event Loop)
    participant T as Upload Thread
    participant P as PostgreSQL
    participant F as Linux FS (staging/ + objects/)
    participant S as Sweeper Leader
    C->>A: POST /documents/upload + Idempotency-Key
    A->>A: local_sem.acquire() + Redis Lua slot (token)
    A->>T: run_in_executor (abort_event, token)
    T->>F: mkdirat(staging/<sid>) ONCE + openat(dir_fd) + fsync
    T->>P: Txn R: users FOR SHARE + adv.lock + RESERVED rows (ON CONFLICT)
    T->>F: stream/encrypt -> blob.enc + fsync -> renameat2(RENAME_NOREPLACE) + dual fsync
    Note over T,S: C-25 / P-16 Gate: Sweeper must get rmdir 0/ENOENT (ENOTEMPTY aborts!) BEFORE unlink(objects/K) & PURGED.
    T->>P: Txn F: users FOR SHARE -> quota -> complaints FOR SHARE -> ACTIVE/COMMITTED -> INSERT documents
    T->>F: rmdir(staging/<sid>) + fsync
    T->>P: mark_document_queued
    T-->>A: thread exits (dir_fd closed) -> done_callback releases local_sem & Redis ZREM
    A-->>C: 201 DocumentOut
    S->>P: SKIP LOCKED expired RESERVED -> CLEANUP_PENDING
    S->>F: unlink("blob.enc") -> rmdir (0/ENOENT) -> unlink(objects/K) -> fsync
    S->>P: PURGED / DONE
```

### 6.4 Multipart limits
See §9 (proposal §C.3.1 values integrated there).

### 6.5 Resolving ambiguous commits (`C-21`, `C-22`, `C-25`, `P-18`)
When the response to `COMMIT` is lost or the connection drops during `Txn F`:
1. **Do not touch the blob.** An unknown outcome is **never** a rollback.
2. Fresh session; read `storage_blobs` by `blob_key`: `ACTIVE` → upload succeeded (return success/replay); `CLEANUP_PENDING`/`PURGED` → fenced, cannot commit (return failure); `RESERVED` → continue.
3. Attempt fence CAS `UPDATE storage_blobs SET state='CLEANUP_PENDING' WHERE blob_key=:k AND state='RESERVED'` (plus intent) with short `lock_timeout`. A ghost txn holding the lock makes it wait: if ghost committed, `rowcount == 0` (re-read `ACTIVE`); if rolled back, `rowcount == 1` → proceed with the §7.2 `rmdir` revocation fence **before** unlinking `objects/K` and marking `PURGED`/`DONE` (`C-25`). `lock_timeout` → **unknown**: keep `RESERVED`, retain blob, return `503 + Retry-After`.
4. Persistent unknown beyond operator threshold (hours, not seconds) → `QUARANTINED` + alert.

**Ghost-transaction bounds (`P-02`, still open):** configure `idle_in_transaction_session_timeout`, `statement_timeout`, `lock_timeout`, `tcp_user_timeout`, and pool bounds in `backend/app/db/session.py` (currently unconfigured — verified repo fact).

**Durability & HA reality (`P-18`, `OD-22`):**
- `synchronous_commit = on` **with empty `synchronous_standby_names`** waits only for **local primary WAL flush** — it does **NOT** guarantee synchronous replication!
- True sync HA requires non-empty `synchronous_standby_names` + `synchronous_commit = remote_apply` (never include non-applying receivers like `pg_receivewal`).
- Local POSIX storage (`storage_backend='local'`) is strictly **single-host**; PostgreSQL replication does **not** replicate local disk. Initial release target (**PROPOSED, `OD-22`**): **Model 1 — Single-node production** with coordinated DB+FS backups (`P-10`). Async failover loss and object-storage HA are explicitly deferred.

```mermaid
flowchart TD
    A["COMMIT response lost or connection dropped"] --> B["Do not touch blob"]
    B --> C["Fresh session: read storage_blobs by blob_key"]
    C -->|ACTIVE| D["Success / replay"]
    C -->|"CLEANUP_PENDING or PURGED"| E["Failure: already fenced"]
    C -->|RESERVED| F["Fence CAS with short lock_timeout"]
    F -->|"rowcount 1 and committed"| G["Run staging rmdir fence (0/ENOENT; ENOTEMPTY aborts!) -> unlink objects/K -> fsync -> PURGED/DONE"]
    F -->|"rowcount 0"| C
    F -->|"lock_timeout"| H["Unknown: keep RESERVED, keep blob, 503"]
    H -->|"blocked past threshold"| I["QUARANTINED + alert"]
```

**Case table (full external Section F matrix — `SOURCE NOT AVAILABLE`, §20):**
| Case | Resolution |
| :--- | :--- |
| Commit succeeded, response lost | `storage_blobs = ACTIVE`; retry with same key replays `200 OK` (`410` if deleted since) |
| Commit failed | Fence succeeds; `staging/` `rmdir` fence then `unlink(objects/K)` + `fsync` → `PURGED`/`DONE` |
| Connection lost during commit | Procedure above |
| Transaction still in progress | Fence waits or `lock_timeout`: unknown, keep blob |
| Status undeterminable | `QUARANTINED`; never delete |
| `storage_blobs = ACTIVE`, `documents` absent | Anomaly → `QUARANTINED`, never auto-delete |
| `documents` exists, `UPLOAD` intent missing | Normal after idempotency TTL (`C-26`); physical blob tracked by `storage_blobs` |
| Blob in `objects/`, no `storage_blobs` row | DB restore/skew/operator error (`P-10`) → `QUARANTINED`, never delete |
| Empty `staging/<sid>/`, no `storage_blobs` row | Sweeper `rmdir` (`0` only if empty; non-empty → `QUARANTINED`; `C-25`/`P-16`) |

### 6.6 `C-21` — assessment of `txid_status` / `pg_xact_status`
1. **Versions.** `txid_current()`/`txid_status(bigint)` exist from PostgreSQL 10 (legacy interface); `xid8`, `pg_current_xact_id()` and `pg_xact_status(xid8)` arrive in PostgreSQL 13. *Basis: Claude's recollection, corroborated by a web search summary of the PostgreSQL documentation during this integration — not a primary read of the release notes. **[V]** confirm against the official docs for the deployed major version; the project's PostgreSQL version/replication topology is **not recorded in the repository documents inspected** (`U-08`).*
2. The xid is only known after `BEGIN` via `pg_current_xact_id()` (forces XID assignment); persist as `xid8` text, never a 32-bit xid.
3. **Fatal design problem:** it must be recorded durably *outside* the transaction before the outcome is lost — an extra durable write between `BEGIN` and `COMMIT`, i.e. exactly the journal-plus-fsync fragility being removed.
4. **Uncheckable:** returns `NULL` once status is discarded; meaningless after restore/PITR/failover to another timeline; prepared transactions report as in progress → all must be treated as unknown.
5. **Not sufficient:** it reports on a *transaction*, not the business fact "is this blob referenced?"; it cannot detect a commit acknowledged and then lost to async-replica failover; it cannot disambiguate retries that used several xids.
6. **Decision:** avoid it. `pg_xact_status(xid8)` is kept **only as an optional operator diagnostic**. The v2.x "`txid_status` is authoritative" rule (old §6.4) is **SUPERSEDED**.

### 6.7 Idempotency (`C-23`)
**Alternatives (proposal §C.5.1):** (A) serialize same-key uploads before any blob — needs a cross-process lock that ends up being a DB row anyway; (B) per-attempt journals + deterministic doc id — competing candidate blobs, cleanup of losers, and the journal-collision problem; (C) **PostgreSQL idempotency record + state machine — RECOMMENDED**: the unique-index insert serializes, the loser never creates a blob, exactly one owner per intent, fingerprint stored on the row, no journals, no lock service.

`C-23` is resolved *by construction*: there is no shared per-document journal; each attempt has its own intent row keyed by `(user_id, idempotency_key)`, and a second attempt with the same key never reaches the blob stage.

**Behaviour:**
| Situation | Response |
| :--- | :--- |
| Same key, in flight (`RESERVED`, lease valid) | `409` + `Retry-After` |
| Same key, `COMMITTED`, fingerprint equal | Replay the original success (document if it still exists; `410` with a stable error code if deleted since) |
| Same key, `COMMITTED`, fingerprint different | `422 idempotency_key_reuse` *(supersedes v2.x `409 idempotency_key_reused`)* |
| Same key, fenced (`CLEANUP_PENDING`/`DONE`) | `409 idempotency_key_consumed`; client must use a new key |
- `document_id` is a **random UUID** stored on the intent; UUIDv5 determinism (v2.x §6.2) is **SUPERSEDED**. The storage key is derived from the stored document id.
- **Retention:** replay intent rows kept for a configured TTL (proposed 24 h–7 d), then deleted once `COMMITTED`/`DONE` (the unique-index entry disappears with them). Interaction with deletion and PURGE rows → `C-26` OPEN.
- **Quota:** at most a small number of in-flight uploads per user (proposed: 2); authoritative count/byte quota rechecked in F under the advisory lock.

### 6.8 Key rotation (copy-on-write — reconciled `v4.0`, `P-07`, `P-12`, `C-29`)
1. Reserve `staging/<new_sid>/` + `storage_blobs(new_key, RESERVED)` + `document_storage_intents(ROTATION, RESERVED)`. Abort early if `documents.processing_status == 'processing'` or `encryption_key_version == target_version`.
2. Decrypt `old_blob` and `extracted_text_encrypted` (if present) using `document_crypto` (Unit 2A-1) with `old_ver`; re-encrypt **both** with fresh 12-byte nonces under `target_ver` using Phase 1 AAD builders.
3. Stage `blob.enc` → `fsync` → `renameat2(RENAME_NOREPLACE)` → dual `fsync` (§5.3).
4. **Atomic switch (`Txn Rot-F`, strict §7.1 lock order):** `users (FOR SHARE)` → `documents (FOR UPDATE)` → `storage_blobs (old_key, new_key ORDER BY blob_key FOR UPDATE)` → intents. Assert `processing_status <> 'processing' AND encryption_key_version = :old_ver AND storage_key = :old_key`. Deactivate **`old_key → CLEANUP_PENDING` BEFORE activating `new_key → ACTIVE`** (`uq_storage_blobs_active_doc`!). Insert `PURGE` intent for `old_key`, mark `ROTATION → COMMITTED`, and switch all 5 `documents` columns atomically (`storage_key`, `file_encryption_nonce`, `extracted_text_encrypted`, `text_encryption_nonce`, `encryption_key_version`).
5. **Worker race protection (`P-07`, `P-20`, `P-22`):** Phase 2 worker uses `UPDATE ... RETURNING` → frozen `ClaimedDocumentJob`, encrypts text strictly with `snap.encryption_key_version`, and passes `expected_attempt=snap.expected_attempt` to unchanged `complete_document_job()`. Optional Phase 1 `expected_key_version` DB backstop is **`OD-21`**.
6. **Backup key archival (`P-12`):** never drop `old_ver` from `DOCUMENT_LEGACY_ENCRYPTION_KEYS` while live `documents` rows or `ACTIVE`/`RESERVED` blobs use it; archive old keys separately for encrypted backups.

### 6.S Superseded design (v2.x) — retained for traceability only; **do not implement**
> Superseded by §6.1–§6.8. Defects: duplicated truth in a filesystem journal, reliance on `txid_status` (`C-21`), a durable write between `BEGIN` and `COMMIT`, per-document journal collisions under concurrent same-key attempts (`C-23`), deletion authorized by grace windows (`C-22`).

A fresh query returning "no row" **never** by itself authorises deleting a blob: the original transaction may still be in flight, committing on the server, or committed with the response lost. Deletion is allowed only on an **authoritative** outcome (§6.S.4).

#### 6.S.1 Outcomes
| Outcome | Cause | Blob rule |
| :--- | :--- | :--- |
| Confirmed rollback | Pre-commit validation / `IntegrityError` / explicit rollback with no commit dispatched | Candidate unreferenced → delete idempotently after releasing lease |
| Confirmed commit | `commit()` returns | Keep; release lease; enqueue worker |
| **Ambiguous** | `OperationalError`, `InterfaceError`, timeout, socket reset, crash after `COMMIT` sent | **Retain blob and journal until authoritative** |

#### 6.S.2 Durable operation identifier (no schema change) — SUPERSEDED
- Client sends a mandatory header **`Idempotency-Key: <UUIDv4>`** on `POST /api/v1/documents/upload` (missing/invalid → `422`).
- Server derives the **deterministic document id**: `document_id = uuid5(NAMESPACE_NYAYA_DOC_UPLOAD, f"{user_id}:{idempotency_key}")`. The existing `documents.id` primary key is therefore the unique constraint: two attempts with the same key cannot both commit (`IntegrityError` on PK).
- Request fingerprint = `(sha256_checksum, size_bytes, file_extension)`. A repeat with the same key but a different fingerprint → `409 idempotency_key_reused`.
- The blob filename embeds `uuid_hex` of that id, so every blob is attributable to an operation without any DB lookup by `storage_key`.
- Per-user serialization for quota/count: the upload transaction first does `SELECT … FROM users WHERE id = :uid FOR UPDATE` (PostgreSQL) so the 100 MiB / 50-document limits cannot be raced by parallel uploads. Quota counts committed rows only.

#### 6.S.3 Durable intent journal (`.intents/upload-<doc_uuid_hex>.json`) — SUPERSEDED
Contains **no document content**: `{op:"upload", document_id, user_id, storage_key, sha256_checksum, size_bytes, txid, state, created_at}`.
Order of operations:
1. Acquire shared stripe lock on `storage_key` (§7.S).
2. Stage + publish blob (§5).
3. Open DB transaction; `INSERT documents …` (`processing_status='uploaded'`); `SELECT txid_current()` (PostgreSQL) and **write intent journal with `txid`, `state="pre_commit"`, fsync file + directory** — *before* `COMMIT` is issued.
4. `COMMIT`. On clean return → journal `state="committed"` then removed. On pre-commit error → rollback → delete blob → remove journal.
5. On ambiguity → **do not delete**; run §6.S.4. Return to client per §6.S.5.

#### 6.S.4 Authoritative resolution — SUPERSEDED (`txid_status`; §6.6)
Resolution order, applied by the request handler (bounded retries) and later by the reconciler:
1. **PostgreSQL:** `SELECT txid_status(:txid)` on a fresh connection returns `committed`, `aborted`, or `in progress`, or `NULL` when the transaction is too old to know.
   - `committed` → row must exist with the same `storage_key`; keep blob, enqueue processing, remove journal.
   - `aborted` → blob is an orphan; delete under exclusive stripe lock; remove journal.
   - `in progress` or `NULL` or DB unreachable → **unresolved: keep blob and journal**; retry later.
2. **Row cross-check:** `SELECT storage_key FROM documents WHERE id = :document_id`. If the row exists and its `storage_key` equals the journal's → committed. If it exists with a *different* `storage_key` (a retry won) → this blob is a loser: deletable only once `txid_status == 'aborted'` or the row is confirmed and the journal's txid is not `in progress`.
3. **No journal, blob present, no row** (journal lost, e.g. crash before step 3): blob is deletable only after `DOCUMENT_ORPHAN_GRACE_SECONDS` (default 3600) **and** a `DOCUMENT_MAX_DB_TX_SECONDS` bound (§13: server-side `statement_timeout`, `idle_in_transaction_session_timeout`, `lock_timeout` configured so no pre-journal transaction can outlive the grace) **and** exclusive stripe lock acquired **and** fresh point-in-time row check. Pre-journal blobs never have an in-flight commit, because the journal is written before `COMMIT` is ever sent.
4. **SQLite (tests only):** no `txid_status`; the reconciler treats any unresolved journal as "keep" until grace expiry.

#### 6.S.5 Client retry & lost-response behaviour — SUPERSEDED by §6.7
- Safe retry: client repeats the identical request with the same `Idempotency-Key`.
  - Row exists & fingerprint matches → `200 OK` with the existing `DocumentOut` (no second blob, no second quota charge).
  - Journal unresolved → `409 operation_in_progress` with `Retry-After`; **no new blob is published for an unresolved key**.
  - Outcome `aborted`/no row and no journal → treated as a fresh upload.
- Ambiguous commit seen by the original request → `503 upload_outcome_unknown` + `Retry-After` and the `Idempotency-Key` echo; blob untouched.
- A response lost after confirmed commit is healed by the same retry path.

#### 6.S.6 Connection-loss reconciliation — SUPERSEDED by §6.5
`reconcile_orphaned_blobs` and a startup pass load `.intents/*.json`, resolve each by §6.S.4 before any blob scan, and only then scan blobs. Unresolvable journals are never deleted and surface as a sanitized alert metric (`unresolved_intents`).

---

## 7. Concurrency Coordination, Admission Control & Orphan Reconciliation (`C-04`, `C-13`, `C-25`, `C-28`, `C-30`, `P-06`, `P-14`, `P-16`–`P-24`)

> **PROPOSED `v4.0` (Stages 1–7 reconciled).** Stripe locks and filesystem JSON journals remain **removed** (§7.S).

### 7.1 Coordination mechanism, global lock order & two-layer admission
| Operation | Mechanism |
| :--- | :--- |
| Upload (`Txn R` / `Txn F`) | Two-layer admission (local `asyncio.Semaphore` + Redis Lua slot token, `OD-20`) → `users FOR SHARE` (`P-21`) → per-user adv. lock → `complaints WHERE id=:cid AND user_id=:uid FOR SHARE` (`P-24`) → `storage_blobs`/`intents` CAS → `INSERT documents` |
| Download (`C-30`, `P-17`, `OD-17`) | **Option A (Best-effort auth, recommended):** confirm `documents` + `storage_blobs.state='ACTIVE'` → `openat(O_RDONLY\|O_NOFOLLOW)` → `fstat` (`S_ISREG`, ≤ 15 MiB + 16 B) → read → `close` → decrypt. `ENOENT` → **`404`**. Already-open FD stays readable after `unlink` (POSIX — `unlink` does **not** revoke open FDs!). *No `storage_blob_readers` table in default.* |
| Processing (`OD-18`, `P-20`, `P-22`, `P-23`) | Phase 2 `DocumentWorkerProtocol` worker: atomic `UPDATE ... RETURNING` → frozen `ClaimedDocumentJob`; zero intermediate `UPDATE documents`; single fenced `complete_document_job(expected_attempt)` / `mark_document_failed(expected_attempt)`; **per-document `SKIP LOCKED` recovery** (never calls multi-row `recover_stale_jobs()` in prod) |
| Deletion (`C-19`) | Single txn: `documents FOR UPDATE` → `storage_blobs ACTIVE→CLEANUP_PENDING` → `DELETE documents` → `PURGE` intent |
| Account Deletion (`C-26`, `P-21`, `P-23`) | 3-phase per-doc protocol (§8): `users FOR UPDATE` + `is_active=false, token_version+=1` → 1-doc txns → `users FOR UPDATE` + `NOT EXISTS` + `DELETE users` |
| Key Rotation (`P-07`) | `users FOR SHARE` → `documents FOR UPDATE` → `storage_blobs (old, new ORDER BY blob_key)` → `old` deactivated before `new` activated |
| Orphan / Purge Sweeper (`P-06`, `OD-18`) | Single leader via PG advisory session lock; `SKIP LOCKED` + `clock_timestamp()`; `C-25` `rmdir` fence before `unlink(objects/K)` |

- **Corrected Global Lock Order (distinguishing existing-row locks from new-tuple `INSERT`s):**
  1. `users` (`FOR UPDATE` on Del Phase 1/3; `FOR SHARE` on `Txn R`/`Txn F`/`Txn Rot-F` — conflicts with `FOR NO KEY UPDATE` from plain `UPDATE`s, `P-21`!)
  2. per-user advisory xact lock (`Txn R`/`Txn F` only)
  3. `complaints` (`WHERE id=:cid AND user_id=:uid FOR SHARE`, when non-null, `P-24`)
  4. *existing* `documents` (**max 1 row `FOR UPDATE`** per Phase 2 txn)
  5. `storage_blobs` (`ORDER BY blob_key ASC FOR UPDATE`)
  6. `document_storage_intents` (`ORDER BY id ASC FOR UPDATE`)
  *(Brand-new unique-tuple `INSERT INTO documents` at end of `Txn F` locks zero existing `documents` rows.)*
- **Pre-existing Phase 1 `P-23` note:** `delete_complaint()` (`complaints.py:244-254`, lacking `passive_deletes=True`) updates multiple `documents` rows unordered; `recover_stale_jobs()` updates multiple rows `ORDER BY created_at ASC` (nondeterministic ties). Phase 2 avoids this structurally by **not** calling `recover_stale_jobs()` in production (`OD-18`), plus optional `40P01` retry on `delete_complaint()`.
- **Two-layer admission control (`C-28`, `P-19`, `OD-20`):**
  - *Layer 1 (per-worker RAM valve):* `asyncio.Semaphore` acquired by the coroutine and **released ONLY on the event loop via `exec_future.add_done_callback`** after the thread actually returns (**never** inside a `to_thread()` worker thread — `asyncio` primitives are not thread-safe!).
  - *Layer 2 (cluster-wide):* atomic Redis Lua `ZSET` acquire (`ZREMRANGEBYSCORE`/`ZCARD`/`ZADD` with UUID token) + periodic renew + atomic `ZREM token` release (fails closed `503` when `RATE_LIMIT_BACKEND='redis'` is unavailable). `multipart_read_timeout < slot_ttl <= RESERVED lease_expires_at` (`[UNVERIFIED]` hypotheses until `OD-02` benchmark).
  - **Cancellation rule:** cancelling `asyncio.to_thread()` does **not** stop the underlying OS thread, and `abort_event` cannot interrupt a blocked syscall (`write`/`fsync`/`renameat2`). Correctness rests on `C-25` — **never** on lease expiry or abort flags.
- **Single-host scope limit (`P-18`, `OD-22`):** local POSIX storage only (no NFS/`9p`/`virtiofs`/multi-host failover).

### 7.2 Orphan & purge sweeper (`v4.0` — **single leader `OD-18`; gated on `C-25`/`P-16`**)
1. Acquire single-leader PG advisory session lock (`P-06`); use `clock_timestamp()` (not stale txn `now()`).
2. **`CLEANUP_PENDING` blobs (`FOR UPDATE SKIP LOCKED`):** open `staging/<staging_dir_id>/` (if exists: `unlinkat("blob.enc")` → `close` → `rmdir`; **`ENOTEMPTY` = abort & retry next cycle — do NOT unlink `objects/K` or mark `PURGED`!**) → `fsync(staging_root_fd)` → `unlinkat(shard_dir_fd, leaf_name)` (`0`/`ENOENT`) → `fsync(shard_dir_fd)` → commit `PURGED` (`purged_at=clock_timestamp()`) & `DONE` (delete immediately if `user_id IS NULL`).
3. **Expired `RESERVED` blobs:** fence `RESERVED → CLEANUP_PENDING` CAS first, then execute step 2.
4. **DB-less empty `staging/<sid>/` dirs (`P-16`):** after short efficiency floor (e.g. 60 s, *not* correctness), verify no `storage_blobs` row matches `sid`, run `rmdir` (`0` only if empty; non-empty → `QUARANTINED`). Relies on verified Linux `S_DEAD`/`IS_DEADDIR` (`C-25`).
5. **DB-less `objects/` files (`P-10`):** **always `QUARANTINED`, never auto-deleted**.
6. **Stale `uploaded` documents (`U-11`) & per-doc stale `processing`/`queued` recovery (`P-23`):** 1 txn/row using `SKIP LOCKED` (never calls Phase 1 multi-row `recover_stale_jobs()`).
7. **Retention purge (`C-26`):** delete expired terminal `document_storage_intents` first, then `PURGED` `storage_blobs` with zero referencing intents (`ON DELETE RESTRICT`).

### 7.S Superseded design (v2.x) — retained for traceability only; **do not implement**
> Superseded by §7.1–§7.2. Everything under 7.S.1–7.S.5 (stripe pool, `flock` modes, journal-first reconcile order) is obsolete. It is kept because its analysis of the lock-file unlink race (7.S.1) explains why the proposal removes lock files entirely.

#### 7.S.1 Why per-key lock files are rejected
Unlinking a lock file that another process still holds open lets a third process `O_CREAT` a **new inode** at the same path and obtain a second, unrelated lock (POSIX `flock` binds to the open file description/inode, not the name). Per-key `.lease` files with delete-on-release are therefore **removed from the design**.

#### 7.S.2 Stable stripe-lock pool — SUPERSEDED
- `.locks/stripe-00.lock … stripe-ff.lock`: **256 fixed files**, created once by startup/migration of storage layout (`O_CREAT|O_RDWR`, `0600`), **never unlinked, renamed, truncated or garbage-collected** by any code path. Retained for the life of the storage directory.
- `stripe(storage_key) = sha256(storage_key)[0]`. Distinct keys may share a stripe; that only serialises them (no correctness impact).
- Creation race: `open(O_CREAT)` (without `O_EXCL`) is idempotent and race-free when the file is never removed; concurrent creators receive the same inode.
- Every acquire opens its **own** file descriptor (new open file description) so threads in one process conflict correctly; descriptors are `O_CLOEXEC`.

#### 7.S.3 Lock modes — SUPERSEDED
| Actor | Mode | Held for |
| :--- | :--- | :--- |
| Upload / rekey writer | `LOCK_SH` | blob publish through commit/ambiguity resolution |
| Download / worker reader | `LOCK_SH` | ciphertext read (fully read into bounded memory, then released) |
| Deleter / orphan sweeper / old-blob remover | `LOCK_EX | LOCK_NB` | verify-then-unlink; failure to acquire = **skip, never wait, never delete** |

POSIX: `fcntl.flock`. Windows (development): `msvcrt.locking(fd, LK_NBLCK/…, 1)` on the same stripe files (mandatory byte-range semantics; shared mode is emulated by locking per-actor byte offsets `0..N` — Phase 2A must prove this with the multi-process test or degrade to exclusive-only readers in development).
- Locks vanish automatically on process death (kernel-released), so crashed holders never wedge the pool.
- **Parser sandbox processes never inherit lock descriptors** (`O_CLOEXEC`, `close_fds=True`, sandbox is a separate container, §10); an inherited descriptor would keep a lock alive after parent exit.
- The in-process `ActiveStorageLeaseRegistry` is retained only as a fast path/diagnostic counter; correctness rests on the stripe locks.

#### 7.S.4 Garbage collection — SUPERSEDED
- **Lock files:** none. The pool is bounded (256 files).
- **Intent journals:** removed only after resolution (§6.S.4).
- **Blobs/staging:** reaped by `reconcile_orphaned_blobs`.

#### 7.S.5 `reconcile_orphaned_blobs` order — SUPERSEDED
1. Resolve `.intents/` first (§6.S.4, §8.S).
2. Snapshot `objects/` and `.staging/` entries older than `DOCUMENT_ORPHAN_GRACE_SECONDS`.
3. For each candidate: try `LOCK_EX|LOCK_NB` on its stripe; busy → skip.
4. While holding the lock: batched `WHERE storage_key IN (…)` DB query (discard referenced), then a fresh `SELECT 1 … WHERE storage_key=:k` plus the unresolved-journal check (a journal for that `document_id` blocks deletion).
5. Only if unreferenced, no unresolved journal, past grace, lock held: `unlink` (`dir_fd` anchored), then release lock. The lock file is **not** touched.

---

## 8. Deletion, Account Deletion & Privacy Retention (`C-19`, `C-26`, `C-29`, `C-30`, `P-04`, `P-21`, `P-23`, `OD-12`, `OD-17`, `OD-19`, `OD-23`)

> **PROPOSED `v4.0` (Stages 1–7 reconciled).** Supersedes §8.S. `storage_blobs.user_id` and `document_storage_intents.user_id` **MUST** use `ON DELETE SET NULL` — **never `ON DELETE CASCADE`**.

### 8.1 Single-document deletion
1. `DELETE /api/v1/documents/{document_id}`: authorize by `user_id` predicate; foreign/missing → identical `404`.
2. **One transaction (strict §7.1 lock order):** `documents (1 row FOR UPDATE)` → `storage_blobs (ACTIVE→CLEANUP_PENDING)` → `DELETE documents` → insert `PURGE` intent (`CLEANUP_PENDING`). Creator `UPLOAD` intent stays until `idempotency_expires_at` so retries return **`410 Gone`** (`document_deleted`) instead of re-uploading (`C-26`).
3. Asynchronous purge via sweeper (§7.2); deletion while `processing` allowed if `OD-12` approved (worker's fenced `complete_document_job` gets `rowcount == 0`).
4. **Reader semantics (`C-30`, `P-17`, `OD-17` — Option A best-effort auth):** auth succeeds only at DB check; a concurrent purge before `openat` yields `ENOENT → 404` (download) or clean exit (worker); an already-open FD continues reading until `close(fd)` (unlinking does **not** revoke an open FD!).

### 8.2 Three-phase per-document account deletion *(future `DELETE /users/me`, `P-04` — does NOT exist in repo today)*
1. **Phase 1 (auth revocation & upload fence, `P-21`):** `SELECT id FROM users WHERE id=:uid FOR UPDATE` → `UPDATE users SET is_active=false, token_version=token_version+1 WHERE id=:uid` → `COMMIT`. *(All JWTs invalidated; uploads using `FOR SHARE` + `is_active=true` are strictly fenced.)*
2. **Phase 2 (per-document txns — max 1 `documents` row per txn, deadlock-free vs `recover_stale_jobs`, `P-23`):** for each doc owned by `:uid`, lock 1 `documents` row → flip `storage_blobs` `ACTIVE→CLEANUP_PENDING` → `DELETE documents` → insert `PURGE` (`user_id=NULL`) & scrub creator intent (`user_id=NULL, idempotency_key=NULL, request_fingerprint=NULL`). For each remaining `RESERVED` blob of `:uid`, single-row txn flips `RESERVED→CLEANUP_PENDING` and nulls all PII fields.
3. **Phase 3 (user removal):** `SELECT id FROM users WHERE id=:uid FOR UPDATE` → assert `NOT EXISTS` (`documents` for `:uid` or `RESERVED`/`ACTIVE` `storage_blobs` for `:uid`; else loop back to Phase 2) → scrub any remaining terminal/quarantined rows (`user_id=NULL, idempotency_key=NULL, request_fingerprint=NULL`) → SQL `DELETE FROM users WHERE id=:uid` (**cascades 0 `documents` rows!**) → `COMMIT`.
4. **Crash resumption (`OD-23`):** `is_active=false` alone cannot distinguish admin suspension from interrupted deletion — add an explicit deletion marker before shipping any `DELETE /users/me` route. Optional `BEFORE DELETE` trigger on `documents` (`OD-19`) guards against raw-SQL user/document deletes. Set backlog SLA alert on `user_id IS NULL AND state='CLEANUP_PENDING'`.

### 8.S Superseded design (v2.x) — retained for traceability only; **do not implement**
> Superseded by §8. Relied on `.intents/delete-*.json`, `txid_status` and stripe locks.

`DELETE /api/v1/documents/{document_id}` protocol:
1. Ownership check (`Document.user_id == current_user.id`; else `404`). Read `storage_key`.
2. Write `.intents/delete-<uuid_hex>.json` `{document_id, user_id, storage_key, txid, state:"pre_commit"}` (no content), fsync.
3. In one transaction: `DELETE FROM documents WHERE id=:id AND user_id=:uid`; `SELECT txid_current()` recorded in the journal before `COMMIT`.
4. Outcomes:
| Scenario | Handling |
| :--- | :--- |
| **DB delete committed, blob delete failed** (I/O error, busy lock, process death) | Row is gone, blob remains as an orphan with a **committed** journal; reconciler unlinks it under `LOCK_EX|LOCK_NB` once no reader holds the stripe. Delete API still returns success (data is already unreachable via API). |
| **Commit outcome ambiguous** | Respond `503 delete_outcome_unknown`; **do not unlink**. Resolve via `txid_status` (§6.S.4): `committed` → unlink blob; `aborted` → row still exists, drop journal; unresolved → keep. Client retry of `DELETE` is idempotent (`404`/`204` after resolution). |
| **Active download lease** | Download holds `LOCK_SH` during ciphertext read. Deleter's `LOCK_EX|LOCK_NB` fails → blob retained and reaped later. (On Linux an already-opened fd stays readable even if unlinked; on Windows deletion of an open file fails — both safe.) Reader must open the blob **under lock** and treat `FileNotFoundError` after a deleted row as `404`. |
| **Active worker processing** | Worker reads blob under `LOCK_SH`, releases it after reading ciphertext into bounded memory, then parses in the sandbox. If the row is deleted meanwhile, `complete_document_job`/`mark_document_failed` fenced updates return `rowcount == 0` (Phase 1 contract: lost fence), the worker discards results and **writes nothing back**. No blob is needed after the read, so a still-running parse cannot be harmed by blob removal. A worker that has not yet read the blob finds no row (`claim_document_job` rowcount 0) and exits. |
| **Process crash before orphan reconciliation** | Intent journal + age-based orphan sweep (§7.S.5) recover without operator action; unresolved journals are never auto-deleted. |
5. Deleting a user (`ON DELETE CASCADE`) leaves blobs without journals: covered by the grace-based orphan sweep (§6.S.4 case 3).
6. Blobs are never deleted *before* the DB commit is authoritative. No delete path may skip the stripe lock.

---

## 9. Streaming Multipart Upload Bounds (`C-09`)

`UploadFile`/`request.form()` are prohibited (Starlette spools >1 MiB to unencrypted temp files). Use `python-multipart` `MultipartParser` over `request.stream()` with:

| Control | Bound | Rejection |
| :--- | :--- | :--- |
| `Content-Type` header | ≤ 512 B, `multipart/form-data` + valid boundary | `415`/`400` |
| Boundary | 1..200 B | `400` |
| Total body | ≤ 15,794,176 B (15 MiB + 64 KiB) | `413` |
| Preamble | ≤ 4,096 B | `400` |
| Parts | ≤ 5 (≤ 1 `file`, ≤ 4 scalar structural cap before allowlist check) | `400`/`413` |
| Headers/part | ≤ 8; name ≤ 128 B; value ≤ 2,048 B; total ≤ 8,192 B | `400`/`431` |
| Scalar fields | Allowlist `complaint_id` only (`document_type` **removed** — PROPOSED, `OD-14`, §0.1 #18); ≤ 128 B; sum ≤ 512 B; no duplicates | `400`/`422` |
| `file` part | 1..15,728,640 B | `0` → `422`, over → `413` |

Zero-copy `memoryview` slices into a pre-bounded `bytearray` (length check before extend); completion state machine (`finalize()`, `on_end`, no open part, file part seen) else `400`; buffers zeroed and `parser.close()` in `finally`. The `Idempotency-Key` is a header, not a form field.

---

## 10. Parser Sandbox, Subprocess Boundary & Resource Limits (`C-03`, `C-05`, `C-11`, `C-16`)

### 10.1 What env stripping is — and is not
A child with a stripped environment **still runs under the same OS identity, with the same filesystem view and network namespace** as the backend. It can open the `.env` file, the source tree, `DOCUMENT_STORAGE_DIR` blobs, local sockets (PostgreSQL, Redis) and the network. **Environment stripping and `setrlimit` are hygiene, not filesystem or network sandboxing, and are never described as such in this project.** `setrlimit` does not restrict file access.

### 10.2 Plaintext boundary (`C-03`, unchanged decision)
Model A stays: the parent decrypts one bounded (≤ 15 MiB) document and hands only plaintext to the sandbox; the sandbox never receives encryption keys, DB/JWT secrets, `storage_key`s or blobs. The parent necessarily holds that one plaintext in memory briefly and zeroes buffers afterwards.

### 10.3 Linux production sandbox — Compose sidecar `document-parser-sandbox` (`OD-05`, proposal)
Built from approved infrastructure (Docker + Compose). One document per container lifetime.

| Requirement | Mechanism |
| :--- | :--- |
| Dedicated unprivileged identity | Image `USER 10001:10001`, no shell login, not root, distinct from the backend's uid; no `sudo`/setuid binaries |
| Restricted filesystem mounts | `read_only: true` rootfs; only `/work` (`tmpfs`, `noexec,nosuid,nodev`, `size=96m`, mode 0700) writable; **no bind mounts or volumes** except the IPC socket directory |
| No application source/config access | Image contains only parser runner + tesseract + libs; no `backend/` source, no `.env`, no `DOCUMENT_STORAGE_DIR`, no keys, no docker socket, no `.git`; no secrets in container env |
| No unrelated blobs | Storage volume is mounted only in the backend/worker service, never in the sandbox |
| No network | `network_mode: none` (loopback only); IPC is a Unix-domain socket on a dedicated `parser-ipc` volume holding nothing else; no DNS, no outbound |
| Restricted syscalls / capabilities | `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true, seccomp=<project profile>]`. Project seccomp profile derives from Docker's default and additionally denies `ptrace`, `process_vm_*`, `mount`/`umount2`, `unshare`/`setns`, `clone3`, `io_uring_*`, `bpf`, `keyctl`, `perf_event_open`, `userfaultfd`, `kexec_*`, `socket` for non-`AF_UNIX`; `execve` allowed (Tesseract). *Note: seccomp inspects syscall numbers and scalar arguments only — it **cannot** reliably inspect executable or file pathname strings; filesystem isolation comes from container mount/rootfs/user boundaries, never seccomp.* Profile is tested (§15), not assumed |
| Explicit FD allowlist | Supervisor calls `close_range(3, ~0)` except the accepted IPC socket fd (and the stdio fds), sets `O_CLOEXEC` on all else; the Tesseract child is exec'd with only 0/1/2. A test enumerates `/proc/self/fd` |
| Process / memory limits | `pids_limit` (empirical, §10.5), `mem_limit` = `memswap_limit` (§11), `cpus`, `ulimits: nofile, core=0, fsize, cpu` plus in-process `RLIMIT_CPU/FSIZE/NOFILE/CORE` as defence in depth |
| Safe cleanup & termination | Supervisor owns the job in its own process group; on timeout/frame violation the **backend closes the socket and the supervisor `SIGKILL`s the group**, then **exits**; Compose `restart: always` yields a pristine container (fresh rootfs/tmpfs) for the next job. Backend also `docker`-independent: no docker socket is ever exposed to the backend; replicas are statically configured (`DOCUMENT_MAX_CONCURRENT_JOBS` replicas, one socket each) |
| Hidden from the backend's other users | Sandbox uid has no write access to `parser-ipc` outside its own per-replica socket path |

Production start-up **fails closed** if `DOCUMENT_SANDBOX_MODE != "container"` while `ENVIRONMENT=production`, or if the sandbox health/self-test (cannot read `/proc/1/environ` of other containers, cannot open sockets, cannot write outside `/work`) fails. The `PHASE_2B_LIVE_EXECUTION_ENABLED` posture is unchanged.

A compromised parser therefore reaches at most one user's already-decrypted document plus a throw-away container; its output is untrusted and size-validated by the parent.

*Fallback proposal (not selected):* `bubblewrap`/`nsjail` inside the backend container (new component; requires user namespaces that Docker's default seccomp denies) — only with explicit approval.

### 10.4 Development-mode (`DOCUMENT_SANDBOX_MODE="subprocess"`)
Windows/Linux dev: spawn `python -m app.services.document_parse_runner` with `preexec_fn=None`, `close_fds=True`, stripped env, limits self-applied in the fresh single-threaded child before native imports (POSIX only; `resource` is unavailable on Windows), parent wall-clock timeouts (`DOCUMENT_PARSE_TIMEOUT_SECONDS` *proposed*, `DOCUMENT_OCR_TIMEOUT_SECONDS=30.0` existing), `proc.kill()` + `wait()` cleanup, optional Windows Job Object (`KILL_ON_JOB_CLOSE`, process-memory limit).
**Honest limitations of this mode:** same OS identity; full filesystem and network access of the backend user; no syscall filtering; Windows has no `RLIMIT_*`, no seccomp, no fd allowlist beyond `close_fds`. It **must not be used for real user documents in production**; the app logs a one-time warning and refuses it when `ENVIRONMENT=production`.

### 10.5 Process/thread limits — `RLIMIT_NPROC=0` withdrawn (`C-16`)
- `RLIMIT_NPROC` counts **all tasks (processes *and* threads) of the real UID**, is enforced at `fork`/`clone` (including `CLONE_THREAD`), and `0` makes every clone fail with `EAGAIN` for an unprivileged uid. It is not a per-process limit and is not a reliable "no-fork" switch. Setting it to `0` would break any native thread creation (Tesseract/OpenMP and Leptonica thread pools, glibc helper threads, PDFium/Pillow worker threads if enabled) and would also prevent the supervisor from exec'ing Tesseract.
- **Decision:**
  1. Primary control: container cgroup `pids.max` (`pids_limit`) set from **measured** peak thread/process counts (`/proc/<pid>/status:Threads`, `pids.peak`) × safety margin **[UNVERIFIED — set only after the Phase 2A Linux benchmark]**.
  2. Make runtime thread creation small and deterministic: `OMP_THREAD_LIMIT=1`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MALLOC_ARENA_MAX=2`, Tesseract `--oem 1`, single page at a time; the parse runner itself stays single-threaded.
  3. Process creation control via seccomp (`clone3` denied → glibc falls back to `clone`; `fork`/`vfork` permitted only until Tesseract is exec'd; supervisor locks the profile by dropping further `execve` after Tesseract start is **not** attempted unless measured to be compatible).
  4. `RLIMIT_NPROC` may be set **only** as `measured_peak + margin` for the dedicated sandbox uid (meaningful because that uid owns nothing else). Never `0`.
- Verification (§15): benchmark records peak `Threads` for PDF render, DOCX parse and Tesseract with `eng+hin+guj`; a test proves the chosen limits do not break an OCR run and that exceeding `pids_limit` fails the job cleanly (no hang, sanitized error `parser_resource_limit`).

### 10.6 Bounded IPC (`C-06`)
Frame format `[1B type][4B big-endian uint32 length][payload]`, concurrent drain (writer thread, stderr drainer, frame reader — or the equivalent concurrent socket I/O in container mode). The **declared length is validated against the per-type cap before any payload allocation or read**; payload is then read into a preallocated bounded buffer in ≤ 64 KiB chunks.

| Type | Direction | Cap |
| :--- | :--- | :--- |
| `0x01 METADATA` (JSON) | sandbox → parent | ≤ 64 KiB |
| `0x02 TEXT` (UTF-8 chunk) | sandbox → parent | ≤ 4 MiB |
| `0x03 PAGE_PNG` | **inside sandbox only** (render stage → OCR stage) | ≤ 16 MiB (§11) |
| `0x04 ERROR` | sandbox → parent | ≤ 16 KiB |

- Parent-bound stream cumulative cap: **48 MiB**. `stderr`: first 8 KiB retained, 1 MiB total ceiling → kill.
- Violations (EOF mid-frame, unknown type, zero/oversized length, cumulative overflow, invalid UTF-8 in `TEXT`) → kill, teardown, join, fenced `mark_document_failed`. Partial frames are never consumed.
- `PAGE_PNG` frames are **never sent to the parent**; the parent never allocates raster buffers (this resolves how `PAGE_PNG` coexists with the container sandbox: render and OCR both run inside the sandbox).

### 10.7 Two-stage supervisor, direct `tesseract` CLI & cancellation *(PROPOSED — summary only; `PENDING CLAUDE PROPOSAL`)*
- PDF/image parsing and Tesseract run as two stages under a small supervisor inside the sandbox container (§0.1 #13).
- Direct `tesseract` CLI invocation via stdin/stdout; `pytesseract` dropped (`OD-11`, §2, §0.1 #14).
- DB-derived cancellation + `CANCEL` frame + socket-bound job lifetime + `SIGKILL` of the process group (§0.1 #15).
- Full protocol specification, frame schemas, and error handling were **not supplied** → `PENDING CLAUDE PROPOSAL` (§20).

---

## 11. Memory Budgets, Image Limits & Linux Benchmarking (`C-07`, `C-17`, `C-18`)

### 11.1 Measurement separation
| Class | Source | May set production defaults? |
| :--- | :--- | :--- |
| Windows development | Local Python 3.12.6: `WorkingSet64` ≈ 4.75 MiB, `PrivateMemorySize64` ≈ 0.86 MiB, `VirtualMemorySize64` ≈ 4.05 GiB after importing `time, ssl, sqlite3, cryptography, pypdf` (previously recorded) | **No.** Windows virtual-size numbers are reservation artefacts and say nothing about Linux `RLIMIT_AS`. |
| Linux container | Phase 2A/2E benchmark inside the **actual sandbox image** under the final cgroup/seccomp settings | **Only this.** |

**No Linux `RLIMIT_AS` default is claimed.** The earlier `1536–2048 MiB` figure is withdrawn as a *number*; `DOCUMENT_PARSER_RLIMIT_AS_MB` has no shipped default until measured (`OD-02`). Until then it is required config in container mode and sandbox start-up fails closed if unset in production.

### 11.2 Required Linux benchmark record (per workload, per run, Linux image)
| Metric | Source |
| :--- | :--- |
| `VmPeak` | `/proc/<pid>/status` (sampled at exit via `memory.peak` / `VmPeak` before reap) |
| `VmHWM` | `/proc/<pid>/status` |
| cgroup memory peak | cgroup v2 `memory.peak`, `memory.events` (`oom`, `oom_kill`), `pids.peak` |
| Parser initialization baseline | after imports (`pypdf`, `pypdfium2`, `Pillow`), before reading input |
| PDF rendering peak | worst 50-page, 15 MiB, max-page-area scanned PDF at the §11.3 raster cap |
| OCR peak | worst-case 9 MP image, `eng+hin+guj`, each language pack plus combined |
| DOCX peak | max-size DOCX incl. zip-bomb fixtures |
| Failure behaviour under pressure | with deliberately low `RLIMIT_AS` and with low cgroup `memory.max`: record whether failure is `MemoryError`, `SIGSEGV`, exit 137 (OOM kill) or hang; assert it maps to failed job with sanitized `parser_resource_limit`/`parser_oom` and no retry storm (bounded by `DOCUMENT_MAX_PROCESSING_ATTEMPTS=3`) |

Production defaults = measured `VmPeak` (worst case) × margin for `RLIMIT_AS` **only if** `RLIMIT_AS` is retained (it may be dropped in favour of cgroup `memory.max` alone if glibc/PDFium mappings make it unreliable — decided by data), with `memory.max` above measured `memory.peak` plus margin. Results are recorded in a committed benchmark report with image digest and kernel version; absent a report, Exit Criterion 2 (§18) fails.

### 11.3 Raster dimensions and the 16 MiB `PAGE_PNG` cap (`C-18`)
**Incompatibility found:** a 25,000,000-pixel image is 75 MB as raw 8-bit RGB (25 MB grayscale); worst-case (incompressible) PNG ≈ raw size, so a 16 MiB frame **cannot** be guaranteed for 25 MP images. Resolution:

| Item | Rule |
| :--- | :--- |
| Input image limit | Unchanged: reject if `width*height > DOCUMENT_MAX_IMAGE_PIXELS` (25,000,000); Pillow `MAX_IMAGE_PIXELS = 25,000,000` and `DecompressionBombWarning` **escalated to error** |
| OCR raster mode | Convert to 8-bit grayscale (`L`), EXIF stripped; alpha flattened on white |
| **OCR raster pixel cap** | `OCR_MAX_RASTER_PIXELS = 9,000,000` and longest side ≤ 4,200 px (≈ 300 DPI A4 = 2,480×3,508 ≈ 8.7 MP) |
| PDF pages | Render DPI chosen per page: `dpi = min(300, floor(sqrt(9e6 / area_in²)))`; page whose MediaBox is absurd (any side > 200 in or area > 9e6 px at 72 DPI) → `parser_page_too_large` failure |
| Images above the cap (≤ 25 MP) | **Controlled downscale** (Lanczos, aspect preserved) to the cap before OCR; recorded in metadata as `ocr_downscaled=true` and surfaced in `limitations` as `"ocr_image_downscaled"`; never silently |
| PNG encoding | `compress_level=1`, `optimize=False`, mode `L`, no ancillary chunks |
| **Maximum encoded frame size** | Worst case = raw 9,000,000 B + 1 filter byte/row (≤ 4,200) + zlib stored-block overhead (≲ 0.1 %) + headers ≈ **≤ 9.1 MB < 16 MiB (16,777,216 B)**, so the cap is satisfied **by construction**; the cap is still enforced (declared length checked pre-allocation; oversized → kill + `parser_frame_too_large`, never truncation) |
| Aggregate budget | Pages are rendered and OCR'd **one at a time**; at most one `PAGE_PNG` buffer lives. Internal render→OCR stream cumulative cap = **256 MiB** per job (exceeded → fail `ocr_budget_exceeded`). Parent-bound stream stays ≤ 48 MiB; extracted text ≤ 2,000,000 chars (`BoundedTextAccumulator`, `truncated` only when a 2,000,001st char is discarded) |

Residual risk: downscaling 25 MP photographs to 9 MP may lower OCR quality for small Hindi/Gujarati glyphs; accuracy must be measured on a fixture set (`OD-07`) before the cap is finalised.

---

## 12. Backend API Contract (`C-20`)

All routes under `/api/v1/documents`, `get_current_user`, ownership filters on every query (foreign IDs → `404`), Redis fail-closed rate limiting, consistent JSON error payloads (`400,401,403,404,409,413,415,422,429,500,503`).

### 12.1 Canonical route table (single source of truth)
| Method | Path | Notes |
| :--- | :--- | :--- |
| **`POST`** | **`/api/v1/documents/upload`** | **Canonical upload route.** `multipart/form-data` + required `Idempotency-Key`. Returns `201 Created` (new) / `200 OK` (idempotent replay) with `DocumentOut`; processing is enqueued (`202` is **not** used) |
| `GET` | `/api/v1/documents` | `DocumentListOut`; filters `complaint_id`, `processing_status`; `limit`/`offset` |
| `GET` | `/api/v1/documents/{document_id}` | `DocumentDetailOut` |
| `GET` | `/api/v1/documents/{document_id}/text` | `DocumentTextOut` (`limitations` carries `text_truncated`/`low_ocr_confidence`) |
| `GET` | `/api/v1/documents/{document_id}/download` | Decrypted attachment; `nosniff`, `no-store`, sanitized `Content-Disposition` |
| `POST` | `/api/v1/documents/{document_id}/retry` | `202`; accepts `DocumentProcessRequest` (`force_ocr`); only `failed` rows |
| `DELETE` | `/api/v1/documents/{document_id}` | `204` (§8) |

**Reconciliation of prior inconsistencies:**
- Earlier plan draft: `POST /api/v1/documents` — **superseded** by `/documents/upload`.
- `API.md` line ~205 and `frontend/src/services/documentService.ts` already use `/documents/upload` → the canonical choice requires **no frontend change** and keeps Phase 3 deferred.
- `API.md` lists `POST /documents/{id}/analyze` (PyMuPDF, "return facts for confirmation"); this plan has **no** `/analyze`. Phase 2 implementation must replace that row with `/retry` and `/text` (docs sync below). Fact confirmation remains a later, separate milestone.
- Status vocabulary is the Phase 1 enum (`uploaded|queued|processing|processed|failed`), **not** `pending|completed` (that earlier frontend wording is corrected).
- `DocumentTextOut`/`DocumentDetailOut` names replace the earlier invented `DocumentDetailResponse`.

### 12.2 Consistency checklist (must all match `POST /api/v1/documents/upload`)
| Artefact | Location | Action (performed in Phase 2 / 3, **not now**) |
| :--- | :--- | :--- |
| API matrix | `API.md` | Keep upload row; replace `/analyze`; add `/text`, `/download`, `/retry`, `Idempotency-Key`, error codes (Phase 2 docs sync) |
| FastAPI router | `backend/app/api/v1/endpoints/documents.py` (to be created) | `@router.post("/upload")` on prefix `/documents` |
| Frontend BFF proxy | `frontend/src/app/api/v1/[...path]/route.ts` | Phase 3: verify generic pass-through of `/documents/upload` multipart streaming and `Idempotency-Key` header; same-origin mutation check |
| `documentService` | `frontend/src/services/documentService.ts` | Already `/documents/upload`; Phase 3 adds `Idempotency-Key` + real status mapping |
| Examples | `API.md`, `SETUP.md` | `curl -H "Idempotency-Key: …" -F file=@… /api/v1/documents/upload` |
| Tests | `backend/tests/` | Router test asserts exactly this path and that `POST /api/v1/documents` is **not** a registered upload route (`405/404`) |
| Documentation | `FEATURE.md` (`FEAT-017`), `PLAN.md` (`M2-04`), `DATABASE.md`, `SETUP.md` | Updated in the implementing change set (`AGENTS.md` §7) |

### 12.3 Proposed API Amendments *(PROPOSED — pending owner approval)*
- **Multipart upload fields (`OD-14`, §9):** `document_type` is removed from the allowlist; only `complaint_id` is accepted alongside `file` and the `Idempotency-Key` header.
- **Idempotency errors (§6.7, `OD-13`):** in-flight `RESERVED` → `409` + `Retry-After`; `COMMITTED` with different fingerprint → `422 idempotency_key_reuse` *(supersedes v2.x `409 idempotency_key_reused`)*; fenced `CLEANUP_PENDING`/`DONE` → `409 idempotency_key_consumed`; `COMMITTED` replay whose document was deleted since → `410` (stable error code).
- **Upload failure / unknown-outcome handling:** subject to **`C-25` / `P-16`** empirical Linux `ext4`/`xfs` proof (`OD-15`, §6.3, §6.5).

---

## 13. Proposed Configuration (additions require owner approval; none exist today)

| Setting | Purpose |
| :--- | :--- |
| `DOCUMENT_SANDBOX_MODE` (`container`\|`subprocess`) | Production must be `container` (§10.3) |
| `DOCUMENT_PARSE_TIMEOUT_SECONDS` | Parse wall clock (OCR timeout setting already exists) |
| `DOCUMENT_ORPHAN_GRACE_SECONDS` (default 3600) | Legacy v2.x orphan age floor (formerly §6.S.4, §7.S.5); **grace alone never authorizes deletion (`C-22`)**. Sweeper cadence/TTL role under PostgreSQL intents is `PENDING` (`OD-03`, §7.2) |
| `DOCUMENT_MAX_DB_TX_SECONDS` | Proposed PostgreSQL session timeout ceiling (`statement_timeout` / `idle_in_transaction_session_timeout`, §6.5); v2.x `≤ grace/2` coupling is superseded by the fence CAS design (exact defaults pending review) |
| `DOCUMENT_PARSER_RLIMIT_AS_MB`, `DOCUMENT_PARSER_PIDS_MAX` | **No default** until Linux benchmark (§11.2, §10.5) |
| `DOCUMENT_OCR_MAX_RASTER_PIXELS` (default `9_000_000`) | §11.3 |
| `DOCUMENT_IDEMPOTENCY_TTL_SECONDS`, `DOCUMENT_INTENT_AUDIT_TTL_SECONDS` | Configurable retention policies (`OD-16`, `C-26`; **no default approved yet**) |
| `DOCUMENT_LOCAL_MAX_CONCURRENT_UPLOADS`, `DOCUMENT_GLOBAL_MAX_CONCURRENT_UPLOADS`, `DOCUMENT_USER_MAX_INFLIGHT_UPLOADS`, `DOCUMENT_LOCAL_MAX_CONCURRENT_DOWNLOADS`, `DOCUMENT_GLOBAL_MAX_CONCURRENT_DOWNLOADS` | Two-layer admission control (`C-28`, `P-19`, `OD-20`; **[UNVERIFIED]** hypotheses pending Linux benchmark `OD-02`) |
| `DOCUMENT_UPLOAD_BODY_TIMEOUT_SECONDS`, `DOCUMENT_UPLOAD_SLOT_TTL_SECONDS`, `DOCUMENT_UPLOAD_RESERVATION_LEASE_SECONDS` | Must satisfy `body_timeout < slot_ttl <= reservation_lease` (`P-19`) |
| PostgreSQL session timeouts & pool sizing (`statement_timeout`, `idle_in_transaction_session_timeout`, `lock_timeout`, `tcp_user_timeout`, `pool_size`, `max_overflow`) | Still open (`P-02`; `backend/app/db/session.py` currently configures none) |

All reuse existing settings otherwise: `DOCUMENT_STORAGE_DIR`, `DOCUMENT_ENCRYPTION_KEY`, `DOCUMENT_ENCRYPTION_KEY_VERSION`, `DOCUMENT_LEGACY_ENCRYPTION_KEYS`, `DOCUMENT_MAX_*`, `DOCUMENT_OCR_LANGUAGES`.

---

## 14. Parsing Pipeline (unchanged formats)
1. **PDF:** `%PDF-` magic; `pypdf` native text first (recorded as `extraction_method='pymupdf_text'`, see §3.6); page count > 50 → reject; low-text → render (≤ 50 pages, §11.3) → OCR → `mixed_pdf_ocr` or `ocr_tesseract`.
2. **PNG/JPEG:** magic-byte validation, Pillow limits (§11.3), EXIF strip, OCR (`ocr_tesseract`), mean confidence → `low_ocr_confidence`.
3. **DOCX:** zip + XML via `defusedxml`; bounded entries/uncompressed size/ratio; extraction `docx_xml`; no macros executed; no external entity/network.
4. Legacy `.doc`, WebP, plain text, anything else → `415`/`422`. Client `Content-Type`/filename are never trusted.

---

## 15. Threat Matrix & Verification Matrix

### 15.1 Threats *(reflects PROPOSED PostgreSQL-intent design; superseded journal / stripe-lock / `txid_status` mechanisms removed)*

> [!NOTE]
> Mitigations marked **PROPOSED** require owner approval (`OD-01`–`OD-14`). Mitigations citing **OPEN** findings (`C-25`–`C-30`) are **incomplete** and must not be claimed as verified guarantees.

| ID | Threat | Mitigation (Status) |
| :--- | :--- | :--- |
| T-01 | Data loss or orphan blob after ambiguous `COMMIT` / "no row ≠ rolled back" | 2-table `storage_blobs` + `document_storage_intents`, CAS fencing, `staging/<sid>/` capability fence (`C-01`, `C-14`, `C-21`, `C-22`, `C-25`, `P-16`, **PROPOSED / `OD-10`**; **empirical Linux `S_DEAD` + `renameat2` test required**). |
| T-02 | Blob clobber / publication TOCTOU / unsupported hard links | Linux startup probe + `renameat2(RENAME_NOREPLACE)` preferred (`OD-15`, `P-11`; `linkat` fallback) + pre-created 256 shard dirs + dual `fsync` (`P-09`) + `EIO` discard (`P-13`) (`C-02`, `C-15`, **PROPOSED**, Linux-only; `[UNVERIFIED]`). |
| T-03 | Parser RCE reads secrets, source, other users' blobs, network | Container sandbox, no mounts/network/caps, two-stage supervisor (`C-11`, `C-24`, **PROPOSED / `OD-05`**; §10.7 `PENDING CLAUDE PROPOSAL`). Seccomp does **not** inspect pathnames. |
| T-04 | Orphan sweep deletes in-use blobs / concurrency races | PostgreSQL row locks + CAS + `SKIP LOCKED` + `C-25` `rmdir` fence — **no lock files exist** (`C-04`, `C-13`, `P-16`, **PROPOSED / `OD-10`**; **`C-25` empirical gate**, **`C-28` pending benchmark**). |
| T-05 | `preexec_fn` deadlock; NPROC=0 breaking threads | No `preexec_fn`; `RLIMIT_NPROC=0` withdrawn; measured `pids_limit` (`C-05`, `C-16`, **PROPOSED**; `[UNVERIFIED]` until Linux benchmark). |
| T-06 | Pipe deadlock / oversized frame / stderr flood | Concurrent drains, pre-allocation length checks, 9 MP `PAGE_PNG` cap (`C-06`, `C-18`, **PROPOSED**). |
| T-07 | False OOM / unverified limits from Windows data | Linux-only benchmark gate (`C-07`, `C-17`, **PROPOSED / `OD-02`**). |
| T-08 | Exact-2M-char truncation misflag | Accumulator flag in encrypted JSON envelope (`C-08`, **PROPOSED**; Phase 1 `limitations` contract **APPROVED**). |
| T-09 | Multipart DoS / unexpected fields | Bounded `MultipartParser`; `complaint_id` only (`document_type` removed) (`C-09`, **PROPOSED / `OD-14`**). |
| T-10 | Symlink/dir swap | Linux `dir_fd` / `O_NOFOLLOW` chain (`C-10`, **PROPOSED**; Windows native storage superseded). |
| T-11 | IDOR on upload/download/retry/delete | JWT + `user_id` filters + atomic `complaints WHERE id=:cid AND user_id=:uid FOR SHARE` in `Txn F` (`P-24`, **PROPOSED**). |
| T-12 | Blob deleted under reader/worker / account deletion / key rotation | Atomic `DELETE` + `PURGE` intent + Option A best-effort reader (`ENOENT→404`, `C-30`, `P-17`, `OD-17`) + 3-phase per-doc account deletion with `FOR UPDATE`/`FOR SHARE` & PII scrub (`C-26`, `P-21`, `P-23`) + `UPDATE ... RETURNING` frozen `ClaimedDocumentJob` (`P-20`, `P-22`) + rotation guard (`P-07`, `P-12`). |
| T-13 | Duplicate/ghost uploads on retry | Unique `(user_id, idempotency_key)` index + random stored `document_id` + SHA-256 `request_fingerprint` (`C-14`, `C-23`, **PROPOSED / `OD-10`, `OD-13`**). |
| T-14 | API drift between docs/router/frontend | Canonical `POST /api/v1/documents/upload` + router test (`C-20`, **PROPOSED / `OD-08`**). |

### 15.2 Required Tests (Categorized by Approval Status — **No test code written in this task**)

> **Retired v2.x tests (REMOVED from active plan — do not re-add):**
> - *`txid_status`-authoritative tests:* `test_upload_ambiguous_commit_aborted_deletes_blob_only_after_txid_status_aborted`, `test_no_row_found_but_txid_in_progress_retains_blob`, `test_rekey_ambiguous_commit_resolved_via_txid_status` (**SUPERSEDED**, §6.6).
> - *Filesystem journal-first tests:* `test_db_unreachable_retains_blob_and_journal`, `test_journal_written_before_commit_dispatch`, `test_crash_before_reconcile_recovered_from_journal` (**SUPERSEDED**, §6.S).
> - *Stripe-lock pool tests:* `test_lock_pool_created_once_and_never_unlinked`, 3-process stripe `LOCK_SH`/`LOCK_EX|NB` contention test, `test_lock_fd_not_inherited_by_child`, `test_reconcile_skips_paused_writer_beyond_grace`, `test_delete_never_unlinks_without_exclusive_lock` (**SUPERSEDED**, §7.S).
> - *Obsolete no-migration check:* `test_no_new_migration_in_phase2` (conflicts with proposed `OD-10`; replaced by verifying the Phase 1 `documents` schema/migrations remain untouched).

#### 15.2.1 Tests for Approved Phase 1 Contracts *(valid today; do not modify Phase 1 contracts)*
| Area | Test specification |
| :--- | :--- |
| **Phase 1 schema & names (`C-12`)** | `test_phase2_uses_only_existing_document_columns` (introspect `Document` + scan new modules for banned names in §3.1); `test_phase1_documents_schema_and_migrations_unchanged` (no altered column/constraint on `documents`, existing migrations untouched); `test_worker_fence_unchanged_by_phase2` (reuse Phase 1 fence tests) |
| **Existing encryption & AAD contracts (Unit 2A-1 — PASSING)** | `backend/tests/test_document_crypto.py` (`19` tests) + `backend/tests/test_document_models_and_config.py` (`11` tests) — `30 passed` verifying `DocumentKeyring`, `build_document_file_aad`, `build_document_text_aad`, `AES_GCM_NONCE_BYTES = 12`, SHA-256 checks, and deterministic `DocumentTextEnvelope` `v=1` |
| **Format, quota & isolation policy** | `test_rejects_legacy_doc_webp_txt`; `test_pdf_over_50_pages_rejected`; `test_quota_100mib_and_50_docs`; `test_private_docs_never_indexed_in_chromadb`; `test_ownership_404_for_foreign_documents` |
| **Offline baselines** | Full offline `pytest` (`338+` existing + approved new); `GET /api/v1/health`; frontend checks only when Phase 3 lands |

#### 15.2.2 Tests for Proposed Architecture *(write only after corresponding `OD-*` approvals — see §15.2.4 for blocked items)*
| Area | Test specification |
| :--- | :--- |
| **Publication (`C-02`, `C-15`, Linux-only)** | `test_atomic_publish_concurrent_barrier_no_clobber`; `test_publish_retries_fresh_key_on_eexist`; `test_staging_cleaned_on_collision`; `test_probe_fails_closed_without_hardlink_support` (mock `ENOTSUP`); `test_probe_rejects_rename_that_overwrites`; `test_production_refuses_non_linux_or_network_mount`; `test_never_calls_os_replace` (static scan); Linux `ext4`/`xfs` capability probe test (`[UNVERIFIED]` until run on Linux). *(Windows NTFS/non-NTFS probe tests retired with the Linux-only storage proposal, §5.)* |
| **Sandbox (`C-11`, `OD-05`)** | Linux/container-only: `test_sandbox_runs_as_unprivileged_uid`; `…cannot_read_app_source_or_env`; `…cannot_see_document_storage_volume`; `…no_network_connect_fails`; `…seccomp_denies_ptrace_mount_unshare`; `…fd_allowlist_only` (`/proc/self/fd`); `…pids_limit_enforced`; `…memory_limit_kills_cleanly`; `…tmpfs_wiped_between_jobs`; `…container_recycled_after_timeout`; `test_production_refuses_subprocess_mode`. Dev-mode: `test_parser_child_env_strips_all_app_secrets` (**hygiene only; asserts nothing about filesystem isolation**), `test_popen_invoked_without_preexec_fn`, `test_parser_kills_runaway_subprocess_on_timeout`, `test_docs_do_not_claim_env_stripping_is_sandboxing` |
| **Threads & limits (`C-16`)** | `test_no_rlimit_nproc_zero_anywhere` (static); Linux benchmark verification (`pids.peak`, `Threads`) |
| **Linux memory (`C-17`)** | `bench_linux_memory_report` producing the §11.2 record (VmPeak, VmHWM, cgroup peak, baseline, PDF/OCR/DOCX peaks, pressure behaviour); `test_no_rlimit_as_default_without_report`; `test_oom_maps_to_failed_job_no_retry_storm` |
| **IPC & image (`C-06`, `C-18`)** | `test_ipc_concurrent_pipes_prevent_deadlock`; `test_ipc_kills_on_oversized_frame_header_before_alloc`; `test_ipc_stderr_flood_and_partial_frame`; `test_page_png_worst_case_under_16mib` (incompressible noise at 9 MP); `test_25mp_image_downscaled_with_limitation_flag`; `test_over_25mp_rejected_before_decode`; `test_decompression_bomb_warning_is_error`; `test_render_dpi_capped_per_page`; `test_internal_stream_budget_exceeded_fails_job` |
| **Truncation (`C-08`)** | `test_exact_2000000_chars_not_truncated`; `test_2000001_sets_truncated`; `test_envelope_roundtrip_preserves_flags`; `test_flags_surface_as_limitations_codes` |
| **Multipart (`C-09`, `OD-14`)** | Oversized content-type/boundary/preamble; excess parts/headers/fields; **`document_type` rejected as disallowed scalar field**; requires `finalize`+`on_end`; buffers zeroed and parser closed on error |
| **Path safety (`C-10`)** | `test_storage_rejects_symlinks_and_path_traversal` (Linux `dir_fd`/`O_NOFOLLOW`) |
| **API (`C-20`, `OD-08`)** | `test_upload_route_is_documents_upload`; `test_documents_root_post_not_registered`; `test_idempotency_header_required`; `test_api_md_matches_router` (doc-vs-OpenAPI path diff) |
| **Copy-on-write rekey (non-txid)** | `test_rekey_reencrypts_text_envelope_with_new_key_version` (detailed failure-mode tests pending §6.8 full spec) |
| **Uploaded-doc recovery (`U-11`)** | `test_periodic_scan_requeues_stale_uploaded_documents` (new Phase 2 service; Phase 1 `recover_stale_jobs` untouched) |

#### 15.2.3 Tests for Unresolved Findings *(specification placeholders only — NOT runnable/finalizable until resolved)*
| Finding | Status | Test objective once architecture is resolved |
| :--- | :--- | :--- |
| **`C-25` / `P-16` (BLOCKER)** | **Blocked (empirical)** | Linux `ext4`/`xfs` `S_DEAD`/`IS_DEADDIR` test + 10k-iteration `renameat2`/`unlinkat`/`rmdir` barrier test + DB-less empty `staging/` sweep — expect 0 blobs in `objects/` after `PURGED` |
| **`C-26` / `P-21` / `P-23`** | **Conditional** | Real PG matrix: `FOR UPDATE` vs `FOR SHARE` vs `FOR NO KEY UPDATE` on `users`; 3-phase account deletion interleavings 1–6 incl. tied `created_at` vs `recover_stale_jobs()`; PII scrubbing across all states; `410` replay after doc delete |
| **`C-27`** | **SOURCE NOT AVAILABLE** | Blocked until original finding text supplied or formally waived |
| **`C-28` / `P-19`** | **Conditional** | Multi-worker Linux load test + Redis Lua atomic acquire/renew/release + cancellation mid-`to_thread` verifying `asyncio.Semaphore` held until thread exits (no cross-thread release) |
| **`C-29`** | **Conditional** | Real PG DDL tests: legal `(kind, state)`, duplicate `PURGE`/creator rejection, rotation `old → CLEANUP_PENDING` before `new → ACTIVE` ordering, `ON DELETE RESTRICT` retention order |
| **`C-30` / `P-17`** | **Conditional** | Option A best-effort auth: delete-before-`openat` returns `404` (never `500`), open FD finishes after `unlink`, worker discards result (`rowcount == 0`) |
| **`P-05` / `P-07` / `P-09` / `P-20` / `P-22` / `P-24`** | **Conditional** | `BaseHTTPMiddleware` streaming disconnect test; `dm-flakey` `fsync` crash test; stall W1 post-claim → recover → rotate `v1→v2` → W2 claims `2` → W1 fails `expected_attempt=1`; `Txn F` foreign/deleted complaint returns `404` under `FOR SHARE` |

#### 15.2.4 Tests That Must NOT Be Written Until the Architecture Decision Is Approved
- **Upload publication / cleanup fence ordering tests** (`staging/<sid>/` `S_DEAD`/`IS_DEADDIR`, `renameat2(RENAME_NOREPLACE)` vs `unlinkat`/`rmdir`, ambiguous-commit cleanup, DB-less empty `staging/` sweep) — **blocked until `C-25` / `P-16` / `OD-15` approved and executed on target Linux `ext4`/`xfs`**.
- **`document_storage_intents` DDL, migration, multi-session CAS concurrency, and idempotency tests** (replacing the retired 3-process stripe-lock test — e.g. concurrent same-key inserts, `lock_timeout` ghost-tx fencing, `422` vs `409` fingerprint mismatch, replay `410`) — **blocked by `OD-10`, `OD-13`, `C-25`, `C-26`, `C-29`**.
- **Delete + `PURGE` intent and `ON DELETE CASCADE` purge tests** (including delete-while-processing cancellation) — **blocked by `OD-10`, `OD-12`, `C-26`, `C-29`, `C-30`, and §10.7 `PENDING CLAUDE PROPOSAL`**.
- **Copy-on-write rotation failure/retry/concurrent-processing tests** — **blocked by `OD-10` and missing §6.8 detailed spec (`PENDING CLAUDE PROPOSAL`)**.
- **Direct `tesseract` CLI two-stage supervisor & `CANCEL` frame tests** — **blocked by `OD-11` and missing §10.7 spec (`PENDING CLAUDE PROPOSAL`)**.
- **Hardcoded `DOCUMENT_PARSER_RLIMIT_AS_MB` / `pids_limit` assertions** — **blocked by `OD-02` Linux benchmark report**.
- **Upload semaphore & per-user in-flight cap assertions** — **blocked by `C-28`**.
- **OCR downscale quality-acceptance thresholds (Hindi/Gujarati)** — **blocked by `OD-07` fixture evaluation**.

---

## 16. Dependency-Aware Implementation Roadmap (`v4.0`)

- **Unit 2A-1 — Document Cryptography (`DONE`, tested):** `backend/app/services/document_crypto.py`, `backend/tests/test_document_crypto.py`, `cryptography==51.0.1` pinned in `backend/requirements.txt` (`30 passed`).
- **Unit 2A-2 — Architecture Plan Reconciliation (`v4.0`, THIS TASK):** Reconciled `docs/architecture/M2-04-PHASE-2-IMPLEMENTATION-PLAN.md` across Stages 1–7. **Stop here and wait for owner approval before starting Unit 2A-3.**
- **Unit 2A-3 — Storage Models & Additive Migration *(gated on `OD-10`, `OD-16`, `OD-17`, `OD-19`)*:** `storage_blobs` + `document_storage_intents` models, single additive migration after `f2b5d7e8a9c1`, DB session timeout/pool config (`P-02`), model/DDL tests.
- **Unit 2A-4 — Phase 2 `DocumentWorkerProtocol` Worker *(gated on `OD-18`, optional `OD-21`)*:** `UPDATE ... RETURNING` → frozen `ClaimedDocumentJob`, per-document `SKIP LOCKED` recovery (never calls multi-row `recover_stale_jobs()`), `U-11` stale `uploaded` scan, single-leader PG advisory lock, event-loop `done_callback` semaphore handling (`P-19`).
- **Unit 2A-5 — Linux Storage Service *(gated on `C-25`/`P-16` empirical Linux `ext4`/`xfs` test, `OD-15`, `P-09`, `P-11`, `P-13`)*:** `dir_fd`/`O_NOFOLLOW`, 256 pre-created shard dirs, `staging/<sid>/` lifecycle, `renameat2(RENAME_NOREPLACE)` / fallback, capability probe.
- **Unit 2A-6 — Parser Sandbox & IPC *(gated on `OD-01`, `OD-05`, `OD-11`, `OD-02` Linux benchmark)*:** deps install, Compose sidecar, seccomp, framed IPC, `document_parse_runner.py`.
- **Phase 2B — Services *(gated on `C-25`–`C-30`, `OD-12`–`OD-14`, `OD-20`, `OD-23`)*:** streaming `MultipartParser` (`complaint_id` only), `Txn R`/`Txn F` (`P-21`, `P-24`), `DELETE` + 3-phase account-deletion helper (`P-04`), key rotation (`P-07`, `P-12`), sweeper.
- **Phase 2C — Routes & wiring:** `/api/v1/documents/*`, wire **only** Phase 2 worker in `main.py` `_lifespan` (never `BoundedDocumentWorker`), `BaseHTTPMiddleware` disconnect test (`P-05`), backend docs sync (`API.md`, `DATABASE.md`, `SETUP.md`, `FEATURE.md`, `PLAN.md`).
- **Phase 2D — Linux verification:** `S_DEAD`/`renameat2` proof, `dm-flakey` `fsync`, real PG deadlock/race suite, multi-worker Linux memory/pids benchmark report (`OD-02`).
- **Phase 3 — Frontend (deferred, separate approval):** `documentService.ts`, BFF proxy, document pages/components, `tsc`/`lint`/`build`.

---

## 17. Open Decisions Register (`OD-01`–`OD-23`)

*(None of the entries below are converted to owner-approved without explicit owner sign-off.)*

| ID | Topic | Proposal / Options | Status |
| :--- | :--- | :--- | :--- |
| `OD-01` | PDF stack licence | `pypdf` + `pypdfium2`; no PyMuPDF | **OWNER DECISION REQUIRED** |
| `OD-02` | `RLIMIT_AS` / `memory.max` / `pids_limit` / admission defaults | No numbers until Linux benchmark | **EMPIRICAL / PENDING** |
| `OD-03` | Orphan / sweeper cadence | Maintenance loop (single leader); grace alone never authorizes deletion (`C-22`) | **OWNER DECISION REQUIRED** |
| `OD-04` | Ambiguous-commit HTTP behaviour | `503` + `Retry-After` + `Idempotency-Key` retry, blob retained | **OWNER DECISION REQUIRED** |
| `OD-05` | Sandbox mechanism | Compose sidecar vs `bubblewrap`/`nsjail` | **OWNER DECISION REQUIRED** |
| `OD-06` | `extraction_method` label for `pypdf` | Reuse `pymupdf_text` vs migration | **OWNER DECISION REQUIRED** |
| `OD-07` | 9 MP Hindi/Gujarati OCR downscale quality | Fixture evaluation before finalizing | **EMPIRICAL / PENDING** |
| `OD-08` | Canonical upload route | `POST /api/v1/documents/upload` | **OWNER DECISION REQUIRED** |
| `OD-09` | New config settings (§13) | Add in Phase 2A | **OWNER DECISION REQUIRED** |
| `OD-10` | **2-table additive migration** (`storage_blobs`, `document_storage_intents`) | Chained after `f2b5d7e8a9c1`; Phase 1 tables untouched | **OWNER DECISION REQUIRED** |
| `OD-11` | Tesseract invocation | Direct `tesseract` CLI; drop `pytesseract` | **OWNER DECISION REQUIRED** |
| `OD-12` | Delete while `processing` | Allow + cancel (proposal `D-05`) | **OWNER DECISION REQUIRED** |
| `OD-13` | Fingerprint mismatch status | `422 idempotency_key_reuse` vs `409` | **OWNER DECISION REQUIRED** |
| `OD-14` | Upload `document_type` field | Remove from multipart scalar allowlist | **OWNER DECISION REQUIRED** |
| `OD-15` | Publication syscall (`C-25`, `P-11`) | `libc.renameat2(RENAME_NOREPLACE)` vs `linkat` fallback vs dedicated single-writer publisher | **OWNER DECISION REQUIRED** |
| `OD-16` | Idempotency & audit TTLs (`C-26`) | `DOCUMENT_IDEMPOTENCY_TTL_SECONDS`, `DOCUMENT_INTENT_AUDIT_TTL_SECONDS` | **OWNER DECISION REQUIRED** |
| `OD-17` | Reader semantics (`C-30`, `P-17`) | Option A best-effort auth (`ENOENT → 404`, no reader table) vs `storage_blob_readers` | **OWNER DECISION REQUIRED** |
| `OD-18` | Phase 2 worker (`P-06`, `P-20`, `P-22`, `P-23`) | Custom `DocumentWorkerProtocol` worker (`UPDATE ... RETURNING`, per-doc `SKIP LOCKED` recovery, single-leader lock); never wire `BoundedDocumentWorker` | **OWNER DECISION REQUIRED** |
| `OD-19` | Raw-SQL delete safety net (`C-26`) | Optional `BEFORE DELETE` trigger on `documents` vs app-only 3-phase protocol | **OWNER DECISION REQUIRED** |
| `OD-20` | Hybrid admission control (`C-28`, `P-19`) | Local `asyncio.Semaphore` (event-loop release) + Redis Lua `ZSET` global + per-user PG lock | **OWNER DECISION REQUIRED** |
| `OD-21` | Optional Phase 1 hardening (`P-07`) | Optional `expected_key_version` kwarg on `complete_document_job()` | **OWNER DECISION REQUIRED** |
| `OD-22` | Production deployment tier (`P-18`) | Confirm **Model 1 — single-node production** (defer PG HA & object store) | **OWNER DECISION REQUIRED** |
| `OD-23` | Account-deletion resumption marker (`P-04`, `C-26`) | Explicit marker distinguishing interrupted deletion from admin `is_active=false` | **OWNER DECISION REQUIRED** |

---

## 18. Phase 2 Exit Criteria

> [!WARNING]
> **Status at `v4.0`:** Only Phase 1 foundation and **Unit 2A-1** (`document_crypto.py`) are implemented. Storage, migrations, workers, routes, and sandbox are **NOT started**; `C-25`/`P-16` require empirical Linux proof; `C-27` is `SOURCE NOT AVAILABLE`.

1. `C-01`–`C-20` requirements satisfied using owner-approved mechanisms (zero JSON journals, stripe locks, or `txid_status` authority).
2. `C-21`–`C-24` approved and verified.
3. **`C-25`–`C-30`** resolved/waived (`C-27`), implemented, and verified — including empirical Linux `ext4`/`xfs` `S_DEAD` + `renameat2` proof (`C-25`/`P-16`).
4. All **`P-01`–`P-24`** items closed by approved design, implementation, and tests (including `P-02` DB timeouts, `P-05` `BaseHTTPMiddleware` test, `P-07`/`P-20`/`P-22` claim/rotation races, `P-21` lock matrix, `P-23` per-doc recovery, `P-24` complaint ownership fence).
5. All `OD-01`–`OD-23` decided by owner; missing external items (§20) supplied or superseded.
6. Linux benchmark report verifies `RLIMIT_AS` / `memory.max` / `pids_limit` / `C-28` admission values on the real sandbox image.
7. Container sandbox self-tests pass; production refuses `subprocess` mode and non-Linux/network storage mounts.
8. Zero unencrypted documents/text on disk; zero private documents in ChromaDB; zero `preexec_fn`, `os.replace` publication, `UploadFile`/`SpooledTemporaryFile`, `RLIMIT_NPROC=0`, JSON journals, stripe locks, `txid_status` authority, `document_type` field, cross-thread `asyncio.Semaphore.release()`, or `len(text) >= 2_000_000` inference.
9. No Phase 1 file, `documents` column, or existing migration modified (except any explicitly owner-approved item like `OD-21`). Model 1 single-node limits accurately documented (no false HA claim).
10. Backend `pytest` passes; `GET /api/v1/health` verified; docs synced. Frontend checks belong to Phase 3.

---

## 19. Consolidated Traceability Register (`C-21`–`C-30`, `P-01`–`P-24` & Classification Matrix)

### 19.1 `C-21`–`C-30` Traceability
| ID | Severity | Status at `v4.0` | Sections | Summary / Closure Condition |
| :--- | :--- | :--- | :--- | :--- |
| `C-21` | High | Proposed (pending review) | §6.5, §6.6 | `txid_status` retired as authoritative; replaced by PG CAS fencing |
| `C-22` | High | Proposed (pending review) | §6.1, §6.5 | Grace period alone never authorizes deletion |
| `C-23` | High | Proposed (pending review) | §6.7 | Unique `(user_id, idempotency_key)` + random `document_id` |
| `C-24` | High | Proposed (pending review) | §10.3 | Container sandbox hardening refinement |
| **`C-25`** | **Critical** | **Blocked (empirical)** | §5.3, §6.2–§6.5, §7.2 | Option 1 `staging/<sid>/` `dir_fd` + `S_DEAD` + `renameat2`; **requires Linux `ext4`/`xfs` test** (or dedicated publisher, `OD-15`) |
| `C-26` | High | Resolved conditionally | §6.2, §6.7, §8.2 | `ON DELETE SET NULL` + 3-phase per-doc deletion + PII scrub + TTLs (`OD-16`, `OD-19`, `OD-23`) |
| **`C-27`** | **Unknown** | **`SOURCE NOT AVAILABLE`** | §0.2, §18, §19.1 | Original finding text unavailable — **requires owner input or formal waiver; never fabricated** |
| `C-28` | High | Resolved conditionally | §7.1, §13, §15.2 | Hybrid admission control (`OD-20`) + Linux load benchmark (`OD-02`) |
| `C-29` | High | Resolved conditionally | §3.5, §6.2, §6.8 | 2-table model (`storage_blobs` + `document_storage_intents`, `OD-10`) + rotation update order |
| `C-30` | Medium | Resolved conditionally | §7.1, §8.1 | Option A best-effort auth (`ENOENT → 404`, no reader table, `OD-17`) |

### 19.2 `P-01`–`P-24` Traceability (Stages 1–7)
| ID | Severity | Status | Evidence | Section | Summary / Closure |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `P-01` | High | Resolved conditionally | Design proof | §5.3 | `renameat2(RENAME_NOREPLACE)` removes `linkat` duplicate staging hardlink (`OD-15`) |
| `P-02` | High | **Still open** | Repo (`session.py`) | §6.5, §13 | Configure DB timeouts & pool sizing |
| `P-03` | Medium | Resolved conditionally | Repo (`document.py`) | §6.2 | DB regex CHECK + strict storage path parser |
| `P-04` | Medium | Still open (deferred) | Repo (`users.py`) | §8.2 | No `DELETE /users/me` route yet; enforce 3-phase helper when added |
| `P-05` | Medium | Blocked (empirical) | Repo (`main.py`) | §15.2 | Test `BaseHTTPMiddleware` streaming/disconnect on upload |
| `P-06` | High | Owner approval (`OD-18`) | Repo (`document_worker.py`) | §3.4, §7.2 | Single-leader PG advisory lock + `U-11` stale `uploaded` scan |
| `P-07` | Critical | Resolved conditionally | Repo (`document_worker.py`) | §6.8 | Rotation guard (`status <> 'processing'`, `old_ver`) + `OD-21` optional backstop |
| `P-08` | High | Resolved conditionally | Logic | §5.3, §6.3 | Acquire admission slot **before** `mkdirat(staging/<sid>)` |
| `P-09` | High | Resolved conditionally | Linux `fsync(2)` | §5.3 | Pre-create/fsync 256 shard dirs + dual `fsync` around `renameat2` |
| `P-10` | High | Owner approval | Logic | §6.5, §7.2 | Coordinated DB+FS backup; quarantine DB-less blobs |
| `P-11` | High | Owner approval (`OD-15`) | Linux API | §5.3 | Safe `libc.renameat2` (`use_errno=True`) wrapper + startup probe |
| `P-12` | Medium | Owner approval | Logic | §6.8 | Separate backup-key archival from live keyring retirement |
| `P-13` | Medium | Resolved conditionally | Linux `fsync` | §5.3 | Discard candidate on `EIO`/`ENOSPC`; never retry `fsync` |
| `P-14` | Medium | Resolved conditionally | Python docs | §7.1 | Thread owns `intent_dir_fd`; `to_thread` cancel does not stop thread |
| `P-15` | Medium | Resolved conditionally | Logic | §6.3 | Recheck `Complaint.user_id` inside `Txn F` (subsumed by `P-24`) |
| **`P-16`** | **Critical** | **Blocked (empirical)** | VFS + logic | §5.3, §6.2–§6.3, §7.2 | `mkdirat` strictly before `Txn R` + Linux `S_DEAD` empirical test |
| `P-17` | Medium | Owner approval (`OD-17`) | Logic | §7.1, §8.1 | Option A best-effort reader contract (`ENOENT → 404`) |
| `P-18` | High | Owner approval (`OD-22`) | PG WAL docs | §6.5 | Model 1 single-node prod; `synchronous_commit=on` ≠ sync replication |
| `P-19` | High | Resolved conditionally | Python `asyncio` docs | §6.3, §7.1 | Event-loop `done_callback` releases `Semaphore` + Redis Lua token lifecycle |
| `P-20` | Critical | Resolved conditionally | Repo (`document_worker.py`) | §3.4 | Phase 2 `DocumentWorkerProtocol` worker passes attempt & key snapshot (`OD-18`) |
| `P-21` | High | Resolved conditionally | PG §13.3 Table 13.3 | §6.3, §7.1, §8.2 | Del Phase 1 `FOR UPDATE`; uploads/rotation `FOR SHARE` (blocks `FOR NO KEY UPDATE`) |
| `P-22` | High | Resolved conditionally | Repo + SQLAlchemy | §3.4 | Atomic `UPDATE ... RETURNING` → frozen `ClaimedDocumentJob` |
| `P-23` | Medium | **Still open (`OD-18`)** | Repo (`complaints.py`, `complaint.py`, `document_worker.py`) | §3.4, §7.1 | `delete_complaint()` unordered `SET NULL` vs `recover_stale_jobs()`; fixed by Phase 2 per-doc `SKIP LOCKED` recovery (+ optional `40P01` retry) |
| `P-24` | Medium | Resolved conditionally | PG §13.3 + logic | §6.3, §7.1 | `complaints WHERE id=:cid AND user_id=:uid FOR SHARE` at Level 3 in `Txn F` |

### 19.3 Knowledge Classification Matrix
| Category | Items |
| :--- | :--- |
| **Owner-approved decisions** | Phase 1 foundation & schema; §1 requirements (OCR `eng+hin+guj`, PDF/PNG/JPEG/DOCX, 50 pages, 15 MiB, 100 MiB/50 docs, 25 MP, AES-256-GCM local backend, no auto ChromaDB indexing); `C-01`–`C-20` requirements; **Unit 2A-1** implemented scope |
| **Verified repository facts** | `feature/redis-rate-limiter` (`9e72a02`), `alembic heads` = **`f2b5d7e8a9c1` (single head, 7 migrations)**, Python `3.12.6`, SQLite `3.45.3`; **Unit 2A-1** (`document_crypto.py`, `test_document_crypto.py`, `cryptography==51.0.1` pinned, `30 passed`); `Document`/`User`/`Complaint` models & FKs (`users.id CASCADE`, `complaints.id SET NULL`, `Complaint.documents` omits `passive_deletes=True`, `ComplaintUpdate` omits `user_id`); `BoundedDocumentWorker`/`recover_stale_jobs` unwired in `main.py`; `claim_document_job` post-commit `db.get`; `complete_document_job` overwrites `encryption_key_version` without predicate; `session.py` has default `expire_on_commit=True` and zero DB timeouts; `RateLimitMiddleware(BaseHTTPMiddleware)` intercepts only `/api/v1/auth/login`; no `DELETE /users/me` route |
| **Proposed design** | All `v4.0` Phase 2A–2D mechanisms pending `OD-01`–`OD-23` sign-off (2-table model, `Option 1`, `Protocol 2`, hybrid admission, 3-phase account deletion, Phase 2 `DocumentWorkerProtocol` worker, Compose sidecar sandbox, direct `tesseract` CLI, `document_type` removal, Model 1 single-node prod) |
| **Unverified assumptions / Empirical** | Target Linux `ext4`/`xfs` `S_DEAD`/`IS_DEADDIR` & `renameat2` race behavior (`C-25`/`P-16`); Linux memory/pids/admission benchmarks (`OD-02`, `C-28`); 9 MP Hindi/Gujarati OCR accuracy (`OD-07`); `BaseHTTPMiddleware` streaming disconnect (`P-05`); `dm-flakey` `fsync` crash behavior (`P-09`); deployed PG version/topology (`U-08`); unpinned package index versions (§2) |
| **Unavailable sources** | Claude proposal Sections **D–M**; original **`C-27`** finding text; literal `Pasted text(...)` files (Stages 1–7 reviewed in-thread, not stored on disk) |

---

## 20. Items `PENDING CLAUDE PROPOSAL` / `OWNER DECISION REQUIRED` / `SOURCE NOT AVAILABLE`
1. **Claude proposal Sections D–M** — `SOURCE NOT AVAILABLE` (never supplied).
2. **Original `C-27` finding text** — `SOURCE NOT AVAILABLE` (owner input or formal waiver required).
3. **`OD-10` rejection fallback (proposal `D-03`)** — `SOURCE NOT AVAILABLE`.
4. **`C-25` / `P-16` empirical Linux `ext4`/`xfs` `S_DEAD` + `renameat2` proof** — `EMPIRICAL REQUIRED` (or select dedicated publisher, `OD-15`).
5. **Exact `storage_blobs` / `document_storage_intents` DDL approval & TTLs** — `OWNER DECISION REQUIRED` (`OD-10`, `OD-16`, `OD-19`).
6. **`QUARANTINED` operator exit workflow (Section E) & full ambiguous-commit matrix (Section F)** — `SOURCE NOT AVAILABLE` / `OWNER DECISION REQUIRED`.
7. **Full two-stage supervisor, direct `tesseract` CLI, and `CANCEL` frame protocol (§10.7)** — `SOURCE NOT AVAILABLE` / `OWNER DECISION REQUIRED` (`OD-11`).
8. **PostgreSQL timeout/pool configuration (`P-02`) & admission/benchmark thresholds (`OD-02`, `OD-20`)** — `OWNER DECISION REQUIRED` / `EMPIRICAL REQUIRED`.
9. **Optional `OD-21` (`expected_key_version` on Phase 1 `complete_document_job`) & `OD-23` (account-deletion resumption marker)** — `OWNER DECISION REQUIRED`.
