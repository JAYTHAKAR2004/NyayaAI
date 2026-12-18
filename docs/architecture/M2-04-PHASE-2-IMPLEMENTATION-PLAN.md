# NyayaAI — M2-04 Document Management: Phase 2 Implementation Plan & Security Architecture

| Metadata | Value |
| :--- | :--- |
| **Milestone** | M2-04 — Document Management, Secure Upload, Processing & OCR (Phase 2: Backend Implementation & Security Architecture) |
| **Version / Date** | **v3.0-draft** — 2026-12-18 (v2.x = `C-01`–`C-20` reconciliation; versions assigned retroactively, the file carried none) |
| **Status** | `C-01`–`C-20` incorporated (some mechanisms superseded by proposed design); Claude proposal §A–§C.7 integrated as **PROPOSED** (not yet owner-approved); `C-21`–`C-24` addressed in the proposed design (pending review); **`C-25` OPEN (CRITICAL BLOCKER)**; `C-26`–`C-30` **OPEN**. **Planning only — no Phase 2 code exists; upload protocol is NOT implementation-ready.** |
| **Design input** | Claude architecture proposal (`claude-proposal.txt.txt`, read-only, §A–§C.7 only). Sections D–M of that proposal were **not supplied** and are marked `PENDING CLAUDE PROPOSAL` (§20). |
| **Branch Baseline** | `feature/redis-rate-limiter` (Phase 1 foundation approved; `338` offline backend tests, `18` focused Phase 1 tests as previously reported) |
| **Scope Split** | Phase 2 = **backend only**. Frontend work is **Phase 3 (deferred)**. |
| **Licensing Default** | Apache/BSD-compatible PDF stack (`pypdf` + `pypdfium2`); AGPL `PyMuPDF` excluded unless licensed |

> [!IMPORTANT]
> Nothing in this document has been implemented or empirically verified on Linux. Every figure marked **[UNVERIFIED]** is a design target that a named test or benchmark must confirm before it may be called a guarantee (`AGENTS.md` §4.3, zero fabrication).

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
| 2 | New table `document_storage_intents` (**owner approval + additive Alembic migration required**, `OD-10`) | "No schema change" (old §3.5) | §3.5, §6.2 |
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
| `C-19` crash-safe deletion | **Mechanism superseded** → PURGE intents (§8); `C-30` OPEN. |
| `C-20` API contract | **Retained**; amended for `document_type` removal and idempotency errors (§12.3). |
| `C-21`–`C-24` | Addressed by the proposed design, **pending review** (§6.5, §6.6, §6.7, §10.3, §19). |
| `C-25`–`C-30` | **OPEN** (§19). |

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
5. PostgreSQL storage intents: durable idempotent upload and ambiguous-commit resolution by CAS fencing (`C-01`, `C-14`, `C-21`–`C-23`, `C-29`; PROPOSED, `OD-10`; **`C-25` OPEN BLOCKER — publication/fencing ordering `PENDING ARCHITECTURE DECISION`**) — §6.
6. Crash-safe deletion via asynchronous PURGE intents (`C-19`, `C-26`, `C-30` OPEN) — §8.
7. Real OS-level parser sandbox (`C-03`, `C-05`, `C-11`, `C-16`) — §10.
8. Bounded IPC, image and memory budgets (`C-06`, `C-07`, `C-17`, `C-18`) — §10–§11.
9. One canonical API contract (`C-20`) — §12.

---

## 2. Licensing & Dependency Selection

| Package | Target Version | Role | Licence | Status in `.venv` |
| :--- | :--- | :--- | :--- | :--- |
| `cryptography` | `51.0.1` | AES-256-GCM | Apache-2.0 / BSD | Installed (per earlier inspection) |
| `pypdf` | `7.2.0` | PDF structure/native text | BSD-3 | Installed (per earlier inspection) |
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

Migration chain (verified by file inspection): `c2e4f6a8b1d0` → `e1a4c8d9f2b3` (create `documents`) → `f2b5d7e8a9c1` (storage-backend & extraction-method CHECKs, **current document head**; confirm global single head with `alembic heads` in Phase 2A).

### 3.2 Encryption helpers & AAD (actual)
- File AAD: `build_document_file_aad(document_id, user_id, sha256_checksum, key_version)` → `nyayaai:doc-blob:v1:{document_id}:{user_id}:{sha256}:{key_version}`. **`storage_key` is NOT in the AAD** (earlier draft was wrong).
- Text AAD: `build_document_text_aad(document_id, user_id, key_version)` → `nyayaai:doc-text:v1:{document_id}:{user_id}:{key_version}`.
- Nonce: `AES_GCM_NONCE_BYTES = 12`, fresh `os.urandom(12)` per encryption; never reuse `(key, nonce)`.
- Keyring: `DOCUMENT_ENCRYPTION_KEY` (active, `SecretStr`), `DOCUMENT_ENCRYPTION_KEY_VERSION` (active version label, default `v1`), `DOCUMENT_LEGACY_ENCRYPTION_KEYS` (JSON `{version: key}`, may not reuse the active version), resolved by `resolve_document_encryption_keyring()`. Phase 2 reuses these; it does not invent a keyring.
- On-column encoding of nonces/ciphertext follows the existing Phase 1 helpers (Phase 2A must reuse and not redefine).

### 3.3 Schemas (actual): `DocumentOut`, `DocumentDetailOut`, `DocumentTextOut` (`extracted_text`, `limitations: list[str]`), `DocumentProcessRequest` (`force_ocr`), `DocumentListOut` (`items,total,limit,offset,quota_used_bytes,quota_limit_bytes`).
`truncated` / `low_ocr_confidence` are surfaced as stable codes in the existing `limitations` list (`"text_truncated"`, `"low_ocr_confidence"`), **not** as new schema fields. `DocumentDetailOut` fields: `extraction_method`, `processing_attempts`, `processing_error`, `processing_started_at`.

### 3.4 Worker contracts (actual `document_worker.py`) — preserved
- Statuses: `uploaded → queued → processing → processed | failed`.
- `mark_document_queued` (from `uploaded`/`failed`, `processing_attempts < max_attempts`), `restore_queued_document`, `claim_document_job` (atomic `UPDATE … WHERE processing_status IN ('uploaded','queued') AND processing_attempts < max`, sets `processing`, `processing_started_at`, increments `processing_attempts`).
- **Fencing:** `complete_document_job(expected_attempt)` and `mark_document_failed(expected_attempt)` update only if `processing_status == 'processing' AND processing_attempts == expected_attempt`; `rowcount != 1` means the fence was lost.
- `recover_stale_jobs`, `BoundedDocumentWorker` (`DOCUMENT_MAX_CONCURRENT_JOBS=2`, `DOCUMENT_MAX_QUEUED_JOBS=32`, `DOCUMENT_STALE_JOB_SECONDS=300`, `DOCUMENT_MAX_PROCESSING_ATTEMPTS=3`).
- Never share a sync `Session` across threads; roll back failed transactions and record terminal failure in a fresh short-lived session.
- `PHASE_2B_LIVE_EXECUTION_ENABLED`, `CLI_LIVE_CLIENT_WIRING_ENABLED` defaults stay `False`; Redis rate limiting stays fail-closed.
- Because a deleted row makes every fenced update `rowcount == 0`, deletion during processing is a lost fence by construction (§8).

