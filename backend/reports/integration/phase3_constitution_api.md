# NyayaAI — Phase 3: Constitution API Integration Report

- **Phase:** Phase 3 (Constitution AI Tutor API)
- **Date:** 2026-12-09
- **Branch:** `feature/constitution-audit-v2`
- **Prior Baseline:** Phase 2 ([phase2_rag_integration.md](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/reports/integration/phase2_rag_integration.md)) + Database Persistence (`a7f3c91e4b20`)
- **Execution Locks (`False` / `False`):**
  - `PHASE_2B_LIVE_EXECUTION_ENABLED = False` ([v2_vector_indexer.py:48](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/indexing/v2_vector_indexer.py#L48))
  - `CLI_LIVE_CLIENT_WIRING_ENABLED = False` ([index_constitution_v2.py:57](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/scripts/index_constitution_v2.py#L57))
- **Test Results:** `4/4` tests passed in [test_constitution_api.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_constitution_api.py) (`3.97s`); `162/162` total backend tests passed (`150.70s`).

---

## 1. Files Created and Modified

### Created
- [constitution.py (schemas)](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/schemas/constitution.py) — Pydantic v2 schemas: `ConstitutionAskRequest`, `ConstitutionAskResponse`, `ConstitutionAnswerOut`, `CitationOut`, `RelevantArticleOut`, `VerbatimExcerptOut`, `ConstitutionSearchResponse`, `ConstitutionSearchHitOut`, `ConversationSummaryOut`, `ConstitutionConversationDetailOut`, `ConstitutionMessageOut`.
- [tutor_workflow.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/workflows/constitution/tutor_workflow.py) & [constitution/\_\_init\_\_.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/workflows/constitution/__init__.py) — `ConstitutionTutorWorkflow` orchestrating conversation creation/continuation, user/assistant turn persistence, `LegalRAGService.answer_question()`, and `ConstitutionV2Retriever.search_articles()`.
- [constitution.py (endpoint)](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/constitution.py) — Authenticated FastAPI router under `/api/v1/constitution`.
- [test_constitution_api.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/tests/test_constitution_api.py) — Offline API tests with mocked LLM provider and `801`-chunk BM25 retrieval.

### Modified
- [router.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/router.py) — Registered `constitution.router` under `/api/v1`.

---

## 2. Implemented Endpoints

All endpoints enforce JWT authentication (`Depends(get_current_user)`) and strict `user_id == current_user.id` ownership checks via `ConversationService`:

1. **`POST /api/v1/constitution/ask`**
   - Validates `question` (`2..4000` chars), optional `conversation_id`, and `language` (`en | hi | gu`).
   - Creates a new `"constitution"` conversation or verifies ownership (`403`/`404`) and module match (`400`).
   - Persists the user turn, calls `LegalRAGService.answer_question()`, atomically persists the assistant message, `MessageCitation` rows, and `LegalAssessmentRecord`, and returns `conversation_id`, `message`, `answer` (with `verbatim_excerpts` separated from `text` and `disclaimer`), `citations`, `relevant_articles`, `source_metadata`, and `limitations`.
   - Returns `200` with `has_sufficient_context = false` and `0` LLM calls on empty retrieval; maps `RAGServiceError` to `503` without leaking internal exceptions or API keys.

2. **`GET /api/v1/constitution/search?q=...&limit=...`**
   - Searches all `801` offline Constitution v2 chunks via `ConstitutionV2Retriever.search_articles()`, returning `source_id`, `article_number`, `article_title`, `excerpt`, `page_metadata`, `retrieval_score`, `match_type`, and `is_synthetic`.

3. **`GET /api/v1/constitution/conversations`**
   - Lists only the authenticated user's `"constitution"` conversations (`limit`/`offset` paginated, newest first).

4. **`GET /api/v1/constitution/conversations/{conversation_id}`**
   - Returns conversation metadata and ordered persisted messages with structured citations after ownership verification (`403` on cross-user access, `404` when absent).

---

## 3. Request / Response Example (`POST /api/v1/constitution/ask`)

**Request:**
```json
{
  "question": "What does Article 21 guarantee?",
  "language": "en"
}
```

**Response (`200 OK`, abbreviated):**
```json
{
  "conversation_id": "2c8d1f60-...",
  "message": {
    "id": "9a1e3b44-...",
    "role": "assistant",
    "content": "Article 21 protects life and personal liberty according to procedure established by law.",
    "stage": "constitution_answer",
    "is_emergency": false,
    "citations": [
      {
        "source_id": "const_v2_e3062f6f1011bdc6ea1a8db5",
        "source": "constitution.pdf",
        "article_number": "21",
        "article_title": "Protection of life and personal liberty",
        "pdf_start_page": 42,
        "printed_page_range": "11"
      }
    ]
  },
  "answer": {
    "text": "Article 21 protects life and personal liberty according to procedure established by law.",
    "has_sufficient_context": true,
    "verbatim_excerpts": [
      {
        "source_id": "const_v2_e3062f6f1011bdc6ea1a8db5",
        "article_number": "21",
        "text": "21. Protection of life and personal liberty.—No person shall be deprived..."
      }
    ],
    "disclaimer": "NyayaAI provides preliminary legal information based on retrieved legal texts for informational purposes only and is not a substitute for advice from a qualified advocate."
  },
  "relevant_articles": [
    {
      "article_number": "21",
      "article_title": "Protection of life and personal liberty",
      "unit_type": "article"
    }
  ],
  "source_metadata": {
    "retrieval_mode": "bm25_only",
    "bm25_corpus_chunks": 801
  },
  "limitations": [
    "Dense v2 vector retrieval is disabled (zero live Gemini embedding calls); offline BM25 covers all 801 Constitution v2 chunks."
  ]
}
```

---

## 4. Verification & Known Limitations

- **Tests Executed:** `test_constitution_endpoints_require_authentication`, `test_constitution_ask_creates_and_continues_persisted_conversation`, `test_constitution_ownership_and_not_found_enforcement`, `test_constitution_search_empty_retrieval_validation_and_error_handling` — all `4` passed (`exit 0`); full backend suite `162 passed`.
- **Known Limitations:** Dense vector search in `nyayaai_constitution_v2` remains disabled (`RAG_ENABLE_V2_VECTOR_RETRIEVAL = False`, `50/801` canary vectors on disk) until Gate 6 is separately authorized; runtime retrieval uses all `801` chunks via BM25 with zero live embedding calls.

---

**Phase 3 Status:** `PHASE 3 CONSTITUTION API COMPLETE & VERIFIED`
