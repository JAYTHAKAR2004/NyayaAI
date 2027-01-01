# NyayaAI — M2-13 Multilingual Architecture

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01  
**Implementation:** [multilingual.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/multilingual.py), reusing [query_processor.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/rag/query_processor.py).

## Supported Languages & Script Detection
- **English (`en`)**, **Hindi (`hi`, Devanagari `U+0900–U+097F`)**, **Gujarati (`gu`, `U+0A80–U+0AFF`)**, and **Mixed (`mixed`)**.
- Reuses `_normalize_digits()` to convert Devanagari (`०–९`) and Gujarati (`૦–૯`) numerals to ASCII digits strictly for provision lookup (`अनुच्छेद २१` → `Article 21`, `અનુચ્છેદ ૩૨` → `Article 32`).

## Provider-Independent Translation Interface
- `TranslationProvider` protocol exposes `bridge_to_english_retrieval_query(text, detected_language) -> (retrieval_query, has_uncertainty, limitation_note)`.
- `OfflineFallbackTranslationProvider` (`offline_lexical_bridge_v1`) runs strictly offline using a deterministic legal glossary (zero Gemini API calls, zero fabricated statutory text).
- If a non-English query contains no recognized glossary legal term, `translation_uncertainty=True` is set and surfaced honestly via `temporal_warnings`.

## Citation & Statutory Authority Preservation
- Original user text is **never** mutated (`original_query` preserved verbatim).
- Exact statutory identifiers (`Article X`, `Section Y`) are preserved in `protected_identifiers`, `article_numbers`, and `section_numbers`.
- Whenever `hi` or `gu` is used, `temporal_warnings` explicitly notes that official English statutory text and provision identifiers remain authoritative.