### 3.5 Schema additions: one proposed table (`document_storage_intents`) — owner approval required (`OD-10`)
**Change from v2.x:** the earlier plan claimed no migration was needed (UUIDv5 ids + filesystem journals). That approach is **SUPERSEDED** (`C-23` journal collision; `C-21`/`C-22` probing). The Claude proposal adds **one new table, `document_storage_intents`, and no new column on `documents`**; this requires **one additive Alembic migration** (chained after current head `f2b5d7e8a9c1` — **[V]** confirm global single head with `alembic heads`). The `documents` model, all Phase 1 field names and the existing migrations are **unchanged**. Nothing is created in this task. If the owner rejects any new table (`OD-10`), the idempotency/ambiguous-commit guarantees in §6 **cannot be delivered with the stated rigor**; the proposal's fallback (its `D-03`) was **not supplied** → `PENDING CLAUDE PROPOSAL`, and the previous journal design must not be silently reinstated because it carries unresolved `C-21`–`C-23`.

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

### 5.3 Publication sequence
1. Verify `st_dev` equality (staging vs objects); mismatch → fail closed.
2. Candidate `storage_key = objects/{s1}/{s2}/{doc_uuid_hex}_{token_hex(16)}.enc`; stage ciphertext in `.staging/…part` (`O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW`, mode 0600), `fsync(file)`.
3. Publish with the probed mode (`os.link` + unlink staging; POSIX uses `dir_fd`-anchored `linkat`/`unlinkat`); `fsync` the parent shard directory (POSIX) and `.staging/`.
4. `FileExistsError` → delete staging, retry with fresh `storage_key` (max 3) → `StorageCollisionError` (`500`).
5. A crash between link and staging unlink leaves `st_nlink == 2` (harmless duplicate name); the sweeper reaps stale `.staging/` entries.
6. `finally`: remove unconsumed staging file (ignore `FileNotFoundError`).

### 5.4 Directory-swap / symlink TOCTOU (`C-10`)
- **Linux production:** component-wise `openat(O_DIRECTORY|O_NOFOLLOW)` chain and `dir_fd`-anchored create/link/open/unlink (`O_NOFOLLOW` on file opens).
- **Windows development *(historical analysis only — superseded; no Windows storage backend ships)*:** restrictive ACL on the storage dir; `CreateFileW(FILE_FLAG_OPEN_REPARSE_POINT)`, reject `FILE_ATTRIBUTE_REPARSE_POINT`, verify `GetFinalPathNameByHandleW` is inside the canonical storage dir.
- **Residual (disclosed):** on Windows, path-based `os.link`/`os.rename`/`os.unlink` keep a narrow window against an actor with write access inside the storage dir (hostile admin / same service SID). **Windows is not a supported multi-tenant production target.**

---

## 6. Storage Intents, Idempotent Upload & Ambiguous-Commit Resolution (`C-01`, `C-14`, `C-21`–`C-23`, `C-25`, `C-29`)

> **PROPOSED (Claude proposal §C.2–§C.5); requires `OD-10` approval of the new table.** Supersedes the filesystem-journal design preserved in §6.S. **`C-25` is OPEN (CRITICAL BLOCKER)** and `C-29` is **OPEN** (§19.1). **Nothing in §6.2–§6.3 or §6.5 is an implementation-ready upload protocol until `C-25` is resolved.**

### 6.1 Principle
- The same fact ("did this upload commit?") was recorded in two systems (filesystem journal + DB row) and reconciled by probing transaction internals. `C-21`, `C-22`, `C-23` are symptoms of that single cause. **PostgreSQL becomes the only record**; the filesystem keeps only an in-progress encrypted `tmp`/`.staging` area and the published blobs.
- **Never infer; never delete on uncertainty.** An unknown outcome is *not* a rollback. A grace period alone never authorizes deletion (`C-22`). A blob is deleted only when its intent is `CLEANUP_PENDING`, i.e. after a fence that provably prevents the finalizing transaction from committing.
- Time comparisons use the database clock (`now()`), never application clocks. Leases are liveness hints that decide *when to try to fence*, never *whether deletion is safe*.

### 6.2 `document_storage_intents` (PROPOSED new table; no change to `documents`)
| Conceptual field | Purpose |
| :--- | :--- |
| `id` (UUID PK) | Intent identifier |
| `kind` | `UPLOAD`, `ROTATION`, `PURGE` |
| `user_id`, `document_id` | Ownership and target (document id assigned at reservation for uploads) |
| `idempotency_key` | UPLOAD only; **partial unique index on `(user_id, idempotency_key)`** |
| `request_fingerprint` | Set at finalize: hash over file SHA-256, complaint id, normalized filename, declared content type |
| `blob_key` | Candidate blob (UPLOAD/ROTATION) or obsolete blob (PURGE) |
| `state` | `RESERVED`, `COMMITTED`, `CLEANUP_PENDING`, `DONE`, `QUARANTINED` |
| `owner_id`, `lease_expires_at` | Liveness hint only; correctness never depends on it |
| `created_at`, `updated_at`, `quarantine_reason` | Observability / operator workflow |

Field names above are **conceptual** (the proposal does not fix column names or types) → exact DDL is `PENDING ARCHITECTURE DECISION` (Phase 2A, after `OD-10`). Whether `document_id` carries a foreign key is **not specified** (relevant to `C-26`/`C-29`).

**Invariant I1.** A blob key referenced by a `documents` row is never in a `CLEANUP_PENDING`/`DONE` intent of its own upload; a blob is only ever deleted when its intent is `CLEANUP_PENDING`. *(Phrasing of I1 is ambiguous when an UPLOAD intent is `COMMITTED` and a later PURGE intent for the same key is `CLEANUP_PENDING` — tracked in `C-29`.)*
**Invariant I2.** Blob keys are globally unique and never reused (derived from a UUID assigned at reservation) → no ABA problem. The storage key must still satisfy the Phase 1 constraints on `documents.storage_key` (`String(255)`, unique) **[V]** — a dedicated Phase 1 path validator was not located in the model; confirm in Phase 2A.

> [!CAUTION]
> **CRITICAL BLOCKER — `C-25` (OPEN): Publication / Fencing Ordering Is `PENDING ARCHITECTURE DECISION`**
>
> The current transition model does **not** prevent the following race between an uploader and the reconciler:
> 1. Uploader creates a `RESERVED` intent.
> 2. Reconciler fences the intent from `RESERVED` to `CLEANUP_PENDING`.
> 3. Reconciler checks the blob path, finds no published blob yet, and marks the intent `DONE`.
> 4. Uploader publishes the final blob to `blob_key`.
> 5. Uploader's finalization CAS fails because the intent is already `DONE` (leaving a published blob with no live intent to clean it up).
>
> **Required invariant:** A cleanup operation must not reach `DONE` while an uploader can still publish a blob associated with that intent.
>
> **Do not implement this state transition protocol as shown.** Publication/fencing ordering is **`PENDING ARCHITECTURE DECISION`** until a complete design satisfying the required invariant is approved.

