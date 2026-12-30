# Database Documentation

| Metadata | Value |
| :--- | :--- |
| **Document Name** | DATABASE.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Proposed / Planned (No PostgreSQL tables or ChromaDB collections exist in code yet) |

---

## 1. Current Implementation Status

- `backend/app/db/` and `backend/app/models/` exist as empty scaffolded directories.
- `SQLAlchemy==2.0.39` and `chromadb==1.1.1` appear in `backend/requirements.txt`, but no database connection pool, ORM models, Alembic migrations, or ChromaDB collections have been created yet.
- **All schemas and collections below are Proposed / Planned.**

---

## 2. Dual-Database Architecture & Strict Responsibilities

NyayaAI strictly separates relational application persistence from semantic legal retrieval:

| Responsibility | PostgreSQL (Primary Relational DB) | ChromaDB (Approved Vector DB) |
| :--- | :--- | :--- |
| **Data Type** | Structured application state, user records, cases, chats, assessments, drafts, audit logs, statutory registry metadata | Dense BGE multilingual vector embeddings of **public official Indian legal texts** |
| **Confidential User Data** | Yes (encrypted/access-controlled per user) | **Strictly Prohibited** — never index user documents or private complaints into the public legal corpus |
| **Vector Search** | **Not used** (`pgvector` is NOT part of the approved stack) | Primary semantic search store (paired with BM25 lexical index) |
| **Transactions & ACID** | Full ACID compliance, foreign keys, cascade deletes | Eventual/batch re-indexing per corpus version |

---

