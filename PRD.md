# Product Requirements Document (PRD)

| Metadata | Value |
| :--- | :--- |
| **Document Name** | PRD.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Active (Frontend UI Implemented; Backend Foundation Initialized; AI/RAG Planned) |

---

## 1. Product Overview

**NyayaAI** is an AI-powered Indian Legal Assistance Platform designed to make Indian legal information accessible, structured, and verifiable. The platform combines two distinct AI-assisted modules:

1. **Module A — AI Legal Complaint Assistant:** Helps users articulate legal problems in natural language, organize facts, identify missing details, explore potentially applicable Indian statutes and judgments, assemble evidence checklists, and prepare preliminary complaint drafts for review with a qualified advocate.
2. **Module B — Indian Constitution AI Tutor:** Enables citizens, students, and researchers to study the Constitution of India Article by Article, with verbatim constitutional text clearly separated from plain-language explanations and verified judicial interpretations.

> **Core Positioning:** NyayaAI provides preliminary legal information and structured drafting assistance. It is **not** a law firm, does **not** create an advocate-client relationship, and does **not** replace a qualified advocate.

---

## 2. Problem Statement

Indian citizens, students, and self-represented individuals face major barriers when encountering legal disputes or studying Indian law:

- **Statutory Complexity:** Identifying which laws apply across Criminal, Civil, and Revenue tracks is difficult for non-lawyers.
- **Temporal Legislative Transition:** The transition from IPC (1860), CrPC (1973), and Indian Evidence Act (1872) to BNS (2023), BNSS (2023), and BSA (2023) (commencing 1 July 2024, subject to transitional and savings provisions) introduces high risk of citing inapplicable statutes based on incident date.
- **Unverified AI Outputs:** Generic chatbots frequently hallucinate Indian statutory sections, mix IPC and BNS sections, or invent Supreme Court case citations.
- **Unstructured Grievances:** Citizens often approach police stations, consumer forums, or advocates without organized timelines, facts, or supporting evidence checklists.

---

## 3. Target Users

| User Persona | Primary Needs | Primary Module |
| :--- | :--- | :--- |
| **Indian Citizens** | Understand legal rights, organize grievance facts, prepare evidence checklists and preliminary drafts before consulting an advocate | Module A (Complaint Assistant) & Module B |
| **Law & Competitive Exam Students** | Study Constitutional Articles, compare Fundamental Rights vs. DPSP, review original text vs. judicial interpretations | Module B (Constitution AI Tutor) |
| **Legal Researchers & Educators** | Cross-reference constitutional provisions, statutory text, and traceable official citations | Module B & Legal Knowledge Base |

---

## 4. Product Goals

1. **Accessibility:** Enable natural-language legal intake and plain-language constitutional explanations.
2. **Traceability & Grounding:** Ground every statutory and constitutional reference in verified official Indian legal sources via hybrid Retrieval-Augmented Generation (RAG) and citation verification.
3. **Temporal Accuracy:** Screen incident dates before selecting applicable legislation (IPC vs. BNS, CrPC vs. BNSS, IEA vs. BSA).
4. **Safety First:** Detect imminent physical danger via rule-based routing and display India's emergency helpline (`112`) immediately without intake delays.
5. **Privacy & Control:** Keep user-uploaded documents strictly private, support PII masking, and allow user-initiated case/document deletion.

---

## 5. Implementation Status Summary

| Area | Status | Evidence in Repository |
| :--- | :--- | :--- |
| Next.js Frontend (10 routes, LegalTech UI, reusable components) | **Implemented and verified** | `frontend/src/app/*`, `frontend/src/components/*` |
| Frontend API Service Layer & Offline Handling | **Implemented and verified** | `frontend/src/services/*` |
| FastAPI Application Shell & Health Endpoints (`/`, `/api/v1/health`, `/api/v1/ready`) | **Implemented and verified** | `backend/app/main.py`, `backend/app/api/v1/endpoints/health.py` |
| Backend Configuration (`pydantic-settings`) & CORS | **Implemented and verified** | `backend/app/core/config.py`, `backend/.env.example` |
| Authentication, PostgreSQL Persistence, Document Storage & OCR | **Planned** | Directories scaffolded under `backend/app/` |
| AI Orchestration, Hybrid RAG (ChromaDB + BM25 + RRF), Citation Verification | **Planned** | Directories scaffolded under `backend/app/rag/`, `backend/app/workflows/` |

---

## 6. Functional Requirements

### 6.1 Module A: AI Legal Complaint Assistant