**Legal transitions (only these — *PROPOSED; `CLEANUP_PENDING → DONE` is unsafe for `UPLOAD` intents until `C-25` is resolved*):**
| Transition | Performed by |
| :--- | :--- |
| `RESERVED → COMMITTED` | Owner, **inside the same transaction** that inserts (UPLOAD) / updates (ROTATION) the `documents` row |
| `RESERVED → CLEANUP_PENDING` (the **fence**) | Owner on known failure, or reconciler on lease expiry |
| `(creation) → CLEANUP_PENDING` | PURGE intents, created atomically with the event that stops referencing a blob (document deletion, rotation commit) |
| `CLEANUP_PENDING → DONE` | After the blob is confirmed absent (unlink succeeded or `ENOENT`) and the directory is fsynced *(⚠ **`C-25` BLOCKER:** unsafe for `UPLOAD` intents while an uploader can still publish — `PENDING ARCHITECTURE DECISION`)* |
| any `→ QUARANTINED` | Reconciler, when it cannot resolve safely |

Both exits from `RESERVED` are `UPDATE … WHERE state = 'RESERVED'`, so at most one can succeed. **That mutual exclusion covers only the database state transition — it does NOT cover filesystem blob publication (`C-25` OPEN BLOCKER; `PENDING ARCHITECTURE DECISION`).**

Exits from `QUARANTINED` (operator workflow) and `DONE` retention are **not specified** by the proposal → `PENDING CLAUDE PROPOSAL` (Section E state machines).

```mermaid
stateDiagram-v2
    [*] --> RESERVED : owner reserves (UPLOAD / ROTATION)
    [*] --> CLEANUP_PENDING : PURGE created with delete / rotation commit
    RESERVED --> COMMITTED : finalize CAS in same txn as documents write
    RESERVED --> CLEANUP_PENDING : fence CAS (owner on failure, reconciler on lease expiry)
    CLEANUP_PENDING --> DONE : blob confirmed absent + dir fsync [C-25 BLOCKER - UNSAFE if uploader can still publish]
    RESERVED --> QUARANTINED : unresolved
    COMMITTED --> QUARANTINED : anomaly
    CLEANUP_PENDING --> QUARANTINED : unresolved
    QUARANTINED --> [*] : operator decision (exits not specified)
    DONE --> [*] : retention TTL (rules pending)
    note right of CLEANUP_PENDING
        C-25 OPEN BLOCKER (PENDING ARCHITECTURE DECISION):
        Cleanup MUST NOT reach DONE while an uploader
        can still publish a blob for this intent.
    end note
```
*Editorial rendering of the transitions in §6.2; the proposal's own Section E diagram was not supplied. Do not treat `CLEANUP_PENDING → DONE` as safe for `UPLOAD` intents until `C-25` is resolved.*

### 6.3 Upload protocol *(PROPOSED — NOT implementation-ready; blocked by `C-25`)*

> [!CAUTION]
> **DO NOT IMPLEMENT THIS PROTOCOL AS WRITTEN — `C-25` (OPEN, CRITICAL BLOCKER)**
>
> Step 5 publishes the final blob **before** step 6's final database CAS transaction. This allows the race:
> - Uploader creates `RESERVED` intent.
> - Reconciler fences it to `CLEANUP_PENDING`.
> - Reconciler finds no published blob and marks `DONE`.
> - Uploader publishes the blob.
> - Uploader's finalization fails because the intent is already `DONE`.
>
> **Required invariant:** A cleanup operation must not reach `DONE` while an uploader can still publish a blob associated with that intent.
>
> The publication/fencing ordering between steps 5 and 6 (and reconciler cleanup) is **`PENDING ARCHITECTURE DECISION`**. This section documents the submitted proposal only and is **not** a safe implementation-ready protocol.

1. **Admission.** JWT auth; Redis rate limit (existing, fail-closed); require `Idempotency-Key` (UUID); reject early on `Content-Length` over the request cap; acquire an in-process upload-concurrency semaphore (bounds memory; value from benchmarks, **not guessed** — `C-28`).
2. **Reserve (short txn R).** `INSERT` the UPLOAD intent with a fresh `document_id` and `blob_key`, `ON CONFLICT (user_id, idempotency_key) DO NOTHING`. Inserted → continue; otherwise the existing row decides the response (§6.7). R also does a fast, **non-authoritative** check of document count and in-flight uploads per user. Commit R **before** reading the body. No blob exists yet.
3. **Stream & validate.** Incremental multipart parse into a bounded buffer; incremental SHA-256; byte/part/header/field limits (§9). Magic-byte checks only (`%PDF-`, PNG signature, JPEG SOI, ZIP signature for DOCX); no complex format parsing in the API process.
4. **Encrypt.** One-shot AES-256-GCM, fresh random 96-bit nonce, AAD from the **Phase 1 builders** (§3.2). The proposal suggests also binding "purpose" and a format version into the AAD **[V-OK — verified repository fact]**: Phase 1's `build_document_file_aad` already carries purpose (`doc-blob`) and format (`v1`) in its prefix (`backend/app/models/document.py`), so **no AAD change is proposed** (compatibility check, nothing to change).
5. **Write blob *(⚠ `C-25` BLOCKER — publication/fencing ordering `PENDING ARCHITECTURE DECISION`)*.** Create `tmp/<intent_id>` with `O_EXCL`, mode 0600; write; `fsync`. Publish with `link(tmp, final_key)` (fails `EEXIST`, never overwrites); unlink temp name; fsync directories. `os.replace()` is never used. *(Because this publishes before txn F, the reconciler can fence `RESERVED → CLEANUP_PENDING → DONE` before publication occurs.)*
6. **Finalize (txn F), in this order *(⚠ `C-25` BLOCKER — fails if intent already transitioned to `DONE`)*:** acquire the per-user advisory **transaction** lock (quota); recheck authoritative count and byte quota; `UPDATE intent SET state='COMMITTED', request_fingerprint=… WHERE id=? AND state='RESERVED'` (rowcount must be 1, else roll back); `INSERT` the `Document` row (`processing_status='uploaded'`, `processing_attempts=0`); `COMMIT`. The intent CAS must be F's **first write** so its row lock covers the rest of the transaction.
7. **Enqueue.** Call the existing `mark_document_queued` after commit. **[V-OK — verified repository fact, negative]:** `recover_stale_jobs` (`backend/app/services/document_worker.py`) only reconciles stale `queued` and `processing` rows; a document left `uploaded` after a crash between commit and enqueue is **not** recovered by Phase 1 code. A periodic scan for old `uploaded` documents is therefore **required** in Phase 2 (new service code; Phase 1 untouched) — tracked as `U-11` (§19).
8. **Respond** `201` with metadata; a replay returns the same representation.

