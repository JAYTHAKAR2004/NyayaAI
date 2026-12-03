# UI/UX Design System

| Metadata | Value |
| :--- | :--- |
| **Document Name** | DESIGN.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Implemented and Verified (Frontend Design System) |

---

## 1. Design Philosophy

NyayaAI adopts a **trustworthy, editorial LegalTech SaaS** aesthetic tailored for high-stakes legal information and constitutional study.

### Core Visual Principles
- **Clarity Over Decoration:** Generous whitespace, structured cards, clear typographic hierarchy, and restrained color usage.
- **Explicit Module Distinction:** Module 1 (Legal Complaint Assistant) uses crisp primary blue (`#2563EB`) workflow cues, while Module 2 (Indian Constitution AI) uses editorial study accents (`#16A34A` / `#142B42`) and serif primary-text blocks so users never confuse grievance intake with constitutional study.
- **Transparency First:** Demonstration data, legal disclaimers, emergency notices (`112`), and backend connection states are always visibly surfaced.
- **What Is Intentionally Avoided:** Heavy gradients, excessive glassmorphism, overcrowded dashboards, decorative animations, and generic marketing layouts.

---

## 2. Color System

Verified directly from [`frontend/src/app/globals.css`](frontend/src/app/globals.css):

| Token | CSS Variable | Hex Value | Usage |
| :--- | :--- | :--- | :--- |
| **Primary Navy** | `--nyaya-navy` | `#142B42` | Brand headers, persistent sidebar background, primary CTAs, headings |
| **Secondary Navy** | `--nyaya-navy-secondary` | `#203C56` | Hover states on navy buttons/sidebar items, section labels |
| **Background** | `--nyaya-bg` | `#F7F9FC` | Application canvas background, subtle card interiors |
| **Surface** | `--nyaya-surface` | `#FFFFFF` | Cards, top bars, modals, chat bubbles, input containers |
| **Primary Accent** | `--nyaya-accent` | `#2563EB` | Active sidebar item, primary interactive links, focus rings, Module 1 badges |
| **Accent Hover** | `--nyaya-accent-hover` | `#1D4ED8` | Hover state for primary accent buttons |
| **Success** | `--nyaya-success` | `#16A34A` | Completed checklist items, Draft Generated badge, Module 2 accents |
| **Warning** | `--nyaya-warning` | `#D97706` | Legal disclaimer banners, missing information, pending OCR badges |
| **Danger** | `--nyaya-danger` | `#DC2626` | India Emergency `112` banner, destructive delete buttons, offline errors |
| **Text Primary** | `--nyaya-text` | `#172B3A` | Body text and primary content |
| **Text Secondary** | `--nyaya-text-secondary` | `#64748B` | Captions, metadata, placeholders, helper text |
| **Border** | `--nyaya-border` | `#E2E8F0` | Card borders, table dividers, input outlines |

---

## 3. Typography

Verified from [`frontend/src/app/globals.css`](frontend/src/app/globals.css) and [`frontend/src/app/layout.tsx`](frontend/src/app/layout.tsx):

- **Primary Sans-Serif (`--font-sans`):** `"Inter", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif` (offline-safe font stack ensuring deterministic builds).
- **Monospace (`--font-mono`):** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` — used for Article numbers (`Article 21`), step indices (`STEP 01`), file MIME types, and citation reference labels.
- **Serif (`font-serif`):** Used specifically in `ConstitutionAnswerCard.tsx` for verbatim **Original Constitutional Text** blockquotes to visually separate primary constitutional language from plain-language commentary.

---

## 4. Layout Structure & Navigation System

### Public Marketing Layout (`/`, `/login`)
- **Sticky Top Navbar** ([`Navbar.tsx`](frontend/src/components/navigation/Navbar.tsx)): Brand logo (`Scale` icon + `NyayaAI`), links (`Home`, `Legal Assistance`, `Constitution AI`, `About`), `Login`, and `Get Started` CTA, plus responsive mobile menu drawer.
- **Footer** ([`Footer.tsx`](frontend/src/components/layout/Footer.tsx)): 4-column navy footer with platform links, legal/trust links, and disclaimer statement.

### Authenticated / Workspace Layout (`AppShell.tsx`)
Used by `/dashboard`, `/complaint`, `/constitution`, `/cases`, `/cases/[id]`, `/documents`, `/history`, and `/settings`:
- **Persistent Left Sidebar (Desktop `lg+`)** ([`Sidebar.tsx`](frontend/src/components/navigation/Sidebar.tsx)): 256px (`w-64`) dark navy rail with 7 navigation items:
  1. `Overview` (`/dashboard`)
  2. `Legal Complaint Assistant` (`/complaint`, `Module 1` badge)
  3. `Constitution AI` (`/constitution`, `Module 2` badge)
  4. `My Cases` (`/cases`)
  5. `Documents` (`/documents`)
  6. `Chat History` (`/history`)
  7. `Settings` (`/settings`)
  - Footer includes a persistent **Emergency in India? Dial 112** card and legal disclaimer.
- **Sticky Top Header Bar**: Mobile drawer toggle (`Menu`), page title/subtitle, contextual `headerActions`, and account avatar link to `/settings`.
- **Full-Bleed Mode (`fullBleed={true}`)**: Used by `/complaint` and `/constitution` so chat workspaces span edge-to-edge without extra outer padding.

---

## 5. Component Hierarchy

Verified from `frontend/src/components/`:

```text
components/
├── layout/
│   ├── AppShell.tsx                 # Workspace shell (Sidebar + Topbar + Main)
│   └── Footer.tsx                   # Landing page footer
├── navigation/
│   ├── Navbar.tsx                   # Public sticky navigation bar
│   └── Sidebar.tsx                  # Workspace navigation rail + mobile drawer
├── common/
│   ├── BackendStatusBanner.tsx      # FastAPI offline/connection status banner
│   ├── ConfirmationModal.tsx        # Accessible modal for destructive actions
│   ├── DisclaimerBanner.tsx         # Full & compact legal disclaimer banner
│   ├── EmptyState.tsx               # Reusable zero-data state
│   ├── LoadingIndicator.tsx         # Accessible loading spinner with label
│   └── StatusBadge.tsx              # CaseStatusBadge, DocumentStatusBadge, DemoBadge
├── dashboard/
│   └── DashboardCard.tsx            # KPI summary metric card
├── chat/
│   ├── ChatInput.tsx                # Multiline input, Shift+Enter, attach, voice placeholder
│   ├── ChatMessage.tsx              # User/assistant/error chat bubble with extraContent slot
│   └── SuggestedPrompt.tsx          # Clickable prompt starter card
├── complaint/
│   ├── CaseInformationPanel.tsx     # Collapsible right-hand case intake & 6-stage tracker
│   ├── LegalAssessmentView.tsx      # 8-section structured legal assessment viewer
│   ├── LegalProvisionCard.tsx       # Statutory provision + applicability + IPC/BNS note
│   ├── CitationCard.tsx             # Verifiable legal source card with external link
│   ├── EvidenceChecklist.tsx        # Interactive document readiness checklist
│   └── EmergencyGuidanceBanner.tsx  # Prominent India 112 / 100 / 1091 safety notice
├── constitution/
│   └── ConstitutionAnswerCard.tsx   # 7-section Article viewer separating text vs. jurisprudence
└── documents/
    └── DocumentUpload.tsx           # Drag-and-drop uploader + PII privacy notice
