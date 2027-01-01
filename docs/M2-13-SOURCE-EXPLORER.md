# NyayaAI — M2-13 Legal Source Explorer

**Milestone:** M2-13 — Advanced Legal AI Capabilities  
**Date:** 2027-01-01  
**Backend:** [sources.py](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/backend/app/api/v1/endpoints/sources.py)  
**Frontend:** [sources/page.tsx](file:///d:/Downloads/BEST%20AI%20PROJECTS/NyayaAI/frontend/src/app/sources/page.tsx), linked from `Sidebar.tsx` and `AssistantAnswerMessage.tsx`.

## Capabilities
- Displays all 5 registered legal sources (`constitution_of_india_v2`, `bns_2023`, `bnss_2023`, `ipc_1860`, `bsa_2023`) with honest provenance badges (`Official source URL recorded`, `Local artifact — URL unverified`, `Source missing`), legal status (`in_force`, `partially_in_force`, `repealed`, `unknown_unverified`), and `legal_review_status` (`PENDING` / `NEEDS_SOURCE_VERIFICATION`).
- Shows full SHA-256 checksum, version label, issuing authority, publication date, effective/commencement date, and verified official URL link (only when `https://` is verified — never presents unverified placeholders as clickable official links).
- Provides searchable, paginated read-only provision browsing (`q`, `limit`, `offset`) over loaded Constitution v2 and BNS 2023 chunks, highlighting `[NOT IN FORCE]` and `Synthetic Placeholder` items clearly.
- Missing/deferred sources (`ipc_1860`, `bnss_2023`, `bsa_2023`) return HTTP `404` on `/provisions` and display an explicit unavailable notice.
- Zero unrestricted filesystem reads or private user upload access.