**Known failure at steps 3–6** (validation error, disconnect, size exceeded, encryption error): owner attempts the fence CAS, removes `tmp/<intent_id>` and the final blob, marks `DONE`; if the CAS affects 0 rows, someone else decided — re-read and act on the actual state. **⚠ `C-25` BLOCKER (`PENDING ARCHITECTURE DECISION`):** this does not prevent a delayed uploader from publishing after another actor transitions the intent to `DONE` (§19.1).

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI
    participant P as PostgreSQL
    participant F as Blob store
    participant S as Sweeper
    C->>A: POST /documents/upload + Idempotency-Key
    A->>P: R: INSERT intent RESERVED ON CONFLICT DO NOTHING
    P-->>A: reserved (commit before body is read)
    A->>A: stream, hash, validate, encrypt
    Note over A,S: C-25 BLOCKER (OPEN) - PENDING ARCHITECTURE DECISION: Sweeper can fence RESERVED -> CLEANUP_PENDING -> DONE (seeing no blob) BEFORE FastAPI publishes below! Required invariant: cleanup must not reach DONE while uploader can still publish.
    A->>F: [UNSAFE ORDER - C-25] write tmp, fsync, link to blob_key
    A->>P: F: CAS RESERVED to COMMITTED + INSERT documents + COMMIT (fails if already DONE)
    alt commit acknowledged
        P-->>A: ok
        A->>P: mark_document_queued
        A-->>C: 201
    else response lost or connection dropped
        A-->>C: 503 + Retry-After
        A->>P: fresh session: read intent, else fence CAS
    end
    S->>P: expired RESERVED to CLEANUP_PENDING (SKIP LOCKED)
    S->>F: [C-25 UNSAFE] delete only CLEANUP_PENDING blobs, then DONE
```

### 6.4 Multipart limits
See §9 (proposal §C.3.1 values integrated there).

### 6.5 Resolving ambiguous commits (`C-21`, `C-22`; **`C-25` OPEN BLOCKER**)

> [!CAUTION]
> **`C-25` BLOCKER (OPEN) — `PENDING ARCHITECTURE DECISION`:** The fence CAS below serializes only the **database** outcome (finalizing transaction vs reconciler). It does **not** prevent an uploader that was paused before §6.3 step 5 from publishing the final blob **after** the reconciler moves `RESERVED → CLEANUP_PENDING → DONE`.
>
> **Required invariant:** A cleanup operation must not reach `DONE` while an uploader can still publish a blob associated with that intent.
>
> Do **not** treat "rowcount 1 + commit" as proof that cleanup can safely reach `DONE` for an `UPLOAD` intent until publication/fencing ordering is resolved and approved.

When the response to `COMMIT` is lost or the connection drops during it:
1. **Do not touch the blob.**
2. New connection; read the intent row by id: `COMMITTED` → upload succeeded (return success/replay); `CLEANUP_PENDING`/`DONE` → fenced, it cannot commit (return failure); `RESERVED` → continue.
3. Attempt the fence `UPDATE … SET state='CLEANUP_PENDING' WHERE id=? AND state='RESERVED'` with a short `lock_timeout`. A ghost transaction still holding the row lock makes this statement wait: if the ghost **committed**, the `WHERE` re-evaluates false (rowcount 0 → re-read shows `COMMITTED`); if it **rolled back**, the fence succeeds. Rowcount 1 + commit ⇒ the finalizing **DB transaction** can never commit; *however*, safe blob deletion and transition to `DONE` remain **blocked by `C-25` (`PENDING ARCHITECTURE DECISION`)** whenever an uploader might still publish a blob for that intent. `lock_timeout` fired ⇒ **unknown**: leave `RESERVED`, retain the blob, return an error; the reconciler retries.
4. Persistent unknown (blocked beyond a configured window — proposed: **hours, not seconds**) ⇒ `QUARANTINED` + alert; an operator decides.

**Ghost-transaction bounds (proposed):** `idle_in_transaction_session_timeout` (tens of seconds) for the application role/session; TCP keepalive and `tcp_user_timeout` on both sides; `SET LOCAL` for per-transaction settings (safe with transaction-mode PgBouncer). **Durability:** keep `synchronous_commit = on` for finalize; with asynchronous replication a failover can lose acknowledged commits — the design degrades safely (the blob becomes an orphan with an unresolved/missing intent → quarantined, never deleted).

```mermaid
flowchart TD
    A["COMMIT response lost or connection dropped"] --> B["Do not touch blob"]
    B --> C["Fresh connection: read intent by id"]
    C -->|COMMITTED| D["Success / replay"]
    C -->|"CLEANUP_PENDING or DONE"| E["Failure: already fenced"]
    C -->|RESERVED| F["Fence CAS with short lock_timeout"]
    F -->|"rowcount 1 and committed"| G["DB txn fenced; C-25 BLOCKER: safe delete/DONE is PENDING ARCHITECTURE DECISION while uploader can still publish"]
    F -->|"rowcount 0"| C
    F -->|"lock_timeout"| H["Unknown: keep RESERVED, keep blob, error"]
    H -->|"blocked for hours"| I["QUARANTINED + alert"]