| Req ID | Requirement | Status |
| :--- | :--- | :--- |
| `FR-A01` | Accept natural-language legal problem descriptions via a chat interface with suggested prompts and file attachment support. | Implemented (UI) / Planned (Backend) |
| `FR-A02` | Detect imminent danger / emergency situations via rule-based checks and immediately display India's emergency number `112` (plus `100`, `1091`) without delaying the user. | Implemented (Client-side guardrail UI) / Planned (Server-side rule router) |
| `FR-A03` | Extract structured facts (category, incident date, location, parties, facts, missing info) and display them in a collapsible Case Analysis Panel. | Implemented (UI & demo state) / Planned (Backend extraction) |
| `FR-A04` | Ask structured, bounded follow-up questions (up to 5 rounds) to gather missing information. | Planned |
| `FR-A05` | Perform multi-label legal track classification across **Criminal**, **Civil**, and **Revenue** categories. | Planned |
| `FR-A06` | Identify relevant jurisdiction and screen incident date against temporal legislation rules (IPC/BNS, CrPC/BNSS, IEA/BSA) and preliminary limitation periods. | Planned |
| `FR-A07` | Retrieve relevant Indian statutes and verified judgments via hybrid search (ChromaDB + BM25 + RRF + optional cross-encoder reranking). | Planned |
| `FR-A08` | Perform element-by-element statutory applicability analysis and verify citations before presenting them. | Planned |
| `FR-A09` | Present structured preliminary legal guidance (8 sections: summary, provisions, applicability, missing info, evidence checklist, next steps, legal sources, complaint draft). | Implemented (UI viewer) / Planned (Backend generation) |
| `FR-A10` | Generate a structured preliminary complaint draft explicitly marked for user and qualified advocate review. | Implemented (Draft preview UI) / Planned (Backend generator) |

### 6.2 Module B: Indian Constitution AI Tutor

| Req ID | Requirement | Status |
| :--- | :--- | :--- |
| `FR-B01` | Provide a dedicated Constitution Q&A chat and Article lookup workspace visually distinct from Module A. | Implemented (UI) / Planned (Backend) |
| `FR-B02` | Identify and retrieve relevant Constitutional Articles, Parts, and Schedules from an official constitutional corpus. | Planned |
| `FR-B03` | Display verbatim **Original Constitutional Text** clearly separated from plain-language explanations and **Relevant Judicial Interpretations**. | Implemented (7-section UI card) / Planned (Backend retrieval) |
| `FR-B04` | Provide clickable **Related Articles** and verified **Sources and References** with official links. | Implemented (UI) / Planned (Backend) |

### 6.3 Platform & Case Management

| Req ID | Requirement | Status |
| :--- | :--- | :--- |
| `FR-P01` | User Dashboard summarizing Total Cases, Active Cases, Saved Documents, Conversations, and quick access to Modules A and B. | Implemented (UI with demo data) / Planned (Live backend data) |
| `FR-P02` | Case Management (`/cases`, `/cases/[id]`) with search, status filtering, sorting, and case deletion. | Implemented (UI with demo data) / Planned (PostgreSQL CRUD) |
| `FR-P03` | Document Center (`/documents`) with drag-and-drop upload, privacy notice, honest OCR status reporting, metadata preview, and deletion. | Implemented (UI) / Planned (Encrypted storage & OCR) |
| `FR-P04` | Unified Chat History (`/history`) separating Complaint Assistant and Constitution AI sessions. | Implemented (UI with demo data) / Planned (PostgreSQL persistence) |
| `FR-P05` | Settings (`/settings`) for profile, language selection (English, Hindi, Gujarati), PII masking toggle, security, logout, and data deletion. | Implemented (UI) / Planned (Backend persistence & localization) |
| `FR-P06` | User registration, login, and JWT-based session management (`/login`). | Implemented (UI scaffold) / Planned (Backend auth) |

---

## 7. Non-Functional Requirements

| Category | Requirement | Status |
| :--- | :--- | :--- |
| **Performance** | Frontend pages must build as optimized Next.js bundles; backend health endpoint responds in `< 100ms`; target RAG response latency `< 8s` (P95, planned). | Partially Verified (Frontend build passes) / Planned (Backend SLA) |
| **Reliability** | Frontend must handle backend unavailability gracefully without faking AI responses or OCR completion. | Implemented and verified |
| **Responsiveness** | Full usability across desktop, laptop, tablet, and mobile viewports. | Implemented and verified |
| **Accessibility** | Semantic HTML, ARIA labels on modals/alerts, high-contrast LegalTech typography. | Implemented and verified |
| **Security & Privacy** | JWT/RBAC authentication, ownership checks, encrypted private document storage, PII masking, audit logging. | Planned |
| **Maintainability** | Modular component architecture in `frontend/src/components/` and layered FastAPI architecture in `backend/app/`. | Implemented (Frontend) / Scaffolded (Backend) |

