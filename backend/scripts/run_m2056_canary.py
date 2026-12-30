"""Narrowly scoped M2-05.6 two-collection 100-chunk canary runner.

Safety invariants (non-negotiable):
- Leaves PHASE_2B_LIVE_EXECUTION_ENABLED=False, CLI_LIVE_CLIENT_WIRING_ENABLED=False,
  and NYAYAAI_ENABLE_V2_INDEXING untouched (full-corpus 1,251-chunk indexing stays locked).
- Hard-caps execution at EXACTLY 50 Constitution v2 + 50 BNS 2023 = 100 total chunks.
- Allowlists ONLY collections {"nyayaai_constitution_v2", "nyayaai_bns_2023_v1"} and
  corpora {"constitution_v2", "bns_2023"}. Immediately refuses IPC, BNSS, v1
  ("nyayaai_legal_documents"), or any >100 chunk request.
- Defaults strictly to --dry-run; live Gemini calls require BOTH --execute-canary
  and --confirm-max-100.
- Uses deterministic selection (pinned representative legal provisions + sorted IDs)
  and records full verifiable metrics without ever printing API credentials.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any

from dotenv import dotenv_values

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION, V1_PROTECTED_COLLECTION
from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_V2_COLLECTION,
    BnsChromaV2ClientAdapter,
    build_bns_v2_provenance,
    convert_bns_chunks_to_v2,
    load_bns_chunks_jsonl,
)
from app.rag.indexing.chroma_v2_adapter import ChromaV2ClientAdapter
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    DEFAULT_V2_MODEL,
    DEFAULT_V2_PROVIDER,
    V2EmbeddingProvenance,
    validate_chunks_for_v2_indexing,
    validate_embedding_vectors,
)
from app.rag.retrieval.bns_vector_retriever import BnsDenseVectorRetrieverAdapter
from app.rag.retrieval.v2_vector_retriever import ChromaV2VectorRetrieverAdapter

MAX_CANARY_PER_CORPUS = 50
MAX_CANARY_TOTAL = 100
ALLOWED_COLLECTIONS = frozenset({DEFAULT_V2_COLLECTION, DEFAULT_BNS_V2_COLLECTION})
ALLOWED_CORPORA = frozenset({"constitution_v2", "bns_2023"})
EXPECTED_CONST_JSONL_SHA = "2a96f1ca41c060387468f43408e8a9c5c4850f77305c6d11cdf62f0448e34a58"
EXPECTED_BNS_SOURCE_SHA = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
EXPECTED_BNS_JSONL_SHA = "523a4040a133a2ccb599c2d52e8c7a28b4cdbdcb575383ddbb821def18de628c"

PINNED_CONST_ARTICLES = ("14", "19", "21", "32")
PINNED_BNS_SECTIONS = ("103", "106", "303")
CANARY_BATCH_SIZE = 25
CANARY_PACE_SECONDS = 2.0


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _enforce_allowlists(
    *,
    corpora: list[str],
    collections: list[str],
    const_limit: int,
    bns_limit: int,
) -> None:
    for c in corpora:
        cl = c.strip().lower()
        if cl in ("ipc", "ipc_1860", "bnss", "bnss_2023"):
            raise ValueError(f"REFUSED: Corpus '{c}' is deferred and prohibited in M2-05.6.")
        if cl not in ALLOWED_CORPORA:
            raise ValueError(f"REFUSED: Corpus '{c}' is outside canary allowlist {sorted(ALLOWED_CORPORA)}.")
    for col in collections:
        if col.strip().lower() == V1_PROTECTED_COLLECTION.lower():
            raise ValueError(f"REFUSED: Protected v1 collection '{V1_PROTECTED_COLLECTION}' is prohibited.")
        if col not in ALLOWED_COLLECTIONS:
            raise ValueError(f"REFUSED: Collection '{col}' is outside canary allowlist {sorted(ALLOWED_COLLECTIONS)}.")
    if const_limit < 0 or bns_limit < 0:
        raise ValueError("Canary limits must be non-negative.")
    if const_limit > MAX_CANARY_PER_CORPUS or bns_limit > MAX_CANARY_PER_CORPUS:
        raise ValueError(f"REFUSED: Per-corpus limit exceeds {MAX_CANARY_PER_CORPUS}.")
    if const_limit + bns_limit > MAX_CANARY_TOTAL:
        raise ValueError(f"REFUSED: Total requested chunks ({const_limit + bns_limit}) exceeds hard cap {MAX_CANARY_TOTAL}.")


def select_constitution_canary(const_path: Path, limit: int = 50) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sha = _sha256_file(const_path)
    if sha != EXPECTED_CONST_JSONL_SHA:
        raise RuntimeError(f"Constitution JSONL SHA-256 mismatch: {sha}")
    raw = [json.loads(ln) for ln in const_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    prepared, dups, errs = validate_chunks_for_v2_indexing(raw)
    if dups or errs:
        raise RuntimeError(f"Constitution validation failed: {errs[:3]}")

    # Non-synthetic deterministic selection: pinned Articles 14, 19, 21, 32 + sorted chunk IDs.
    non_synth = [r for r in prepared if r["metadata"].get("is_synthetic") is False]
    pinned = [
        r for r in non_synth
        if str(r["metadata"].get("article_number") or "").strip() in PINNED_CONST_ARTICLES
    ]
    pinned.sort(key=lambda r: r["id"])
    pinned_ids = {r["id"] for r in pinned}
    rest = sorted((r for r in non_synth if r["id"] not in pinned_ids), key=lambda r: r["id"])
    selected = (pinned + rest)[:limit]
    assert len(selected) == limit

    meta = {
        "source_file": str(const_path.name),
        "source_sha256": sha,
        "corpus_total_chunks": len(prepared),
        "non_synthetic_pool": len(non_synth),
        "selection_method": "pinned_articles_14_19_21_32_plus_sorted_ids_non_synthetic",
        "selected_count": len(selected),
        "selected_ids": [r["id"] for r in selected],
        "pinned_articles_included": sorted({str(r["metadata"].get("article_number")) for r in pinned}),
    }
    return selected, meta


def select_bns_canary(bns_path: Path, limit: int = 50) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sha = _sha256_file(bns_path)
    if sha != EXPECTED_BNS_JSONL_SHA:
        raise RuntimeError(f"BNS JSONL SHA-256 mismatch: {sha}")
    raw = load_bns_chunks_jsonl(bns_path)
    converted = convert_bns_chunks_to_v2(raw, expected_source_sha256=EXPECTED_BNS_SOURCE_SHA)

    # Deterministic selection: pinned Sections 103, 106, 303 + sorted source_chunk_id.
    pinned = [
        r for r in converted
        if str(r["metadata"].get("section_number") or "").strip() in PINNED_BNS_SECTIONS
    ]
    pinned.sort(key=lambda r: str(r["metadata"]["source_chunk_id"]))
    pinned_ids = {r["id"] for r in pinned}
    rest = sorted((r for r in converted if r["id"] not in pinned_ids), key=lambda r: str(r["metadata"]["source_chunk_id"]))
    selected = (pinned + rest)[:limit]
    assert len(selected) == limit

    meta = {
        "source_file": str(bns_path.name),
        "source_jsonl_sha256": sha,
        "source_pdf_sha256": EXPECTED_BNS_SOURCE_SHA,
        "corpus_total_chunks": len(converted),
        "selection_method": "pinned_sections_103_106_303_plus_sorted_source_chunk_ids",
        "selected_count": len(selected),
        "selected_ids": [r["id"] for r in selected],
        "selected_source_chunk_ids": [str(r["metadata"]["source_chunk_id"]) for r in selected],
        "pinned_sections_included": sorted({str(r["metadata"].get("section_number")) for r in pinned}),
    }
    return selected, meta


def _embed_with_metrics(
    embedder: Any,
    records: list[dict[str, Any]],
    *,
    batch_size: int = CANARY_BATCH_SIZE,
    pace_seconds: float = CANARY_PACE_SECONDS,
) -> tuple[list[list[float]], dict[str, Any]]:
    all_vecs: list[list[float]] = []
    requests = 0
    retries = 0
    failures = 0
    t0 = time.monotonic()

    batches = math.ceil(len(records) / batch_size) if records else 0
    for b_idx, start in enumerate(range(0, len(records), batch_size), start=1):
        batch = records[start : start + batch_size]
        texts = [r["content"] for r in batch]
        for attempt in range(1, 4):
            try:
                requests += 1
                vecs = embedder.embed_documents(texts)
                validate_embedding_vectors(vecs, expected_count=len(batch), expected_dimension=DEFAULT_V2_DIMENSION)
                all_vecs.extend([[float(x) for x in v] for v in vecs])
                break
            except Exception as exc:  # noqa: BLE001
                err_l = f"{type(exc).__name__} {exc}".lower()
                transient = any(t in err_l for t in ("429", "500", "502", "503", "504", "timeout", "connection", "resource_exhausted"))
                if not transient or attempt == 3:
                    failures += 1
                    raise RuntimeError(f"Canary embedding failed at batch {b_idx} ({type(exc).__name__}).") from exc
                retries += 1
                time.sleep(2.0 * (2 ** (attempt - 1)))
        if pace_seconds > 0 and b_idx < batches:
            time.sleep(pace_seconds)

    return all_vecs, {
        "embedding_requests": requests,
        "chunks_embedded": len(all_vecs),
        "retries": retries,
        "failures": failures,
        "elapsed_seconds": round(time.monotonic() - t0, 3),
    }


def _get_or_create_col(adapter: Any, collection_name: str, metadata: dict[str, Any]) -> Any:
    existing = adapter.list_collections()
    names = {c if isinstance(c, str) else getattr(c, "name", "") for c in existing}
    if collection_name in names:
        return adapter.get_collection(collection_name, validate_provenance=True, check_sample_dimension=True)
    return adapter.create_collection(collection_name, metadata=metadata)


def _filter_unpersisted(collection: Any, records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    ids = [r["id"] for r in records]
    got = collection.get(ids=ids, include=[])
    present = set(got.get("ids") or [])
    remaining = [r for r in records if r["id"] not in present]
    return remaining, len(present)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M2-05.6 100-chunk two-collection canary runner")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18002)
    parser.add_argument("--const-limit", type=int, default=50)
    parser.add_argument("--bns-limit", type=int, default=50)
    parser.add_argument("--corpora", nargs="+", default=["constitution_v2", "bns_2023"])
    parser.add_argument("--collections", nargs="+", default=[DEFAULT_V2_COLLECTION, DEFAULT_BNS_V2_COLLECTION])
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--execute-canary", action="store_true")
    parser.add_argument("--confirm-max-100", action="store_true")
    parser.add_argument("--skip-token-check", action="store_true")
    args = parser.parse_args(argv)

    _enforce_allowlists(
        corpora=list(args.corpora),
        collections=list(args.collections),
        const_limit=args.const_limit,
        bns_limit=args.bns_limit,
    )

    const_path = BACKEND_ROOT / "reports/constitution_chunks_v2/chunks.jsonl"
    bns_path = BACKEND_ROOT / "data/legal_corpus/bns/bns_chunks.jsonl"
    const_recs, const_meta = select_constitution_canary(const_path, args.const_limit)
    bns_recs, bns_meta = select_bns_canary(bns_path, args.bns_limit)

    report: dict[str, Any] = {
        "mode": "execute" if (args.execute_canary and args.confirm_max_100) else "dry_run",
        "model": DEFAULT_V2_MODEL,
        "provider": DEFAULT_V2_PROVIDER,
        "expected_dimension": DEFAULT_V2_DIMENSION,
        "chroma_endpoint": f"http://{args.host}:{args.port}",
        "constitution": const_meta,
        "bns": bns_meta,
    }

    if not (args.execute_canary and args.confirm_max_100):
        print(json.dumps({"mode": "dry_run", "const_selected": len(const_recs), "bns_selected": len(bns_recs), "total": len(const_recs) + len(bns_recs)}, indent=2))
        if args.output_json:
            args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 0

    api_key = dotenv_values(BACKEND_ROOT / ".env").get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY missing.")

    from google import genai
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    # Token check for selected 100 chunks (prevents oversized API rejection before embedding).
    token_stats: dict[str, Any] = {"checked": False}
    if not args.skip_token_check:
        tclient = genai.Client(api_key=api_key)
        c_max = max(int(tclient.models.count_tokens(model=DEFAULT_V2_MODEL, contents=r["content"]).total_tokens) for r in const_recs)
        b_max = max(int(tclient.models.count_tokens(model=DEFAULT_V2_MODEL, contents=r["content"]).total_tokens) for r in bns_recs)
        if c_max > 2048 or b_max > 2048:
            raise RuntimeError(f"Selected canary chunk exceeds 2048 token limit (const_max={c_max}, bns_max={b_max}).")
        token_stats = {"checked": True, "const_max_tokens": c_max, "bns_max_tokens": b_max, "all_within_2048": True}
    report["token_validation"] = token_stats

    embedder = GoogleGenerativeAIEmbeddings(model=DEFAULT_V2_MODEL, google_api_key=api_key)

    const_prov = V2EmbeddingProvenance()
    const_adapter = ChromaV2ClientAdapter(host=args.host, port=args.port, expected_provenance=const_prov)
    const_col = _get_or_create_col(const_adapter, DEFAULT_V2_COLLECTION, const_prov.to_collection_metadata())
    const_before = int(const_col.count())
    const_rem, const_skipped = _filter_unpersisted(const_col, const_recs)
    const_emb_metrics: dict[str, Any] = {"embedding_requests": 0, "chunks_embedded": 0, "retries": 0, "failures": 0, "elapsed_seconds": 0.0}
    if const_rem:
        c_vecs, const_emb_metrics = _embed_with_metrics(embedder, const_rem)
        const_col.add(
            ids=[r["id"] for r in const_rem],
            documents=[r["content"] for r in const_rem],
            metadatas=[dict(r["metadata"]) for r in const_rem],
            embeddings=c_vecs,
        )
    const_after = int(const_col.count())

    bns_prov = build_bns_v2_provenance()
    bns_adapter = BnsChromaV2ClientAdapter(host=args.host, port=args.port, expected_provenance=bns_prov)
    bns_col = _get_or_create_col(bns_adapter, DEFAULT_BNS_V2_COLLECTION, bns_prov.to_collection_metadata())
    bns_before = int(bns_col.count())
    bns_rem, bns_skipped = _filter_unpersisted(bns_col, bns_recs)
    bns_emb_metrics: dict[str, Any] = {"embedding_requests": 0, "chunks_embedded": 0, "retries": 0, "failures": 0, "elapsed_seconds": 0.0}
    if bns_rem:
        b_vecs, bns_emb_metrics = _embed_with_metrics(embedder, bns_rem)
        bns_col.add(
            ids=[r["id"] for r in bns_rem],
            documents=[r["content"] for r in bns_rem],
            metadatas=[dict(r["metadata"]) for r in bns_rem],
            embeddings=b_vecs,
        )
    bns_after = int(bns_col.count())

    # Cross-collection isolation verification.
    c_all_ids = set((const_col.get(include=[]) or {}).get("ids") or [])
    b_all_ids = set((bns_col.get(include=[]) or {}).get("ids") or [])
    c_contam = sum(1 for i in c_all_ids if i.startswith("bns_v1_"))
    b_contam = sum(1 for i in b_all_ids if i.startswith("const_v2_"))
    assert c_contam == 0 and b_contam == 0

    report["indexing"] = {
        "constitution": {
            "count_before": const_before,
            "skipped_existing": const_skipped,
            "newly_indexed": len(const_rem),
            "count_after": const_after,
            "metrics": const_emb_metrics,
        },
        "bns": {
            "count_before": bns_before,
            "skipped_existing": bns_skipped,
            "newly_indexed": len(bns_rem),
            "count_after": bns_after,
            "metrics": bns_emb_metrics,
        },
        "cross_collection_contamination": {"bns_in_const": c_contam, "const_in_bns": b_contam},
    }

    # Verify retriever reads & IPC abstention without modifying production routing.
    const_ret = ChromaV2VectorRetrieverAdapter(chroma_adapter=const_adapter, enabled=True)
    bns_ret = BnsDenseVectorRetrieverAdapter(chroma_adapter=bns_adapter, query_embedder=embedder, enabled=True)
    ipc_hits, _ = bns_ret.search("Section 302 IPC punishment", law_framework="ipc")
    assert ipc_hits == []
    report["ipc_abstention_ok"] = True

    if args.output_json:
        args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "OK",
        "const_after": const_after,
        "const_newly_indexed": len(const_rem),
        "const_skipped": const_skipped,
        "bns_after": bns_after,
        "bns_newly_indexed": len(bns_rem),
        "bns_skipped": bns_skipped,
        "total_requests": const_emb_metrics["embedding_requests"] + bns_emb_metrics["embedding_requests"],
        "total_embedded": const_emb_metrics["chunks_embedded"] + bns_emb_metrics["chunks_embedded"],
        "total_retries": const_emb_metrics["retries"] + bns_emb_metrics["retries"],
        "cross_contamination": c_contam + b_contam,
        "token_validation": token_stats,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