```

**Case table (proposal §C.4.3; full matrix is Section F — `PENDING CLAUDE PROPOSAL`):**
| Case | Resolution |
| :--- | :--- |
| Commit succeeded, response lost | Intent read shows `COMMITTED`; retry with same key gets the original result |
| Commit failed | DB fence succeeds; cleanup/DONE subject to **`C-25` BLOCKER (`PENDING ARCHITECTURE DECISION`)** if uploader can still publish |
| Connection lost during commit | Procedure above |
| Transaction still in progress | Fence waits or times out: unknown, keep blob |
| Status undeterminable | Quarantine; never delete |
| Intent exists, document absent | `RESERVED`: fence-able (subject to `C-25`). `COMMITTED` with no document: anomaly → quarantine (should be impossible: they commit atomically) |
| Document exists, intent missing | Normal after idempotency TTL (purged intents). Verify blob exists; otherwise alert (never auto-delete the row) |
| Blob exists, no intent row at all | Cannot be produced by application logic; implies DB restore/operator error → quarantine, never delete |
| Crash at any upload step | Only fence-confirmed automatic deletions — **and `C-25` must be resolved before upload cleanup can be considered safe (`PENDING ARCHITECTURE DECISION`)** |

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

### 6.8 Key rotation (copy-on-write) — summary only
Proposal §A.6/§C.6: candidate blob + `ROTATION` intent; the commit is **one CAS transaction on the document row** that switches **both** payloads (`storage_key`/`file_encryption_nonce` and `extracted_text_encrypted`/`text_encryption_nonce`) **and** the shared `encryption_key_version` together; the database is the progress record; the old blob gets a PURGE intent at commit. The text envelope must be re-encrypted because the text AAD includes `key_version` (§4). Step-level detail (verification, behaviour when `processing_status='processing'`, retries) was **not supplied** → `PENDING CLAUDE PROPOSAL`; the v2.x guard `AND processing_status <> 'processing'` is kept as a **proposed** condition pending that text.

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

## 7. Concurrency Coordination & Orphan Reconciliation (`C-04`, `C-13`, `C-28`)

> **PROPOSED (Claude proposal §C.6).** The stripe-lock design is **removed**; nothing in the filesystem needs mutual exclusion once keys are unique (§6.2 I2) and publication is `link()`/`O_EXCL`. Because **no lock file exists, the lock-file unlink race of `C-13` cannot occur**; the old `C-13` requirement ("never unlink a potentially active lock file") becomes vacuous rather than satisfied by retention. The 3-process contention test is replaced by a PostgreSQL multi-session test (§15.2.4; blocked until `OD-10`/`C-25` are approved).

### 7.1 Coordination mechanism per operation
| Operation | Mechanism |
| :--- | :--- |
| Upload | Unique index + intent CAS; per-user advisory **transaction** lock during F; `O_EXCL`/`link()` on the filesystem |
| Download | Ownership-predicated row read; open blob; **no lock**. Linux unlink-while-open keeps an already-open read valid; a delete before open yields `ENOENT` → `404` (`C-30` OPEN) |
| Processing | Existing `claim_document_job` (status + attempt fencing); result applied only via fenced `complete_document_job` |
| Deletion | One transaction: `SELECT … FOR UPDATE` the document row, delete it, insert PURGE intent |
| Orphan cleanup | `FOR UPDATE SKIP LOCKED` on intents; fence by CAS; delete only `CLEANUP_PENDING` blobs |
| Rotation | Candidate blob + ROTATION intent; commit via CAS on the document row |

- **No lock is held between blob write and outcome resolution;** the `RESERVED` row is the durable record of the unresolved outcome; only the same key is blocked.
- **Readers vs deletion:** a reader authorized at request start may finish streaming a blob deleted mid-read (documented behaviour). *Caveat (`C-30`):* Phase 1's whole-blob AES-GCM decrypt reads the entire ciphertext before releasing plaintext; whether the API streams from a file descriptor or from memory is not specified.
- **Dead processes:** PostgreSQL releases row and advisory-transaction locks when the session ends; no lock files leak.
- **Global lock order:** per-user quota advisory lock → document row → intent row. Upload finalize: quota lock then intent row (no document row yet); deletion: document row then new intent; rotation commit: document row then candidate intent; the sweeper touches intent rows only. PostgreSQL's deadlock detector remains a backstop.
- **Scope limit:** `link()` no-clobber and unlink semantics are relied on for a **local POSIX filesystem on a single host**. NFS/network filesystems are unsupported without separate evaluation; multi-host storage is a future object-store `storage_backend` (Phase 1 CHECK currently allows only `local`).
- **Concurrency / memory (`C-28` OPEN):** the upload semaphore and per-user in-flight cap bound memory, but no number is set (§13, §19).

### 7.2 Orphan sweeper (proposal-defined behaviour only — **blocked by `C-25`**)

> [!CAUTION]
> **CRITICAL BLOCKER — `C-25` (OPEN): Publication / Fencing Ordering Is `PENDING ARCHITECTURE DECISION`**
>
> Under the current proposal, the sweeper can fence an expired `RESERVED` intent to `CLEANUP_PENDING`, inspect `objects/`, find no published blob (because the uploader has not reached §6.3 step 5 yet), and transition the intent to `DONE` — after which the delayed uploader publishes the blob and fails finalization because the intent is already `DONE`.
>
> **Required invariant:** A cleanup operation must not reach `DONE` while an uploader can still publish a blob associated with that intent.
>
> Do **not** implement sweeper deletion / `DONE` transitions for `UPLOAD` intents until the publication/fencing ordering is decided and approved.

- Intents with expired `lease_expires_at` and `RESERVED` → fence attempt (§6.5) → if won, delete blob → `DONE` *(⚠ **`C-25` BLOCKER** — unsafe for `UPLOAD` intents until resolved; **`PENDING ARCHITECTURE DECISION`**)*. Blobs **without any intent row are quarantined, never deleted**. Unresolved after the window → `QUARANTINED`.
- **Not specified by the proposal (`PENDING ARCHITECTURE DECISION` / `PENDING CLAUDE PROPOSAL`, relevant to `C-25`):** cleanup of stale `tmp/` partial files; scanning `objects/` for blobs whose intent is already `DONE`; sweeper cadence (v2.x `OD-03` retained as a placeholder).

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

## 8. Deletion via Asynchronous Purge Intents (`C-19`, `C-26`, `C-30`)

> **PROPOSED (Claude proposal §C.7).** Supersedes the journal + stripe-lock deletion preserved in §8.S. `C-26` and `C-30` are OPEN.

1. `DELETE /api/v1/documents/{document_id}`: authorize by `user_id` predicate; no match → `404` (identical for not-found and not-owned).
2. **One transaction:** `SELECT … FOR UPDATE`, `DELETE` the document row, `INSERT` a PURGE intent (`CLEANUP_PENDING`) holding its `blob_key`; commit. The document is now invisible and its processing results cannot be written (every fenced Phase 1 update matches 0 rows).
3. Best-effort inline blob removal; the sweeper guarantees it; intent → `DONE` when the blob is confirmed absent.
4. **Deletion while processing is allowed** (proposal `D-05` → `OD-12`): the active job is cancelled (§10.7); a late result is discarded because the completion CAS matches zero rows.
5. Idempotent: repeating `DELETE` returns `404` once the row is gone; the PURGE intent proceeds regardless.

| Failure | Behaviour under the proposal |
| :--- | :--- |
| DB delete committed, blob unlink failed | PURGE intent stays `CLEANUP_PENDING`; sweeper retries |
| Ambiguous commit of the delete transaction | **Safe by construction:** the row delete and PURGE insert are one transaction — either both exist or neither; the client retries `DELETE` (a still-existing row is simply deleted again). No separate resolution step |
| Active worker | Fenced updates lose; job cancelled; blob removal independent of the worker (**blob read timing vs purge → `C-30`**) |
| Active download | Reader opened before unlink keeps reading; reader after unlink gets `ENOENT`→`404` (**`C-30`: not yet specified to the required rigor**) |
| Crash before orphan reconciliation | PURGE intent is durable in PostgreSQL |
| User deleted via `ON DELETE CASCADE` | Documents vanish without PURGE intents → blobs with no intent → **quarantined, not deleted** per proposal rules; a user-deletion purge path is **not specified** (`C-26`/`C-29`) |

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
| Restricted syscalls / capabilities | `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true, seccomp=<project profile>]`. Project seccomp profile derives from Docker's default and additionally denies `ptrace`, `process_vm_*`, `mount`/`umount2`, `unshare`/`setns`, `clone3`, `io_uring_*`, `bpf`, `keyctl`, `perf_event_open`, `userfaultfd`, `kexec_*`, `socket` for non-`AF_UNIX`; `execve` allowed (Tesseract). Profile is tested (§15), not assumed |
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
- **Upload failure / unknown-outcome handling:** subject to **`C-25` (OPEN BLOCKER — `PENDING ARCHITECTURE DECISION`)** (§6.3, §6.5).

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
| T-01 | Data loss or orphan blob after ambiguous `COMMIT` / "no row ≠ rolled back" | PostgreSQL `document_storage_intents` + CAS state fencing (`RESERVED → COMMITTED` vs `RESERVED → CLEANUP_PENDING`) + never delete on uncertainty (`C-01`, `C-14`, `C-21`, `C-22`, **PROPOSED / `OD-10`**). **⚠ `C-25` OPEN BLOCKER:** does **not** yet prevent uploader publication after cleanup reaches `DONE` (`PENDING ARCHITECTURE DECISION`). |
| T-02 | Blob clobber / publication TOCTOU / unsupported hard links | Linux startup probe + `os.link` / `O_EXCL` no-clobber, fail closed; unique, never-reused blob keys (`C-02`, `C-15`, I2 — **PROPOSED**, Linux-only; `[UNVERIFIED]` until probed on Linux). |
| T-03 | Parser RCE reads secrets, source, other users' blobs, network | Container sandbox, no mounts/network/caps, two-stage supervisor (`C-11`, **PROPOSED / `OD-05`**; §10.7 `PENDING CLAUDE PROPOSAL`). |
| T-04 | Orphan sweep deletes in-use blobs / concurrency races | PostgreSQL row locks + CAS state transitions + `FOR UPDATE SKIP LOCKED` — **no lock files exist** (`C-04`, `C-13`, **PROPOSED / `OD-10`**). **⚠ `C-25` OPEN BLOCKER** (upload publish vs cleanup `DONE`, `PENDING ARCHITECTURE DECISION`); **`C-28` OPEN** (concurrency/memory limits unset). |
| T-05 | `preexec_fn` deadlock; NPROC=0 breaking threads | No `preexec_fn`; `RLIMIT_NPROC=0` withdrawn; measured `pids_limit` (`C-05`, `C-16`, **PROPOSED**; `[UNVERIFIED]` until Linux benchmark). |
| T-06 | Pipe deadlock / oversized frame / stderr flood | Concurrent drains, pre-allocation length checks, 9 MP `PAGE_PNG` cap (`C-06`, `C-18`, **PROPOSED**). |
| T-07 | False OOM / unverified limits from Windows data | Linux-only benchmark gate (`C-07`, `C-17`, **PROPOSED / `OD-02`**). |
| T-08 | Exact-2M-char truncation misflag | Accumulator flag in encrypted JSON envelope (`C-08`, **PROPOSED**; Phase 1 `limitations` contract **APPROVED**). |
| T-09 | Multipart DoS / unexpected fields | Bounded `MultipartParser`; `complaint_id` only (`document_type` removed) (`C-09`, **PROPOSED / `OD-14`**). |
| T-10 | Symlink/dir swap | Linux `dir_fd` / `O_NOFOLLOW` chain (`C-10`, **PROPOSED**; Windows native storage superseded). |
| T-11 | IDOR on upload/download/retry/delete | JWT + `user_id` / `complaint.user_id` filters (**APPROVED** Phase 1 requirement). |
| T-12 | Blob deleted under reader/worker | Atomic DB delete + `PURGE` intent in one transaction + asynchronous purge + fenced Phase 1 worker updates (`C-19`, **PROPOSED / `OD-10`, `OD-12`**). **⚠ `C-30` OPEN** (blob-read timing vs purge); **`C-26`/`C-29` OPEN** (retention & `ON DELETE CASCADE` user deletion). |
| T-13 | Duplicate/ghost uploads on retry | Unique `(user_id, idempotency_key)` index + random stored `document_id` + `request_fingerprint` on `document_storage_intents` (`C-14`, `C-23`, **PROPOSED / `OD-10`, `OD-13`**). |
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
| **Existing encryption & AAD contracts** | Verify reuse of `build_document_file_aad`, `build_document_text_aad`, `AES_GCM_NONCE_BYTES = 12`, and `resolve_document_encryption_keyring()` (§3.2) |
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
| **`C-25` (BLOCKER)** | **OPEN** | Prove the required invariant: a cleanup operation cannot reach `DONE` while an uploader can still publish a blob associated with that intent (including delayed uploader paused before publication vs reconciler lease expiry) |
| **`C-26`** | **OPEN** | Verify interaction between idempotency-row TTL deletion, `PURGE` intents, and user deletion (`ON DELETE CASCADE`) without losing cleanup obligations or violating replay semantics |
| **`C-27`** | **OPEN** | `PENDING` — detailed finding entry was not present in the supplied document (§19.1) |
| **`C-28`** | **OPEN** | Load/memory test proving chosen upload concurrency semaphore and per-user in-flight caps bound peak memory without starvation |
| **`C-29`** | **OPEN** | Verify Invariant I1 consistency between `COMMITTED` `UPLOAD` intents and subsequent `CLEANUP_PENDING` `PURGE` intents for the same `blob_key`, plus `document_id` FK / user-deletion cascade purge behaviour |
| **`C-30`** | **OPEN** | Verify download and worker blob-read timing against asynchronous `PURGE` deletion (including whole-blob AES-GCM read vs unlink) |

#### 15.2.4 Tests That Must NOT Be Written Until the Architecture Decision Is Approved
- **Upload publication / cleanup fence ordering tests** (`RESERVED → CLEANUP_PENDING → DONE` vs delayed publish, ambiguous-commit cleanup, sweeper `tmp/` and post-`DONE` blob handling) — **blocked by `C-25` (`PENDING ARCHITECTURE DECISION`)**.
- **`document_storage_intents` DDL, migration, multi-session CAS concurrency, and idempotency tests** (replacing the retired 3-process stripe-lock test — e.g. concurrent same-key inserts, `lock_timeout` ghost-tx fencing, `422` vs `409` fingerprint mismatch, replay `410`) — **blocked by `OD-10`, `OD-13`, `C-25`, `C-26`, `C-29`**.
- **Delete + `PURGE` intent and `ON DELETE CASCADE` purge tests** (including delete-while-processing cancellation) — **blocked by `OD-10`, `OD-12`, `C-26`, `C-29`, `C-30`, and §10.7 `PENDING CLAUDE PROPOSAL`**.
- **Copy-on-write rotation failure/retry/concurrent-processing tests** — **blocked by `OD-10` and missing §6.8 detailed spec (`PENDING CLAUDE PROPOSAL`)**.
- **Direct `tesseract` CLI two-stage supervisor & `CANCEL` frame tests** — **blocked by `OD-11` and missing §10.7 spec (`PENDING CLAUDE PROPOSAL`)**.
- **Hardcoded `DOCUMENT_PARSER_RLIMIT_AS_MB` / `pids_limit` assertions** — **blocked by `OD-02` Linux benchmark report**.
- **Upload semaphore & per-user in-flight cap assertions** — **blocked by `C-28`**.
- **OCR downscale quality-acceptance thresholds (Hindi/Gujarati)** — **blocked by `OD-07` fixture evaluation**.

---

## 16. Phased Execution Roadmap *(Proposed — gated on open decisions & `C-25`)*

0. **Phase 2.0 — Architecture Approval Gate (REQUIRED BEFORE CODING):** Resolve **`C-25` (CRITICAL BLOCKER)** through `C-30`; obtain owner sign-off on `OD-01`, `OD-05`, `OD-06`, `OD-08`–`OD-14`; supply missing Claude proposal sections D–M (§20). **Do not implement upload/cleanup/purge/rotation paths while `C-25` is open.**
1. **Phase 2A — Core:** (after owner approval of `OD-01`, `OD-05`, `OD-10`, `OD-11`) dependency install in a dedicated clean step; `storage_service` (Linux capability probe, `os.link`/`O_EXCL` publication, `dir_fd` path safety — **no stripe locks, no filesystem journals**), `crypto_service` (Phase 1 helpers), proposed `document_storage_intents` additive migration & repository *(gated on `OD-10` and `C-25`)*, sandbox image + runner + seccomp profile, IPC; Linux benchmark.
2. **Phase 2B — Services:** multipart parser (`complaint_id` only; no `document_type`, `OD-14`), upload/delete/rekey services *(gated on `C-25`, `C-26`, `C-29`, `C-30`)*, PostgreSQL intent reconciler/sweeper *(no filesystem journal or stripe-lock logic)*, idempotency (`OD-13`), periodic `uploaded`-document scan (`U-11`).
3. **Phase 2C — Routes & worker wiring:** `/api/v1/documents/*` (thin handlers), rate limiting, `DocumentWorker` integration, API tests, backend docs sync (`API.md`, `DATABASE.md` reflecting `OD-10` `document_storage_intents` if approved — **not** "no schema change", `SETUP.md`, `FEATURE.md`, `PLAN.md`, `AUTHENTICATION_AND_SECURITY.md`).
4. **Phase 2D — Linux verification:** full sandbox/memory/pids benchmark report; PostgreSQL multi-session CAS/concurrency tests and `ext4`/`xfs` publication probe tests (no lock files); lock benchmarked defaults.
5. **Phase 3 — Frontend (deferred, separate approval):** `documentService.ts`, BFF proxy verification, `documents/page.tsx`, `DocumentUpload.tsx`, `ChatInput.tsx`; status mapping to the Phase 1 enum; `tsc`, `lint`, `build`.

---

## 17. Open Decisions Register

| ID | Topic | Proposal / Options | Status |
| :--- | :--- | :--- | :--- |
| OD-01 | PDF stack licence | `pypdf` + `pypdfium2`; no PyMuPDF | **PROPOSED — awaiting sign-off** |
| OD-02 | `RLIMIT_AS` / `memory.max` / `pids_limit` defaults | **No numbers until Linux benchmark** | **OPEN — pending measurement** |
| OD-03 | Orphan / sweeper cadence | Maintenance schedule / CLI; v2.x grace 3600 s retained only as placeholder (grace alone never authorizes deletion, `C-22`) | **PROPOSED — pending §7.2 completion** |
| OD-04 | Ambiguous-commit HTTP behaviour | `503` + `Retry-After` + `Idempotency-Key` retry, blob retained (`C-14`, §6.5); blocked by `C-25` for cleanup ordering | **PROPOSED — revised; gated by `C-25`** |
| **OD-05** | Sandbox mechanism | Compose sidecar (`network_mode: none`, read-only rootfs, seccomp, cap-drop) vs `bubblewrap`/`nsjail` | **PROPOSED — needs owner approval** |
| **OD-06** | Label for `pypdf` text in `extraction_method` | Reuse `pymupdf_text` (no migration) vs new migration adding `pypdf_text` | **PROPOSED — needs owner decision** |
| **OD-07** | OCR raster cap 9 MP accuracy for Hindi/Gujarati | Validate on fixtures before finalising | **Unverified — pending** |
| **OD-08** | Canonical upload route | `POST /api/v1/documents/upload` (matches existing frontend stub + `API.md`) | **PROPOSED — confirm** (changes earlier `POST /api/v1/documents`) |
| **OD-09** | New config settings (§13) | Add in Phase 2A | **PROPOSED — needs owner approval** |
| **OD-10** | New table `document_storage_intents` | One additive Alembic migration; `documents` table unchanged (§3.5, §6.2) | **PROPOSED — needs owner approval** |
| **OD-11** | Tesseract invocation | Direct `tesseract` CLI via stdin/stdout; drop `pytesseract` (§2, §10.7) | **PROPOSED — needs owner approval** |
| **OD-12** | Delete while processing | Allow `DELETE` while `processing_status='processing'` + cancel job (proposal `D-05`, §8) | **PROPOSED — needs owner approval** |
| **OD-13** | Idempotency fingerprint mismatch status | `422 idempotency_key_reuse` (proposed §6.7) vs v2.x `409 idempotency_key_reused` | **PROPOSED — needs owner approval** |
| **OD-14** | Upload `document_type` field | Remove `document_type` from multipart scalar-field allowlist (§0.1 #18, §9) | **PROPOSED — needs owner approval** |

---

## 18. Phase 2 Exit Criteria

> [!WARNING]
> **As of v3.0-draft, `C-25` through `C-30` are all OPEN and unresolved, and NO Phase 2 code exists.** None of the criteria below are met today.

1. `C-01`–`C-20` requirements satisfied using **owner-approved** mechanisms (retired v2.x journal, stripe-lock, and `txid_status`-authoritative mechanisms must **not** be implemented) and covered by the applicable §15.2 tests, all passing.
2. `C-21`–`C-24` proposed resolutions reviewed, approved, and verified.
3. **`C-25` (CRITICAL BLOCKER) through `C-30` resolved in an approved architecture, implemented, and verified.** *(Status in v3.0-draft: **OPEN / NOT RESOLVED / NOT IMPLEMENTED**.)*
4. All required open decisions (`OD-01`–`OD-14`) signed off by the owner, and missing external proposal items (§20) supplied or explicitly superseded.
5. A **Linux** benchmark report (not Windows) verifies the `RLIMIT_AS` / `memory.max` / `pids_limit` values on the real sandbox image.
6. Container sandbox self-tests pass; production refuses `subprocess` mode and non-Linux/network storage mounts.
7. Zero unencrypted documents/text on disk; zero private documents in ChromaDB.
8. Zero `preexec_fn`, `os.replace` publication, `UploadFile`/`SpooledTemporaryFile` ingestion, `RLIMIT_NPROC=0`, filesystem `.intents/*.json` journals, stripe-lock pools, per-key lock-file unlinking, `txid_status`-authoritative logic, `document_type` multipart upload field, or `len(text) >= 2_000_000` truncation inference in `backend/`.
9. No Phase 1 file, `documents` column, or existing Phase 1 migration modified; any new table (`document_storage_intents`, `OD-10`) added solely via an owner-approved additive migration.
10. Backend `pytest` passes; `GET /api/v1/health` verified; docs synced. Frontend checks belong to Phase 3.

---

## 19. Open Findings, Pending Review & Classification Matrix

### 19.1 Open Findings (`C-25`–`C-30` — ALL OPEN; NOT RESOLVED)
| ID | Severity / Status | Summary (from this document only — no unapproved solution proposed) | Affected sections |
| :--- | :--- | :--- | :--- |
| **`C-25`** | **OPEN — CRITICAL BLOCKER** | Upload protocol publishes the final blob **before** the final DB CAS transaction. Race: uploader creates `RESERVED` intent → reconciler fences to `CLEANUP_PENDING`, sees no published blob, marks `DONE` → uploader publishes blob → uploader finalization fails because intent is `DONE`. **Required invariant:** *A cleanup operation must not reach `DONE` while an uploader can still publish a blob associated with that intent.* Publication/fencing ordering is **`PENDING ARCHITECTURE DECISION`**. | §6.2, §6.3, §6.5, §7.2, §15.1, §15.2, §16, §18 |
| **`C-26`** | **OPEN** | Interaction between idempotency-row retention/TTL deletion, `PURGE` intents, and user deletion (`ON DELETE CASCADE`). | §6.2, §6.7, §8, §15.1, §15.2 |
| **`C-27`** | **OPEN** | Included in the v3.0-draft open range (`C-25`–`C-30`). The detailed finding text was **not present** in the supplied file (`§19` did not exist at v3.0-draft baseline) → **requires owner/reviewer input; do not fabricate.** | §0.2, §15.2, §18 |
| **`C-28`** | **OPEN** | Upload-concurrency semaphore and per-user in-flight cap bound memory, but no numeric values are benchmarked or set. | §6.3, §7.1, §15.1, §15.2 |
| **`C-29`** | **OPEN** | Invariant I1 phrasing ambiguity (`UPLOAD` intent `COMMITTED` vs subsequent `PURGE` intent `CLEANUP_PENDING` for the same `blob_key`); whether `document_storage_intents.document_id` carries a foreign key; user-deletion `ON DELETE CASCADE` purge path not specified. | §6.2, §8, §15.1, §15.2 |
| **`C-30`** | **OPEN** | Reader/worker blob-read timing vs asynchronous `PURGE` deletion (Phase 1 whole-blob AES-GCM decrypt vs streaming fd not specified to the required rigor). | §7.1, §8, §15.1, §15.2 |

### 19.2 Pending Review (`C-21`–`C-24` — addressed in PROPOSED design, not yet approved)
| ID | Summary | Where |
| :--- | :--- | :--- |
| `C-21` | `txid_status` / `pg_xact_status` rejected as authoritative; replaced by PostgreSQL intent CAS fencing | §6.5, §6.6 |
| `C-22` | Grace-period-only deletion rejected; deletion requires a fence (and remains subject to `C-25` for upload publication) | §6.1, §6.5 |
| `C-23` | Per-document journal collision resolved by unique `(user_id, idempotency_key)` + random `document_id` | §6.7 |
| `C-24` | Container sandbox hardening refinement | §10.3 |

### 19.3 Knowledge Classification Matrix
| Category | Items in this document |
| :--- | :--- |
| **Owner-approved decision** | Phase 1 foundation (`Document` model, migrations, schemas, `document_worker.py`); §1 preserved requirements (OCR languages `eng+hin+guj`, PDF/PNG/JPEG/DOCX, 50 pages, 15 MiB, 100 MiB / 50 docs, 25 MP input, AES-256-GCM local backend, no automatic ChromaDB indexing); `C-01`–`C-20` *requirements* |
| **Verified repository fact** *(inspected directly in this audit)* | `Document` columns/CHECKs/indexes & no `storage_key` path validator (`backend/app/models/document.py`); `build_document_file_aad` (`nyayaai:doc-blob:v1:{document_id}:{user_id}:{sha256}:{key_version}`) and `build_document_text_aad` (`nyayaai:doc-text:v1:{document_id}:{user_id}:{key_version}`); `DocumentOut`/`DocumentDetailOut`/`DocumentTextOut`/`DocumentProcessRequest`/`DocumentListOut` (`backend/app/schemas/documents.py`); `recover_stale_jobs` reconciles only `'queued'` and `'processing'`, **not** `'uploaded'` (`backend/app/services/document_worker.py` → `U-11`) |
| **Proposed design** *(requires owner approval)* | Claude proposal §A–§C.7 items in §0.1 (`document_storage_intents`, CAS fencing, unique idempotency key, Linux-only storage, removal of stripe locks & journals, direct `tesseract` CLI, two-stage supervisor, copy-on-write rotation, `PURGE` intent deletion, `document_type` removal); `OD-01`, `OD-05`, `OD-06`, `OD-08`–`OD-14`; §13 new config settings |
| **Unverified assumption** | Linux `ext4`/`xfs` `os.link` runtime probe result (§5.1); Linux `VmPeak`/`memory.peak`/`pids.peak` measurements (`OD-02`, §11.2); deployed PostgreSQL major version & replication topology (`U-08`, §6.6); global single migration head via `alembic heads` (§3.5); 9 MP Hindi/Gujarati OCR quality (`OD-07`, §11.3); package target pins (§2); Windows NTFS/ReFS/FAT table rows (documentation only, historical) |
| **Unresolved architectural issue** | **`C-25` (OPEN — CRITICAL BLOCKER, `PENDING ARCHITECTURE DECISION`)**, `C-26`, `C-27`, `C-28`, `C-29`, `C-30` (§19.1) |

---

## 20. Items `PENDING CLAUDE PROPOSAL` / `PENDING ARCHITECTURE DECISION`
1. **Claude proposal Sections D–M** — not supplied with this baseline (§0, metadata).
2. **`OD-10` rejection fallback (proposal `D-03`)** — not supplied (§3.5).
3. **`document_storage_intents` exact DDL, column types, and `document_id` FK decision** — `PENDING ARCHITECTURE DECISION` (§6.2, `C-26`, `C-29`).
4. **Upload publication/fencing ordering (`C-25`)** — **`PENDING ARCHITECTURE DECISION`** (§6.2, §6.3, §6.5, §7.2).
5. **State-machine exits for `QUARANTINED` and retention TTL for `DONE` (Section E)** — `PENDING CLAUDE PROPOSAL` (§6.2).
6. **Full ambiguous-commit matrix (Section F)** — `PENDING CLAUDE PROPOSAL` (§6.5).
7. **Sweeper cleanup of stale `tmp/` partial files, post-`DONE` blobs, and cadence** — `PENDING ARCHITECTURE DECISION` / `PENDING CLAUDE PROPOSAL` (§7.2, `OD-03`).
8. **Detailed copy-on-write key rotation steps** (verification, `processing_status='processing'` guard, retries) — `PENDING CLAUDE PROPOSAL` (§6.8).
9. **Full two-stage supervisor, direct `tesseract` CLI, and `CANCEL` frame protocol** — `PENDING CLAUDE PROPOSAL` (§10.7).
10. **Linux production storage platform & WSL2 volume verification** — not yet executed on Linux (§5).