---

## 8. Core User Journeys

1. **Emergency Safety Journey:** User describes an imminent physical threat in `/complaint` -> Rule-based detector triggers immediately -> India Emergency Banner (`112`, `100`, `1091`) appears prominently without asking intake questions -> User can call emergency services or confirm safety before continuing.
2. **Complaint Preparation Journey:** User opens `/complaint` -> Describes legal issue -> Reviews extracted facts & missing info in Case Analysis Panel -> Answers clarification questions -> Uploads supporting documents in `/documents` -> Receives verified 8-section preliminary legal assessment & evidence checklist -> Reviews draft with a qualified advocate.
3. **Constitutional Study Journey:** Student opens `/constitution` -> Searches or asks about an Article (e.g., Article 21) -> Reads verbatim Original Constitutional Text -> Reads plain-language explanation -> Explores Related Articles and visually separated Judicial Interpretations -> Verifies official source links.
4. **Case Tracking & Privacy Journey:** User reviews active cases in `/cases` -> Opens `/cases/[id]` -> Manages uploaded files in `/documents` -> Adjusts PII masking or deletes case data in `/settings`.

---

## 9. Business Rules & Legal Safety Requirements

1. **No Fabrication:** Never fabricate facts, witnesses, dates, statutory sections, Constitutional Articles, or court judgments.
2. **Fact Taxonomy Separation:** Explicitly distinguish: (a) User-reported facts, (b) AI-extracted facts, (c) Inferences, (d) Unknown information, and (e) Available evidence.
3. **No Legal Determinations:** Never declare any party guilty, predict court verdicts, or guarantee legal outcomes.
4. **Advocate Disclaimer:** Clearly display that NyayaAI provides preliminary legal information and does not replace a qualified advocate.
5. **Preliminary Limitation Screening:** Any limitation period feedback must be framed as preliminary informational screening, not definitive legal advice.
6. **Mandatory Citation Verification:** Retrieved statutory provisions and judgments must pass verification against the indexed official corpus prior to display.
7. **Honest OCR & Backend States:** The frontend must never claim OCR extraction succeeded or AI legal reasoning was performed when the backend is offline.

---

## 10. Privacy Requirements

- Sensitive personal information (Aadhaar, PAN, bank details, addresses) must be protected via user upload warnings (implemented in `DocumentUpload.tsx`) and server-side PII masking before LLM invocation (planned).
- Confidential user documents must be stored in private encrypted storage and **never** indexed into the shared public ChromaDB legal corpus.
- Users must be able to delete individual documents, individual cases, all case data, or their entire account (UI modals implemented; backend cascade erasure planned).

---

## 11. MVP Scope vs. Future Scope vs. Out-of-Scope

### MVP Scope
- Complete responsive Next.js frontend (**Implemented**).
- FastAPI backend core with health checks (**Implemented**), JWT auth, PostgreSQL persistence, and private document upload (**Planned**).
- Core official legal corpus (Constitution of India, IPC, BNS, CrPC, BNSS, IEA, BSA) indexed in ChromaDB + BM25 (**Planned**).
- Working Module A (Complaint Assistant) and Module B (Constitution AI) powered by Gemini + RRF hybrid retrieval + citation verification (**Planned**).

### Future Scope
- Full Hindi and Gujarati UI and response localization (selector UI implemented; translations planned).
- Voice input for complaint intake (placeholder button implemented).
- Cross-encoder reranking optimization and expanded State legislation / High Court judgment coverage.
- Advocate-facing brief export and workflow tools.

### Out of Scope
- Automated court filing or e-Filing portal submission on behalf of users.
- Legal representation, formal legal opinions, or advocate-client privileged counseling.
- Non-Indian legal jurisdictions.
- Predicting judicial outcomes or sentencing.

---

## 12. Acceptance Criteria

- All 10 frontend routes compile with zero TypeScript (`npx tsc --noEmit`) and ESLint (`npm run lint`) errors (**Verified**).
- Backend health endpoints (`GET /api/v1/health`, `GET /api/v1/ready`) return HTTP 200 JSON responses (**Implemented; automated pytest verification pending**).
- Emergency prompts trigger India `112` guidance immediately without blocking intake (**Client-side verified; server-side rule router pending**).
- Every AI-generated statutory or constitutional answer in MVP includes verified source metadata and passes citation verification (**Planned**).

