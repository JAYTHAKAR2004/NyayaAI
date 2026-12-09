# NyayaAI — Phase 4: Complaint AI API Integration Report

- **Phase:** Phase 4 (Complaint AI Assistant API)
- **Date:** 2026-12-09
- **Branch:** `feature/constitution-audit-v2`
- **Prior Baseline:** Phase 3 ([phase3_constitution_api.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/integration/phase3_constitution_api.md))
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Test Results:** `4/4` tests passed in [test_complaint_api.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_complaint_api.py) (`60.70s`); `162/162` total backend tests passed (`150.70s`).

---

## 1. Files Created and Modified

### Created
- [emergency.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/workflows/complaint/emergency.py) — Deterministic, rule-based `112` emergency triage (`detect_emergency()`, `EmergencyCheckResult`, `EMERGENCY_GUIDANCE_TEXT`) completely independent of any LLM.
- [intake_workflow.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/workflows/complaint/intake_workflow.py) & [complaint/\_\_init\_\_.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/workflows/complaint/__init__.py) — `ComplaintIntakeWorkflow` handling emergency screening, conservative fact extraction (`extract_case_information`), IPC vs BNS temporal screening (1 July 2024 cutoff), read-only `legal_provisions` DB consultation, grounded `LegalRAGService` retrieval, non-OCR attachment disclosure, and atomic persistence via `ConversationService`.
- [test_complaint_api.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_complaint_api.py) — Offline API tests covering auth, ownership, validation, temporal IPC/BNS notes, unindexed statutory & non-OCR disclosures, empty retrieval, mocked LLM errors, and LLM-independent `112` emergency detection.

### Modified
- [schemas/complaints.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/schemas/complaints.py) — Added `ComplaintChatRequest`, `CaseInformationOut`, `ComplaintProvisionOut`, `LegalAssessmentOut`, `ComplaintMessageOut`, `ComplaintChatResponse`, `ComplaintConversationDetailOut` while preserving all existing CRUD schemas.
- [endpoints/complaints.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/complaints.py) — Added `/chat`, `/conversations`, and `/conversations/{conversation_id}` cleanly ahead of `/{complaint_id}` (preserving all 6 existing CRUD endpoints intact).

---

## 2. Implemented Endpoints & Deferred Draft Route

### Implemented
1. **`POST /api/v1/complaints/chat`** — Authenticated (`JWT`), validates `message` (`2..6000` chars), optional `conversation_id`, `language` (`en | hi | gu`), and optional `attachment_ids`. Runs rule-based `112` emergency detection first, persists user turn, extracts conservative structured facts, consults `legal_provisions` DB rows, retrieves Constitutional context via `LegalRAGService`, persists assistant response + citations + `LegalAssessmentRecord` + updated `case_information`, and returns structured JSON.
2. **`GET /api/v1/complaints/conversations`** — Lists authenticated user's `"complaint"` conversations only.
3. **`GET /api/v1/complaints/conversations/{conversation_id}`** — Returns persisted conversation history, `case_information`, messages, and citations after ownership validation (`403`/`404`).

### Deferred Endpoint: `POST /api/v1/complaints/cases/{case_id}/draft`
- **Status:** Intentionally **not** implemented in Phase 4 per scope rules (*"Implement only if the existing frontend contract and data model support it. Otherwise document the missing requirements."*).
- **Missing Requirements:** Frontend `caseService.ts` targets `/cases/{id}`, whereas backend models persist `complaints` (`Complaint`) and `conversations` (`Conversation`), and BNS/BNSS/BSA/IPC/CrPC statutory texts are not yet indexed in the RAG corpus. Generating a formal statutory complaint draft without an indexed statutory corpus or unified `case_id` linkage would risk ungrounded statutory citations.

---

## 3. Request / Response Example (`POST /api/v1/complaints/chat`)

**Request:**
```json
{
  "message": "My employer withheld my salary in Mumbai on 2023-11-10 and violated my right to livelihood under Article 21.",
  "language": "en",
  "attachment_ids": ["att-001"]
}
```

**Response (`200 OK`, abbreviated):**
```json
{
  "conversation_id": "8e41c7b2-...",
  "is_emergency": false,
  "case_information": {
    "case_category": "Employment & Labour",
    "incident_date": "2023-11-10",
    "location": "Mumbai",
    "parties_involved": ["Employer"],
    "evidence_uploaded": ["Attachment att-001 (OCR not performed)"],
    "analysis_status": "Information Required",
    "stage": "preliminary_assessment",
    "temporal_statute_guidance": "Incident reference indicates pre-1 July 2024 (2023): historical IPC (1860) / CrPC / Indian Evidence Act provisions generally apply to offences committed before 1 July 2024, whereas BNS (2023) applies prospectively from 1 July 2024."
  },
  "legal_assessment": {
    "has_sufficient_context": true,
    "ipc_bns_temporal_note": "Incident reference indicates pre-1 July 2024 (2023)...",
    "disclaimer": "NyayaAI provides preliminary legal information based on retrieved legal texts for informational purposes only and is not a substitute for advice from a qualified advocate."
  },
  "limitations": [
    "The indexed retrieval corpus currently covers only the Constitution of India (v2). BNS (2023), BNSS (2023), BSA (2023), IPC (1860), and CrPC (1973) datasets are NOT indexed in the vector/BM25 corpus; statutory section numbers are not inferred or fabricated.",
    "Attachment OCR and document text extraction are not yet implemented; attached file IDs were recorded for reference only and their contents were not analyzed."
  ]
}
```

---

## 4. Legal Safety, Verification & Known Limitations

- **Rule-Based `112` Emergency Check:** Verified in `test_complaint_rule_based_emergency_112_independent_of_llm` — even when the mocked LLM raises `LLMGenerationError`, `POST /api/v1/complaints/chat` returns `200 OK` with `is_emergency = true` and `112` / `100` / `1091` / `1930` safety guidance.
- **No Statutory Fabrication & Temporal Accuracy:** Pre-1 July 2024 vs on/after 1 July 2024 incidents emit distinct IPC vs BNS temporal guidance, and `limitations` always discloses that BNS/BNSS/BSA/IPC/CrPC datasets are not indexed.
- **Honest Attachment Handling:** `attachment_ids` are recorded as `"OCR not performed"` with an explicit limitation; zero fake OCR output is claimed.
- **Full Backend Verification:** `pytest tests -q` → **`162 passed in 150.70s`** (`exit 0`); protected RAG/indexing files unchanged (`PROTECTED_DIFF_EXIT=0`); both execution locks remain `False`; zero live Gemini calls.

---

**Phase 4 Status:** `PHASE 4 COMPLAINT AI API COMPLETE & VERIFIED`
