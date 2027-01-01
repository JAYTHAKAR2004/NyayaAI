# NyayaAI — M2-13 Related Legal Provisions

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01  
**Endpoints:** `GET /api/v1/retrieval/related-provisions` (alias `GET /api/v1/retrieval/related`).

## Relationship Model & Evidence Standard
- Only **verified same-corpus explicit textual cross-references** found verbatim inside the source chunk's content are returned.
- Every item includes: `chunk_id`, `source_provision`, `destination_provision`, `relationship_type` (`"REFERENCES"`), `corpus`, `provision_type`, `provision_number`, `title`, `part`/`chapter`, `commencement_status`, `document_version`, `effective_from`, and `relationship_basis` (`"explicit_text_cross_reference"`).
- Destination provisions must actually exist in the loaded Constitution v2 or BNS 2023 corpus (missing or non-existent references are excluded).
- BNS commencement status is queried via `bns_ret.get_section_detail()` (zero hardcoded section numbers).
- Cross-corpus substitution is strictly prevented; unknown `chunk_id` returns HTTP `404`; unauthenticated requests return HTTP `401`.
- No unverified semantic/inferred relationships are presented as established legal facts.
