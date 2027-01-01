"""Authenticated Source Explorer & Citation Detail APIs (M2-13).

Exposes read-only provenance, legal status, paginated provisions, and verified
citation details strictly from registered public legal corpora (zero filesystem
traversal, zero fabricated metadata, zero private user storage access).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user
from app.api.v1.endpoints.retrieval import get_hybrid_rag_engine
from app.models.user import User
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine
from scripts.validate_corpus_governance import build_governance_source_registry

router = APIRouter(tags=["Source Explorer"])


def _get_registry_map() -> dict[str, dict[str, object]]:
    return {rec["source_id"]: dict(rec) for rec in build_governance_source_registry()}


@router.get("/sources")
def list_sources(
    _current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    """List registered legal sources with honest provenance & review status."""
    items = list(_get_registry_map().values())
    return {"sources": items, "total": len(items)}


@router.get("/sources/{source_id}")
def get_source_detail(
    source_id: str,
    _current_user: User = Depends(get_current_user),
) -> dict[str, object]:
    """Return full provenance, checksum, legal status, and review metadata for one source."""
    rec = _get_registry_map().get(source_id.strip())
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legal source not found.",
        )
    return rec


@router.get("/sources/{source_id}/provisions")
def list_source_provisions(
    source_id: str,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _current_user: User = Depends(get_current_user),
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> dict[str, object]:
    """Paginated read-only provision browser for a loaded legal source."""
    sid = source_id.strip()
    needle = (q or "").strip().lower()

    if sid == "constitution_of_india_v2":
        const_ret = engine._const
        if const_ret is None:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Constitution corpus unavailable.")
        items: list[dict[str, object]] = []
        for c in const_ret.chunks:
            meta = c.get("metadata") or {}
            text = str(c.get("content") or "")
            art = str(meta.get("article_number") or "")
            title = str(meta.get("article_title") or meta.get("topic_subheading") or "")
            if needle and needle not in art.lower() and needle not in title.lower() and needle not in text.lower():
                continue
            items.append({
                "chunk_id": str(c.get("id") or ""),
                "source_id": sid,
                "corpus": "constitution",
                "provision_type": "article",
                "provision_number": art or str(meta.get("unit_type") or "unit"),
                "title": title or (f"Article {art}" if art else "Constitutional Provision"),
                "part": meta.get("part_number"),
                "chapter": meta.get("chapter_number"),
                "effective_from": "1950-01-26",
                "legal_status": "in_force",
                "is_synthetic": bool(meta.get("is_synthetic", False)),
                "excerpt": text[:400],
            })
        total = len(items)
        return {"source_id": sid, "total": total, "limit": limit, "offset": offset, "items": items[offset:offset + limit]}

    if sid == "bns_2023":
        bns_ret = engine._bns
        if bns_ret is None:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="BNS corpus unavailable.")
        items = []
        for c in bns_ret.chunks:
            sec = str(c.get("section_number") or "")
            title = str(c.get("section_title") or "")
            text = str(c.get("content") or "")
            if needle and needle not in sec.lower() and needle not in title.lower() and needle not in text.lower():
                continue
            sec_detail = bns_ret.get_section_detail(sec) if sec else None
            c_status = sec_detail.commencement_status if sec_detail is not None else "status_unverified"
            items.append({
                "chunk_id": str(c.get("chunk_id") or ""),
                "source_id": sid,
                "corpus": "bns",
                "provision_type": "section",
                "provision_number": sec,
                "title": title or f"Section {sec}",
                "part": None,
                "chapter": c.get("chapter_number"),
                "effective_from": "2024-07-01",
                "legal_status": c_status,
                "source_sha256": c.get("source_sha256"),
                "excerpt": text[:400],
            })
        total = len(items)
        return {"source_id": sid, "total": total, "limit": limit, "offset": offset, "items": items[offset:offset + limit]}

    if sid in _get_registry_map():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Provisions are not yet available for this source (missing or deferred corpus).",
        )
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legal source not found.")


@router.get("/citations/{citation_id}")
def get_citation_detail(
    citation_id: str,
    _current_user: User = Depends(get_current_user),
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> dict[str, object]:
    """Return verified citation text & provenance strictly from loaded public corpora."""
    cid = citation_id.strip()
    reg = _get_registry_map()

    const_ret = engine._const
    if const_ret is not None and cid in getattr(const_ret, "_chunks_by_id", {}):
        c = const_ret._chunks_by_id[cid]
        meta = c.get("metadata") or {}
        src_rec = reg["constitution_of_india_v2"]
        return {
            "citation_id": cid,
            "source_id": "constitution_of_india_v2",
            "source_name": src_rec["source_name"],
            "corpus": "constitution",
            "provision_type": "article",
            "provision_number": str(meta.get("article_number") or ""),
            "title": meta.get("article_title") or meta.get("topic_subheading"),
            "part": meta.get("part_number"),
            "effective_from": "1950-01-26",
            "legal_status": "in_force",
            "provenance_status": src_rec["provenance_status"],
            "legal_review_status": src_rec["legal_review_status"],
            "source_sha256": src_rec["sha256_checksum"],
            "official_source_url": src_rec["official_source_url"],
            "is_synthetic": bool(meta.get("is_synthetic", False)),
            "verbatim_text": str(c.get("content") or ""),
        }

    bns_ret = engine._bns
    if bns_ret is not None:
        c = next((row for row in bns_ret.chunks if str(row.get("chunk_id") or "") == cid), None)
        if c is not None:
            sec = str(c.get("section_number") or "")
            sec_detail = bns_ret.get_section_detail(sec) if sec else None
            c_status = sec_detail.commencement_status if sec_detail is not None else "status_unverified"
            src_rec = reg["bns_2023"]
            return {
                "citation_id": cid,
                "source_id": "bns_2023",
                "source_name": src_rec["source_name"],
                "corpus": "bns",
                "provision_type": "section",
                "provision_number": sec,
                "title": c.get("section_title"),
                "chapter": c.get("chapter_number"),
                "effective_from": "2024-07-01",
                "legal_status": c_status,
                "provenance_status": src_rec["provenance_status"],
                "legal_review_status": src_rec["legal_review_status"],
                "source_sha256": c.get("source_sha256"),
                "official_source_url": src_rec["official_source_url"],
                "is_synthetic": False,
                "verbatim_text": str(c.get("content") or ""),
            }

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Verified citation not found in loaded legal corpora.",
    )
