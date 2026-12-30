# M2-05 Hybrid RAG Engine — Architecture & Data Flow

| Metadata | Value |
| :--- | :--- |
| **Document** | M2-05-HYBRID-RAG-ARCHITECTURE.md |
| **Status** | Implemented (Offline BM25 + Optional ChromaDB v2 Verified; IPC Corpus Source Not Available) |
| **Baseline** | `feature/redis-rate-limiter` @ `4e75cdb` |

## 1. Architecture Overview

M2-05 unifies NyayaAI's existing verified legal corpora (`constitution_chunks_v2` and `bns_2023`) with optional ChromaDB v2 dense retrieval, Reciprocal Rank Fusion (RRF), deterministic identifier-preserving reranking, mandatory citation resolution, and an authenticated FastAPI retrieval API — **without coupling retrieval to Gemini/LLM answer generation** (clean M2-06 boundary).

```mermaid
flowchart LR
    Q["User Query (en/hi/gu)"] --> QP["LegalQueryProcessor"]
    QP -->|"IPC/BNS Temporal Check"| ENG["UnifiedHybridRAGEngine"]
    ENG -->|"Parallel + Timeout"| BM25["BM25 (Constitution v2 + BNS 2023)"]
    ENG -->|"Parallel + Timeout (Optional)"| VEC["ChromaV2VectorRetrieverAdapter"]
    BM25 --> RRF["Reciprocal Rank Fusion (1 / (k + rank))"]
    VEC --> RRF
    RRF --> RR["LegalIdentifierReranker"]
    RR --> CIT["CitationResolver + Injection Framing"]
    CIT --> API["POST /api/v1/retrieval/search"]
    CIT --> M206["M2-06 Answer Generation Boundary"]
```

## 2. Reused Existing Components (Zero Duplication)

- `ConstitutionV2Retriever` (`backend/app/rag/retrieval/constitution_v2_retriever.py`) — 801-chunk deterministic Constitution corpus.
- `BNSRetriever` (`backend/app/rag/retrieval/bns_retriever.py`) — verified BNS 2023 corpus with `S.O. 850(E)` Section 106(2) `not_in_force` safeguard.
- `ChromaV2VectorRetrieverAdapter` & `ChromaV2ClientAdapter` — strict `embedding_function=None`, provenance checks, protected v1 collection.
- `EmbeddingService` — provider-independent Gemini / optional BGE interface.
- `metrics.py` — `precision_at_k`, `reciprocal_rank`, `recall_at_k`.
- `LegalProvision` model — preserved untouched.

## 3. Temporal & Source-Integrity Rules

- **IPC (1860) vs BNS (2023):** Never interchangeable. BNS commenced **1 July 2024** (`S.O. 850(E)`, excluding Section 106(2)).
- **IPC Corpus Status:** **`SOURCE NOT AVAILABLE`** — registered explicitly as `ingestion_status="source_missing"` in `build_default_source_registry()`. IPC queries emit an explicit temporal notice and never substitute BNS automatically unless `include_related_frameworks=true`.
- **Public vs Private Isolation:** Public legal corpus ingestion (`source_registry.py`) strictly rejects paths under `private_storage`, `user_uploads`, or `documents_private`.
- **Prompt Injection Defense:** Retrieved text is flagged by `detect_prompt_injection_patterns()` and can be wrapped with `frame_untrusted_passage()` as untrusted data for M2-06 prompts.

## 4. Storage Consistency Model

- **PostgreSQL (authoritative):** `legal_sources` and `retrieval_index_versions` (migration `a8d3f1c9e4b2`, chained after `c4a9e2b7d103`).
- **BM25 & ChromaDB (derived indexes):** Tracked by `corpus_version`. `UnifiedHybridRAGEngine` checks BM25 vs vector version parity before fusing and reports `vector_status="version_mismatch"` / `degraded_mode=true` on mismatch rather than silently fusing stale indexes.
