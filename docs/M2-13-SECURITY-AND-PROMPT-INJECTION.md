# NyayaAI — M2-13 Security & Prompt-Injection Hardening

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01

## Controls Implemented & Verified
1. **Explicit instruction/data separation:** All retrieved statutory passages are wrapped in `<retrieved_source trust="untrusted_data">` blocks; conversation history is wrapped in `<conversation_history trust="untrusted_context">`.
2. **Untrusted-content detection:** `detect_prompt_injection_patterns()` flags suspicious retrieved text in `prompt_injection_warnings` and renders an `Untrusted Text Flagged` badge in `CitationCard.tsx`.
3. **Authoritative post-generation citation validation:** Rejects fabricated Articles/Sections (`Article 999`), cross-corpus substitutions (BNS cited for Constitution query), and IPC-to-BNS substitutions (`status: "validation_failed"`, `evidence_quality: "Insufficient evidence"`).
4. **Multilingual adversarial testing:** Tested Hindi prompt injection attempting to ignore instructions, reveal `system_prompt` / API keys / JWT secret, and fabricate `Article 999` — rejected cleanly with zero secret leakage.
5. **Conversation ownership & isolation:** Follow-up context queries filter strictly by `conversation_id` + `user_id == current_user.id`; cross-user access returns HTTP `403` prior to history loading.
6. **Evidence-quality honesty:** Uses qualitative labels (`Strong source match`, `Supporting source match`, `Limited source evidence`, `Insufficient evidence`) derived from real deterministic signals — never fake probability percentages.
7. **IPC missing-source boundary:** Abstains deterministically (`0` LLM calls) and refuses to substitute BNS provisions.
8. **Safe error handling:** LLM provider errors redact API keys (`[REDACTED_KEY]`) and never expose stack traces or internal secrets.
