# Testing & Evaluation Strategy

| Metadata | Value |
| :--- | :--- |
| **Document Name** | TESTING.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Frontend Build/Type/Lint Verified; Automated Test Suites Planned |

---

## 1. Current Testing Status

| Test Area | Current Status | Repository Evidence |
| :--- | :--- | :--- |
| Frontend TypeScript Check (`npx tsc --noEmit`) | **Verified (0 errors)** | `frontend/tsconfig.json` |
| Frontend ESLint (`npm run lint`) | **Verified (0 errors, 0 warnings)** | `frontend/eslint.config.mjs` |
| Frontend Production Build (`npm run build`) | **Verified (10 routes built)** | `frontend/next.config.ts` |
| Frontend Unit / Component Tests (Jest / Vitest / Playwright) | **Not yet implemented** | No test runner configured in `frontend/package.json` |
| Backend Unit & API Tests (`pytest`) | **Scaffolded only** | `backend/tests/test_health.py` exists but is currently empty (0 bytes) |
| RAG, Citation, Legal Safety & Security Tests | **Planned** | `ml/evaluation/` and root `tests/` are empty |

---

## 2. Verified Commands (Run Today)

```powershell
# Frontend static verification & production build
Set-Location frontend
npx tsc --noEmit
npm run lint
npm run build
```

```powershell
# Backend test runner (once tests are added to backend/tests/)
Set-Location backend
.\.venv\Scripts\Activate.ps1
pytest -v
```

---

## 3. Planned Testing Strategy

### 3.1 Unit Testing (Planned)
- **Backend (`backend/tests/`):** Test config loading (`Settings`), rule-based emergency keyword detection, PII masking utilities, temporal IPC/BNS date screening logic, RRF score merging, and citation verification logic in isolation with mocked dependencies.
- **Frontend (Planned):** Component tests for `ChatInput`, `CaseInformationPanel`, `EmergencyGuidanceBanner`, `ConstitutionAnswerCard`, `EvidenceChecklist`, and `DocumentUpload`.

### 3.2 API & Integration Testing (Planned)
- Use FastAPI `TestClient` / `httpx.AsyncClient` to validate:
  - `GET /`, `GET /api/v1/health`, `GET /api/v1/ready`.
  - Auth registration, login, token refresh, and `401`/`403` enforcement.
  - Case CRUD, ownership isolation (User A cannot read/delete User B's case), and Pydantic `422` validation errors.
  - Document upload MIME/size rejection and honest OCR status transitions.
- **Database Integration:** Run against an isolated PostgreSQL test database with transaction rollback or ephemeral Docker container.

### 3.3 RAG & Retrieval Relevance Evaluation (Planned — `ml/evaluation/`)
Evaluate hybrid retrieval (`ChromaDB + BM25 + RRF` vs. single-mode baselines) on a curated Indian legal benchmark dataset using:
- **Precision@K** and **Recall@K** (`K = 3, 5, 10`)
- **Mean Reciprocal Rank (MRR)**
- **Normalized Discounted Cumulative Gain (nDCG@K)**
- **Exact Article / Section Hit Rate** (e.g., querying `"Article 21"` or `"IPC vs BNS"` returns the exact official chunk in top-3)

### 3.4 Citation Verification & Legal Safety Testing (Planned)
- **Citation Precision & Coverage:** Verify that 100% of statutory sections, Constitutional Articles, and Supreme Court cases returned by the LLM exist in `legal_sources` / ChromaDB; unverified citations must be blocked or repaired.
- **Temporal Legislation Tests:** Verify incidents before **1 July 2024** vs. on/after **1 July 2024** are screened appropriately for IPC vs. BNS (and CrPC/BNSS, IEA/BSA) without conflating statutes.
- **Emergency Routing Tests:** Verify urgent physical safety prompts immediately return India `112` guidance without waiting for LLM calls or asking intake questions.
- **Fact-Fabrication & Guardrail Tests:** Verify the system never invents witnesses, dates, or guilt determinations and always includes the non-advocate disclaimer.

### 3.5 Security, Performance & End-to-End Testing (Planned)
- **Security:** IDOR checks, JWT tampering/expiry tests, rate-limit `429` tests, malicious/oversized file upload rejection, PII redaction checks in logs.
- **Performance:** Measure P50/P95 response latency for health endpoints, hybrid retrieval, and full LLM-backed chat turns.
- **End-to-End (`tests/`):** Full browser flows covering landing -> login -> complaint intake -> document upload -> case details -> deletion.

---

## 4. Test Data Strategy & Coverage Goals (Planned)

- **Test Data:** Use synthetic, anonymized legal scenarios and public official statutory excerpts. Never use real citizen confidential complaints or real PII (Aadhaar/PAN) in test fixtures.
- **Target Coverage Goals (Planned):**
  - Core safety, auth, temporal rules, and citation verification modules: **>= 90% unit test coverage**.
  - General backend API & services: **>= 80% coverage**.
  - Frontend critical interactive components: **>= 75% coverage** once test framework is added.