```

---

## 6. Interface Patterns & States

### Responsive Design
- **Desktop (`xl+`):** Persistent navigation sidebar + main workspace + optional left history rail (`/complaint`, `/constitution`) + collapsible right `CaseInformationPanel` (`/complaint`).
- **Tablet / Laptop (`md`–`lg`):** Collapsible drawers for navigation and complaint history; responsive 2-column grids.
- **Mobile (`< md`):** Single-column layout, slide-over navigation drawer, card-based case list (replacing desktop table in `/cases`), and compact chat controls.

### Accessibility
- Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`).
- ARIA attributes on interactive states: `role="alert"` (`EmergencyGuidanceBanner`, `BackendStatusBanner`), `role="dialog"` + `aria-modal="true"` (`ConfirmationModal`, document viewer), `role="status"` + `aria-live="polite"` (`LoadingIndicator`), `role="note"` (`DisclaimerBanner`).
- Explicit `aria-label` attributes on icon-only buttons and filter selects.

### Loading, Empty, Error & Form Validation States
- **Loading States:** `LoadingIndicator` displayed inline during chat requests and inside the `<Suspense>` fallback on `/cases/[id]`; buttons disable with status text (`Checking...`, `Uploading...`).
- **Empty States:** `EmptyState` renders dashed-border guidance cards with reset actions when case search, chat history filter, or document lists have zero results.
- **Error States:** `BackendStatusBanner` and error-styled `ChatMessage` bubbles (`isError: true`) report exact FastAPI connectivity issues (`http://localhost:8000/api/v1`) without fabricating AI responses.
- **Form Validation:** Native HTML5 validation (`required`, `type="email"`) on `/login` and `/settings`, disabled send buttons on empty trimmed chat inputs, and file extension filtering (`accept=".pdf,.png,.jpg,.jpeg,.doc,.docx"`) on uploads.

---

## 7. Chat, Complaint & Constitution Interface Design

### Complaint Assistant (`/complaint`)
- **Three-zone desktop workspace:** Left History & Saved Cases rail -> Center Chat Stream + Multiline `ChatInput` -> Collapsible Right `CaseInformationPanel`.
- **6-Stage Tracker:** Visually highlights `Initial Complaint`, `Clarification`, `Info Collection`, `Preliminary Assessment`, `Legal Guidance`, and `Complaint Draft`.
- **8-Section Legal Assessment:** Displays Complaint Summary, Potentially Relevant Legal Provisions (`LegalProvisionCard`), Explanation of Applicability, Missing Information, Interactive `EvidenceChecklist`, Recommended Next Steps, Legal Sources (`CitationCard`), and Complaint Draft (with mandatory advocate-review badge).
- **Emergency Override:** `EmergencyGuidanceBanner` displays `tel:112`, `tel:100`, and `tel:1091` links at the top of the message stream whenever urgent danger keywords are detected or toggled.

### Constitution AI Tutor (`/constitution`)
- **Two-zone workspace:** Left Article & Topic Lookup rail (quick search + Key Constitutional Parts `Part III`, `Part IV`, `Part IVA`, `Part V` + study history) -> Center Constitutional Chat.
- **7-Section `ConstitutionAnswerCard`:** Clearly separates (1) Article Number, (2) Article Title, (3) **Original Constitutional Text** (navy left-accented serif blockquote with `Primary Text` badge), (4) Explanation in Simple Language, (5) clickable Related Articles, (6) **Relevant Judicial Interpretations** (blue-tinted card with `Court Jurisprudence (Distinct from Original Text)` badge), and (7) Sources and References.

