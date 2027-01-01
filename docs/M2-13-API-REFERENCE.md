# NyayaAI — M2-13 API Reference

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01  
**Base Prefix:** `/api/v1` · **Authentication:** JWT Bearer (`get_current_user`) on all user/explorer endpoints.

| Method & Path | Auth | Parameters / Body | Response / Error Codes |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/retrieval/answer` | JWT + rate limit | `LegalAnswerRequest` (`question`, `language`, `top_k`, `filters`, `include_related_frameworks`, `conversation_id`, `create_conversation`, `client_message_id`) | `GroundedAnswerResponse` including new optional M2-13 fields: `resolved_query`, `detected_language`, `evidence_quality`. Returns `ambiguous_followup` abstention (`0` LLM calls) on ambiguous multi-provision follow-ups. Errors: `400`, `401`, `403`, `404`, `422`, `429` (`Retry-After`), `500`, `503`. |
| `GET /api/v1/retrieval/related-provisions` *(alias: `/retrieval/related`)* | JWT | `chunk_id` (required), `top_k` (`1–10`, default `5`) | `{ source_chunk_id, corpus, related: [{ chunk_id, source_provision, destination_provision, relationship_type: "REFERENCES", relationship_basis: "explicit_text_cross_reference", document_version, effective_from, commencement_status, ... }] }`. Errors: `401`, `404`. |
| `GET /api/v1/sources` | JWT | — | `{ sources: [...18-field governance records...], total }`. Errors: `401`. |
| `GET /api/v1/sources/{source_id}` | JWT | `source_id` | Single 18-field governance record. Errors: `401`, `404`. |
| `GET /api/v1/sources/{source_id}/provisions` | JWT | `q` (optional, max `200`), `limit` (`1–100`, default `20`), `offset` (`>=0`) | `{ source_id, total, limit, offset, items }`. Missing/deferred sources (`ipc_1860`, `bnss_2023`, `bsa_2023`) return `404`. Errors: `401`, `404`, `503`. |
| `GET /api/v1/citations/{citation_id}` | JWT | `citation_id` (chunk ID) | Verified verbatim text, checksum, provenance, legal status, `is_synthetic`. Errors: `401`, `404`. |
