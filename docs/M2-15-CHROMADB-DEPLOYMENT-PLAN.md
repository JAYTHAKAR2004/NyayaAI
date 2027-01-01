# NyayaAI — M2-15 ChromaDB Production Deployment Plan

**Date:** 2027-01-01  
**Status:** **DESIGN PREPARED — APPROVAL REQUIRED BEFORE DEPLOYING**  
**Zero collections migrated and zero indexing executed in M2-15.**

## 1. Existing Collections & Code Constraints

| Collection | Status (Local Docker Volume) | Embedding Dim | Adapter |
| :--- | :--- | ---: | :--- |
| `nyayaai_constitution_v2` | `50` canary chunks (of `801` total) | `3072` | `ChromaV2ClientAdapter` (`v2_vector_retriever.py`) |
| `nyayaai_bns_2023_v1` | `50` canary chunks (of `450` total) | `3072` | `BnsChromaV2ClientAdapter` (`bns_vector_retriever.py`) |

**Critical Code Finding (`backend/app/rag/indexing/chroma_v2_adapter.py:42`):**
`ChromaV2ClientAdapter` currently calls plain `chromadb.HttpClient(host=host, port=port)` with **no `ssl=True`**, **no auth headers**, and **no `tenant`/`database`** arguments.

**Critical Safety Rule:**
- **Never** run production ChromaDB on Render's ephemeral web-service filesystem.
- **Never** expose unauthenticated ChromaDB to the public internet.

## 2. Deployment Architecture Options

| Option | Persistence | Security | Code Change Required | Est. Cost | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **A. Render Private Service (`pserv`) + Persistent Disk** | Render Persistent Disk (`/data`, `IS_PERSISTENT=TRUE`, `5–10 GB`) | **Internal-only private network** (`http://nyayaai-chromadb:8000`, zero public URL) | **None** (matches `HttpClient(host, port)`) | Paid `starter` pserv + `~$0.25/GB/mo` disk | **Recommended first production option** |
| **B. Managed Chroma Cloud** | Fully managed | TLS + API key auth | **Yes** — update `chroma_v2_adapter.py` for `CloudClient` / `ssl=True` + headers | Pay-as-you-go / tier | Best long-term low-ops option |
| **C. Self-hosted VM (Fly/EC2/DO)** | EBS / NVMe volume + snapshots | VPC / WireGuard / TLS proxy | Minor if HTTPS | `$6–$20/mo` | Good if consolidating parser sidecar too |

## 3. Initial Production Launch Mode (Low-Risk)

Start `nyayaai-backend` with **`RAG_ENABLE_V2_VECTOR_RETRIEVAL="false"`**:
- Offline BM25 retrieval covers **all `801` Constitution + `450` BNS chunks** (`0` ChromaDB runtime dependency, `0` Gemini embedding cost).
- Once the persistent ChromaDB private service is approved, deployed, and populated (either restored from the verified `pre_relocation_20261230` canary archive or authorized full `1,151`-chunk indexing after advocate review), verify heartbeat & counts (`50`/`50` or `801`/`450`, `3072`-dim) before flipping `RAG_ENABLE_V2_VECTOR_RETRIEVAL="true"`.

## 4. Backup & Restore Strategy for ChromaDB

1. Keep the existing verified cold tar archive in `D:\Downloads\BEST AI PROJECTS\DockerBackups\pre_relocation_20261230` untouched.
2. Enable Render Persistent Disk snapshots (and periodic off-site encrypted archive exports of `/data`).
3. Before upgrading ChromaDB image digest beyond `sha256:19dd87334f64383b2d386cd4216b5331044642f62688e8397c12da4e38bec990`, snapshot `/data` and test compatibility in an isolated disposable container first.
