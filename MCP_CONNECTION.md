# Model Context Protocol (MCP) Connection Strategy

| Metadata | Value |
| :--- | :--- |
| **Document Name** | MCP_CONNECTION.md |
| **Project Name** | NyayaAI — AI-Powered Indian Legal Assistance Platform |
| **Version** | 1.0 |
| **Last Updated** | 2026-11-29 |
| **Status** | Planned / Proposed Architecture (No MCP servers or clients implemented yet) |

---

## 1. Current Status

- Although `mcp==1.28.1` appears in the frozen `backend/requirements.txt`, **no MCP servers, MCP clients, or MCP tool bindings currently exist** in the NyayaAI repository.
- Everything in this document describes a **planned, optional extensibility strategy** for future phases.

---

## 2. MCP Overview

The **Model Context Protocol (MCP)** provides a standardized JSON-RPC interface allowing AI orchestration layers (MCP Clients) to discover and invoke external tools, structured data sources, and verification utilities (MCP Servers) through well-defined schemas and strict permission boundaries.

For NyayaAI, MCP can cleanly decouple core AI workflows from specialized read-only legal lookup utilities without hardcoding vendor-specific tool integrations into the FastAPI workflows.

---

## 3. Potential MCP Architecture (Planned)

```mermaid
flowchart LR
    subgraph Backend["NyayaAI FastAPI Backend (MCP Host / Client)"]
        Orch["AI Orchestration Layer"]
        Policy["Tool Policy & Auth Gate"]
        Client["MCP Client Manager"]
    end

    subgraph Servers["Planned Read-Only MCP Servers"]
        S1["Legal Corpus MCP Server\n(ChromaDB + BM25 Search)"]
        S2["Citation Verifier MCP Server\n(Official Source Lookup)"]
        S3["Temporal Rules MCP Server\n(IPC/BNS Effective Date Checks)"]
    end

    Orch --> Policy --> Client
    Client <-->|"JSON-RPC (stdio / Streamable HTTP)"| S1
    Client <-->|"JSON-RPC"| S2
    Client <-->|"JSON-RPC"| S3
```

---

## 4. Client & Server Responsibilities (Planned)

- **MCP Client (inside NyayaAI Backend):**
  - Manages lifecycle and connection health to allow-listed internal MCP servers.
  - Enforces per-request timeouts, circuit breakers, and tool-call budgets (e.g., max 5 tool invocations per user turn).
  - Strips or masks user PII before passing query arguments to any MCP server.
- **MCP Servers (Isolated Services):**
  - Expose deterministic, read-only legal tools with strict JSON Schema input/output contracts.
  - Never mutate user case databases directly.
  - Return verbatim official text and verifiable metadata (Act, Section/Article, effective date, source URL).

---

## 5. Tool Discovery, Invocation & Permissions (Planned)

- **Tool Discovery:** On startup, the MCP Client queries `tools/list` from explicitly allow-listed servers only (never dynamic untrusted endpoints).
- **Tool Invocation:** Workflows invoke tools via `tools/call` with validated Pydantic arguments; results are validated against expected schemas before entering LLM context.
- **Permissions & Authentication:**
  - Internal MCP servers communicate over authenticated private network transport (bearer token / mTLS over Streamable HTTP or local `stdio` inside container boundaries).
  - Read-only least-privilege access: legal lookup MCP servers have **zero access** to PostgreSQL user tables or private user document storage.

---

## 6. Security Boundaries, Error Handling & Logging (Planned)

- **Data Access Boundary:** Confidential user files and PII must never cross into external or shared MCP servers.
- **Error Handling:** Tool timeouts, malformed responses, or server crashes must fail closed (surface a degraded-service notice rather than letting the LLM hallucinate missing statutory text).
- **Audit Logging:** Log every MCP tool invocation (`tool_name`, sanitized arguments, latency, status, corpus version) in the backend audit log for traceability.

---

## 7. Potential Future MCP Integrations (Planned)

1. **Constitution & Statute Lookup MCP Server:** Read-only lookup of verbatim Indian Constitutional Articles and Central/State Act sections.
2. **Citation Verification MCP Server:** Deterministic check verifying whether an LLM-cited section or judgment exists in the verified corpus.
3. **Limitation & Temporal Screening MCP Server:** Structured date-aware rules lookup for IPC/BNS commencement and preliminary limitation schedules.
4. **Official Gazette Sync MCP Server (Admin/Offline Only):** Scheduled ingestion helper checking official legislative feeds for amendments.