## 3. Proposed PostgreSQL Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : has
    USERS ||--o{ CASES : owns
    USERS ||--o{ CONVERSATIONS : owns
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ AUDIT_LOGS : triggers

    CASES ||--o{ CASE_FACTS : contains
    CASES ||--o{ CONVERSATIONS : links_to
    CASES ||--o{ DOCUMENTS : attaches
    CASES ||--o{ LEGAL_ASSESSMENTS : has
    CASES ||--o{ COMPLAINT_DRAFTS : produces

    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o{ CITATION_RECORDS : references
    LEGAL_ASSESSMENTS ||--o{ CITATION_RECORDS : verifies
    LEGAL_SOURCES ||--o{ CITATION_RECORDS : grounds

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string full_name
        string role
        string preferred_language
        boolean pii_masking_enabled
        timestamp created_at
        timestamp deleted_at
    }

    SESSIONS {
        uuid id PK
        uuid user_id FK
        string refresh_token_hash
        timestamp expires_at
        timestamp revoked_at
    }

    CASES {
        uuid id PK
        uuid user_id FK
        string title
        string category
        string status
        string location
        date incident_date
        jsonb legal_tracks
        timestamp created_at
        timestamp updated_at
    }

    CASE_FACTS {
        uuid id PK
        uuid case_id FK
        string fact_type
        text content
        boolean user_confirmed
        timestamp created_at
    }

    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        uuid case_id FK
        string module
        string title
        string stage
        timestamp updated_at
    }

    MESSAGES {
        uuid id PK
        uuid conversation_id FK
        string role
        text content
        boolean is_emergency
        jsonb metadata
        timestamp created_at
    }

    DOCUMENTS {
        uuid id PK
        uuid user_id FK
        uuid case_id FK
        string original_filename
        string mime_type
        bigint size_bytes
        string storage_key
        string processing_status
        text extracted_text_encrypted
        timestamp uploaded_at
    }

    LEGAL_ASSESSMENTS {
        uuid id PK
        uuid case_id FK
        text complaint_summary
        jsonb provisions_json
        text applicability_explanation
        jsonb missing_info_json
        jsonb evidence_checklist_json
        string corpus_version
        timestamp created_at
    }

    COMPLAINT_DRAFTS {
        uuid id PK
        uuid case_id FK
        string title
        text body
        boolean advocate_review_acknowledged
        timestamp created_at
    }

    LEGAL_SOURCES {
        uuid id PK
        string source_type
        string act_or_constitution_name
        string section_or_article
        text verbatim_text
        string source_url
        date effective_date
        string version_tag
        date last_verified_date
    }

    CITATION_RECORDS {
        uuid id PK
        uuid legal_source_id FK
        uuid message_id FK
        uuid assessment_id FK
        boolean verified
        string verification_status
        timestamp verified_at
    }

    AUDIT_LOGS {
        uuid id PK
        uuid user_id FK
        string action
        string resource_type
        uuid resource_id
        string model_version
        string prompt_version
        string corpus_version
        timestamp created_at
    }
```

---

## 4. Proposed Relational Entities & Constraints

| Table | Primary Key | Key Foreign Keys & Constraints | Indexing Strategy |
| :--- | :--- | :--- | :--- |
| `users` | `id (UUID)` | `email UNIQUE NOT NULL`; `preferred_language IN ('en','hi','gu')`; `role IN ('citizen','student','researcher','admin')` | Unique index on `lower(email)` |
| `sessions` | `id (UUID)` | `user_id -> users.id ON DELETE CASCADE` | Index on `(user_id, expires_at)` |
| `cases` | `id (UUID)` | `user_id -> users.id ON DELETE CASCADE`; `status IN ('Active','Information Required','Analysis Pending','Draft Generated','Archived')` | Composite index on `(user_id, updated_at DESC)`, index on `status` |
| `case_facts` | `id (UUID)` | `case_id -> cases.id ON DELETE CASCADE`; `fact_type IN ('user_reported','ai_extracted','inference','unknown','evidence')` | Index on `(case_id, fact_type)` |
| `conversations` | `id (UUID)` | `user_id -> users.id ON DELETE CASCADE`; `case_id -> cases.id ON DELETE SET NULL`; `module IN ('complaint','constitution')` | Composite index on `(user_id, module, updated_at DESC)` |
| `messages` | `id (UUID)` | `conversation_id -> conversations.id ON DELETE CASCADE`; `role IN ('user','assistant','system')` | Composite index on `(conversation_id, created_at ASC)` |
| `documents` | `id (UUID)` | `user_id -> users.id ON DELETE CASCADE`; `case_id -> cases.id ON DELETE SET NULL`; `size_bytes > 0` | Index on `(user_id, case_id)`, index on `processing_status` |
| `legal_assessments` | `id (UUID)` | `case_id -> cases.id ON DELETE CASCADE` | Index on `(case_id, created_at DESC)` |
| `complaint_drafts` | `id (UUID)` | `case_id -> cases.id ON DELETE CASCADE` | Index on `(case_id, created_at DESC)` |
| `legal_sources` | `id (UUID)` | `UNIQUE (act_or_constitution_name, section_or_article, version_tag)` | B-tree on `(act_or_constitution_name, section_or_article)`, index on `effective_date` |
| `citation_records` | `id (UUID)` | `legal_source_id -> legal_sources.id`, optional `message_id`, optional `assessment_id` | Index on `verified`, `assessment_id`, `message_id` |
| `audit_logs` | `id (UUID)` | `user_id -> users.id ON DELETE SET NULL` (preserve anonymized audit trail) | Index on `(created_at DESC)`, `(resource_type, resource_id)` |

---

## 5. Migrations, Backup, Recovery & Data Retention (Planned)

- **Migrations:** Managed via Alembic (`alembic` is not yet in `backend/requirements.txt` — proposed addition requiring approval when implementing Phase 1 PostgreSQL setup). Every schema change must be versioned and reversible.
- **Backup & Recovery:** Daily automated `pg_dump` snapshots with point-in-time recovery (PITR) for production deployments; ChromaDB persistent directory backed up alongside corpus version manifests (can also be deterministically rebuilt from `datasets/processed/`).
- **Data Retention & Erasure:**
  - User-initiated case or document deletion triggers hard deletion of PostgreSQL rows (`ON DELETE CASCADE`) and physical removal from encrypted private file storage.
  - Account deletion purges PII and all user-owned cases, conversations, and files; audit logs retain only non-PII operational metadata where required.

---

## 6. Proposed ChromaDB Collection Design

ChromaDB stores **only verified public Indian legal documents** embedded with BGE multilingual embeddings (cosine distance metric):

| Collection Name | Contents | Primary Consumer |
| :--- | :--- | :--- |
| `indian_constitution_v1` | Articles, Parts, Schedules, and constitutional amendments from the Constitution of India | Module B (Constitution AI Tutor) |
| `indian_statutes_v1` | Section-level chunks of IPC (1860), BNS (2023), CrPC (1973), BNSS (2023), IEA (1872), BSA (2023), and other Central/State Acts | Module A (Complaint Assistant) |
| `indian_judgments_v1` | Headnotes and verified ratio decidendi passages from Supreme Court and High Court judgments | Module A & Module B |

### Required Vector Chunk Metadata

Every ChromaDB document chunk must carry structured metadata for temporal filtering and citation verification:

```json
{
  "legal_source_id": "uuid-matching-postgresql-legal_sources",
  "source_type": "constitution | statute | judgment",
  "act_name": "Bharatiya Nyaya Sanhita, 2023",
  "section_or_article": "Section X",
  "chapter_or_part": "Chapter Y",
  "effective_date": "2024-07-01",
  "repealed_or_superseded": false,
  "jurisdiction": "Central | State",
  "version_tag": "2024.1",
  "source_url": "https://www.indiacode.nic.in/...",
  "last_verified_date": "2026-11-29"
}
```

---

## 7. Implemented M2-04 Document Storage Schema (Alembic Head `c4a9e2b7d103`)

Verified on PostgreSQL `16.16` (`upgrade head -> downgrade f2b5d7e8a9c1 -> upgrade head`):

- **`documents`** (Phase 1 migrations `e1a4c8d9f2b3`, `f2b5d7e8a9c1`): user-owned legal documents (`user_id FK -> users.id ON DELETE CASCADE`, `complaint_id FK -> complaints.id ON DELETE SET NULL`, `storage_key` unique, `encryption_algorithm = 'AES-256-GCM'`, `encryption_key_version`, `file_encryption_nonce`, `text_encryption_nonce`, `extracted_text_encrypted`, `processing_status IN ('uploaded','queued','processing','processed','failed')`, `processing_attempts`, `extraction_method`, `ocr_applied`, `page_count`).
- **`storage_blobs`** (migration `c4a9e2b7d103`, `OD-10`): authoritative physical object lifecycle (`blob_key` PK matching `^objects/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{32}_[0-9a-f]{32}\.enc$`, `document_id` with **no FK** to `documents`, `user_id FK -> users.id ON DELETE SET NULL`, `staging_dir_id` unique, `state IN ('RESERVED','ACTIVE','CLEANUP_PENDING','PURGED','QUARANTINED')`, partial unique `uq_storage_blobs_active_doc` enforcing at most one `ACTIVE` blob per document).
- **`document_storage_intents`** (migration `c4a9e2b7d103`, `OD-10`): workflow, idempotency, and audit history (`kind IN ('UPLOAD','ROTATION','PURGE')`, `state`, `blob_key FK -> storage_blobs.blob_key ON DELETE RESTRICT`, `user_id FK -> users.id ON DELETE SET NULL`, `idempotency_key`, 64-hex `request_fingerprint`, `idempotency_expires_at`, `audit_expires_at`, partial unique `uq_intents_upload_idempotency`, `uq_intents_one_creator_per_blob`, `uq_intents_one_purge_per_blob`).
- **Triggers / reader table:** No `BEFORE DELETE` trigger on `documents` (`OD-19`); no `storage_blob_readers` table (`OD-17` Option A best-effort contract).
- **Concurrency & lifecycle locks:** `Txn R`/`Txn F` lock `users FOR SHARE` -> `complaints FOR SHARE` (owner-scoped, `P-24`) -> per-user `pg_advisory_xact_lock` quota -> `storage_blobs` -> `document_storage_intents` -> `documents`. Copy-on-write rotation (`v4.0 §6.8`) deactivates `old_key` **before** activating `new_key`. Worker claiming uses `UPDATE ... RETURNING` + `complete_document_job(expected_attempt, expected_key_version=...)` (`OD-21`/`P-07`) and per-document `FOR UPDATE SKIP LOCKED` recovery (`P-23`). Account deletion (`P-04`) uses 3-phase `users FOR UPDATE` + per-document cleanup + `user_id=NULL` scrub.
- **Note:** Persistent account-deletion resumption marker (`OD-23`) remains pending owner schema approval (no migration added).

---

## 8. Implemented M2-05 Legal Corpus & Index Version Schema (Alembic Head `a8d3f1c9e4b2`)

Additive migration `a8d3f1c9e4b2_create_legal_corpus_and_index_versions.py` chained after `c4a9e2b7d103` (reuses existing `legal_provisions` without duplication):

- **`legal_sources`**: authoritative public legal source registry (`id` UUID PK, unique `source_key`, `title`, `issuing_authority`, `document_type`, `act_name`, `act_number`, `source_url`, `source_file`, `retrieved_at`, `published_date`, `effective_from`, `effective_to`, `version_label`, `language`, `sha256_checksum`, `ingestion_status IN ('source_missing','registered','chunked','indexed_bm25','indexed_vector','active','failed','superseded')`, `is_synthetic`, `chunk_count >= 0`, `error_summary`).
- **`retrieval_index_versions`**: derived BM25/ChromaDB index lifecycle & embedding provenance (`id` UUID PK, `source_id FK -> legal_sources.id ON DELETE CASCADE`, `index_kind IN ('bm25','chromadb')`, `corpus_version`, `collection_name`, `embedding_provider`, `embedding_model`, `embedding_dimension`, `normalization_config`, `schema_version`, `chunk_count >= 0`, `status IN ('building','active','stale','failed','superseded')`, `built_at`, `error_summary`).
- **Consistency rule:** PostgreSQL is authoritative; BM25 and ChromaDB are derived indexes checked for `corpus_version` parity before RRF fusion.

