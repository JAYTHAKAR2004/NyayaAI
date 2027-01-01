# NyayaAI — M2-13 Contextual RAG Design

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01  
**Implementation:** [contextual_followup.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/contextual_followup.py), wired in [retrieval.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/retrieval.py).

## Resolution Flow
1. **Explicit provision:** If the current question names an Article/Section (`"What is Article 14?"`), returns `resolution_status="explicit"` untouched.
2. **Follow-up pronoun/ellipsis detection:** Matches referents such as `it`, `its`, `this provision`, `that section`, `exceptions`, `simpler language`, `applicability`.
3. **Prior turn extraction (User-Isolated):** Reads at most the **6 most recent turns strictly from the authenticated owner's own `conversation_id`**, scanning **user turns first** so prior assistant prose never acts as authoritative legal evidence.
4. **Resolution outcomes:**
   - **1 provision found:** Rewrites `resolved_query` (`"<Provision> — <original>"`), sets `document_type_hint`, runs **fresh retrieval**, and keeps `question` verbatim.
   - **>1 distinct provisions found:** Returns `status="abstained"`, `abstention_reason="ambiguous_followup"`, **`0` LLM calls**, listing the discussed provisions and asking the user to clarify (never arbitrarily guesses).
   - **0 provisions found:** Asks the user to name the specific Article or Section (`no_prior_context`, `0` LLM calls).

## Security Boundary
- `<conversation_history trust="untrusted_context">` framing prevents history text from overriding system rules or citation validation.
- Cross-user `conversation_id` access returns HTTP `403` before any history is read.
