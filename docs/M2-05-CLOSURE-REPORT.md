# M2-05 Closure & Live Verification Report (Updated M2-05.2)

| Field | Value |
| :--- | :--- |
| **Milestone** | M2-05 / M2-05.1 / M2-05.2 Hybrid RAG Engine — Final Closure Preparation |
| **Branch / Baseline** | `feature/redis-rate-limiter` @ `4e75cdb` |
| **Date** | 2026-12-30 |
| **Overall Decision** | **PARTIALLY VERIFIED — READY FOR OWNER REVIEW** (Do NOT start M2-06 until owner decides on blocked/pending gates) |

## 1. Final Owner-Approved Decisions
| Decision | Approved Direction |
| :--- | :--- |
| Embedding provider | **Gemini `gemini-embedding-001`** (primary) |
| Alternative embedding provider | BGE-M3 deferred; no benchmark required |
| IPC source | Official India Code (`https://www.indiacode.nic.in/`) |
| Local PostgreSQL (`localhost:5432/nyayaai_db`) | **Preserve existing revision `a8d3f1c9e4b2`** (untouched) |
| Human evaluation review | Pending (`candidate_pending_human_review`) |
| BNSS 2023 ingestion | Deferred to a later milestone |

## 2. Verification Matrix (M2-05 → M2-05.2)

| Item | Status | Evidence / Blocker |
| :--- | :--- | :--- |
| Repo, Git & local PG `19.0` safety | **PASS** | `HEAD=4e75cdb`, `STAGED_COUNT=111` untouched, local PG `a8d3f1c9e4b2` preserved untouched |
| Docker Desktop & isolated stack | **PASS** | `DockerServer=29.10.2`; `nyayaai-m205-postgres` (`127.0.0.1:15435`) & `nyayaai-m205-redis` (`127.0.0.1:16379`) healthy |
| Isolated Compose ChromaDB (`ghcr.io` pinned digest) | **BLOCKED** | `pkg-containers.githubusercontent.com` closes TCP / returns `EOF`; Docker Hub manifest `chromadb/chroma:1.0.0` inspected cleanly (`sha256:19dd8733...`) — pinned digest kept untouched pending owner compatibility decision |
| Local ChromaDB `1.5.9` HTTP (`chroma.exe`) + Gemini `3072`-dim | **PASS** | CRUD, dimension-mismatch rejection, restart persistence, unavailable error handling, and 4-chunk live hybrid RRF proof |
| PG 16 Alembic `up/down/up` (`a8d3f1c9e4b2`) | **PASS** | Prior `u1=0 d1=0 u2=0` on `PostgreSQL 16.16` (`15435`); fresh `nyaya_m205_clean` upgraded from empty → `a8d3f1c9e4b2` |
| PG 16 `LegalSource`/`RetrievalIndexVersion` CRUD (`verify_pg16_m205.py`) | **PASS** | `VERIFY_PG_EXIT=0`: 13 tables, indexes, FK, CHECK constraints, and CRUD verified (`PG_CRUD_AND_CONSTRAINTS_OK=True`) |
| PG 16 concurrency test isolation fix (M2-05.2) | **PASS** | `exclude_ids` + targeted `finally` cleanup in `test_document_worker_v2.py` (zero production change); dirty DB `nyaya_m205_db` `2 passed in 0.67s` (`10`→`10` rows) |
| PG 16 + Redis Lua live suite on fresh disposable DB (`nyaya_m205_clean`) | **PASS** | `7 passed, 19 deselected in 1.69s` (6 original + 1 new regression test); `CLEAN_DB_DROPPED=True` |
| `test_redis_live_integration.py` (`NYAYA_TEST_REDIS_URL`) | **PASS** | `5 passed, 3 warnings in 5.03s` against isolated `127.0.0.1:16379` |
| Live `gemini-embedding-001` API verification | **PASS** | Single + batch `3072`-dim (matches `DEFAULT_V2_DIMENSION=3072`), L2 norm `1.0`, finite `float`, invalid-key `LEAKED_KEY=False` |
| Gemini full-corpus capacity & cost report (M2-05.2) | **PASS** (report) / **PENDING** (execution) | `1,251` total chunks (`801` Constitution + `450` BNS), est. `$0.0365–$0.0530` total @ `$0.15/1M`; live execution awaits owner authorization |
| Official India Code IPC (1860) PDF download & ingestion | **BLOCKED** | `indiacode.nic.in` HTML gate (`6818` B); `mha.gov.in` `404`; intake workflow prepared; `ipc_1860` remains `source_missing` |
| Human evaluation governance (9 multilingual candidates) | **PASS** (governance) / **PENDING** (sign-off) | All `9` queries traceable, uniquely keyed, `candidate_pending_human_review`, checklist & sign-off fields verified; zero auto-approval |
| Full offline backend regression suite (prior M2-05.1) | **PASS** | `414 passed, 6 skipped, 0 failed` (`git diff --check` exit `0`) |

## 3. Companion Closure Reports
- [M2-05-INFRASTRUCTURE-VERIFICATION.md](M2-05-INFRASTRUCTURE-VERIFICATION.md)
- [M2-05-DATABASE-VERIFICATION.md](M2-05-DATABASE-VERIFICATION.md)
- [M2-05-RETRIEVAL-EVALUATION.md](M2-05-RETRIEVAL-EVALUATION.md)
- [M2-05-IPC-SOURCE-VERIFICATION.md](M2-05-IPC-SOURCE-VERIFICATION.md)
- [M2-05-KNOWN-LIMITATIONS.md](M2-05-KNOWN-LIMITATIONS.md)

## 4. M2-05.3 Readiness Addendum (2026-12-30)
Historical M2-05.2 evidence above is preserved verbatim. Subsequent controlled readiness verification is recorded in:
- [M2-05.3-CLOSURE-REPORT.md](M2-05.3-CLOSURE-REPORT.md) (`M2-05.3 — PARTIALLY VERIFIED — READY FOR OWNER REVIEW`)
- [M2-05.3-EMBEDDING-READINESS.md](M2-05.3-EMBEDDING-READINESS.md)
- [M2-05.3-IPC-ACQUISITION-READINESS.md](M2-05.3-IPC-ACQUISITION-READINESS.md)
- [M2-05.3-CHROMADB-COMPATIBILITY.md](M2-05.3-CHROMADB-COMPATIBILITY.md)
- [M2-05.3-HUMAN-EVALUATION-READINESS.md](M2-05.3-HUMAN-EVALUATION-READINESS.md)
