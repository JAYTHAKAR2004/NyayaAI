"""Deterministic relevance attribution and leak checks for v1 and v2 chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

RUNNING_HEADER_TEXT = "THE CONSTITUTION OF INDIA"
RAW_FOOTNOTE_DUMP_RE = re.compile(
    r"(?m)^\s*(?:\d{1,2}\.|[\*†]+)\s+(?:Subs|Ins|Omitted|Rep|Repealed)\.\s+by\b"
)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def detect_running_header_leak(content: str) -> bool:
    """Return True if raw page running headers appear inside chunk content."""
    return RUNNING_HEADER_TEXT in (content or "")


def detect_raw_footnote_leak(content: str) -> bool:
    """Return True if raw bottom-of-page footnote dumps leaked into chunk content."""
    return bool(RAW_FOOTNOTE_DUMP_RE.search(content or ""))


@dataclass
class EvalQuery:
    """Validated ground-truth query definition for v1 vs. v2 retrieval comparison."""

    query_id: str
    query: str
    slice: str  # "overlap_pp32_224" | "v2_only_pp225_402"
    category: str
    expected_unit_type: str  # "article" | "preamble" | "schedule_section" | "appendix_section" | "mixed"
    expected_articles: list[str] = field(default_factory=list)
    expected_schedules: list[str] = field(default_factory=list)
    expected_schedule_sections: list[str] = field(default_factory=list)
    expected_appendices: list[str] = field(default_factory=list)
    expected_pdf_pages: list[int] = field(default_factory=list)
    required_text_anchors: list[str] = field(default_factory=list)
    target_anchors: dict[str, list[str]] = field(default_factory=dict)
    expected_provision_status: str = "active"
    allow_synthetic: bool = False
    is_synthetic_query: bool = False
    verified_source_excerpt: str = ""
    # Slice C only: source-level Part omission notices (e.g. "VII") and synthetic Article records
    expected_part_omission_notices: list[str] = field(default_factory=list)
    expected_synthetic_articles: list[str] = field(default_factory=list)
    verified_part_notice_excerpt: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalQuery:
        return cls(
            query_id=str(data["query_id"]),
            query=str(data["query"]),
            slice=str(data["slice"]),
            category=str(data["category"]),
            expected_unit_type=str(data["expected_unit_type"]),
            expected_articles=[str(x) for x in data.get("expected_articles", [])],
            expected_schedules=[str(x) for x in data.get("expected_schedules", [])],
            expected_schedule_sections=[str(x) for x in data.get("expected_schedule_sections", [])],
            expected_appendices=[str(x) for x in data.get("expected_appendices", [])],
            expected_pdf_pages=[int(x) for x in data.get("expected_pdf_pages", [])],
            required_text_anchors=[str(x) for x in data.get("required_text_anchors", [])],
            target_anchors={
                str(k): [str(a) for a in v]
                for k, v in (data.get("target_anchors") or {}).items()
            },
            expected_provision_status=str(data.get("expected_provision_status", "active")),
            allow_synthetic=bool(data.get("allow_synthetic", False)),
            is_synthetic_query=bool(data.get("is_synthetic_query", False)),
            verified_source_excerpt=str(data.get("verified_source_excerpt", "")),
            expected_part_omission_notices=[
                str(x) for x in data.get("expected_part_omission_notices", [])
            ],
            expected_synthetic_articles=[
                str(x) for x in data.get("expected_synthetic_articles", [])
            ],
            verified_part_notice_excerpt=str(data.get("verified_part_notice_excerpt", "")),
        )


def expected_target_ids(query: EvalQuery) -> set[str]:
    """Return canonical target identifiers required by an evaluation query."""
    targets: set[str] = set()
    for art in query.expected_articles:
        targets.add(f"article:{art}")
    for sch in query.expected_schedules:
        targets.add(f"schedule:{sch}")
    for app in query.expected_appendices:
        targets.add(f"appendix:{app}")
    for part in query.expected_part_omission_notices:
        targets.add(f"part_omission_notice:{part}")
    for syn in query.expected_synthetic_articles:
        targets.add(f"synthetic_article:{syn}")
    if query.expected_unit_type == "preamble" and not targets:
        targets.add("preamble")
    return targets


@dataclass
class ChunkEvaluation:
    """Relevance and noise attribution result for one retrieved chunk."""

    chunk_id: str
    rank: int
    is_relevant: bool
    matched_targets: set[str]
    is_front_matter_leak: bool
    is_running_header_leak: bool
    is_raw_footnote_leak: bool
    is_synthetic: bool
    pdf_pages: list[int]
    attribution_reason: str


def evaluate_v2_chunk(hit: dict[str, Any], query: EvalQuery) -> ChunkEvaluation:
    """Evaluate a retrieved Chunker v2 hit using structured metadata & synthetic rules."""
    meta = hit.get("metadata") or {}
    content = str(hit.get("content", ""))
    rank = int(hit.get("rank", 0))
    chunk_id = str(hit.get("id") or meta.get("chunk_id") or "")
    is_synth = bool(meta.get("is_synthetic", False))

    start_p = int(meta.get("pdf_start_page") or 0)
    end_p = int(meta.get("pdf_end_page") or start_p)
    pdf_pages = list(range(start_p, end_p + 1)) if start_p > 0 and end_p >= start_p else []

    front_leak = any(1 <= p <= 31 for p in pdf_pages)
    header_leak = detect_running_header_leak(content)
    footnote_leak = detect_raw_footnote_leak(content)

    if is_synth and not query.allow_synthetic:
        return ChunkEvaluation(
            chunk_id=chunk_id,
            rank=rank,
            is_relevant=False,
            matched_targets=set(),
            is_front_matter_leak=front_leak,
            is_running_header_leak=header_leak,
            is_raw_footnote_leak=footnote_leak,
            is_synthetic=True,
            pdf_pages=pdf_pages,
            attribution_reason="synthetic_disallowed_for_query",
        )

    unit_type = str(meta.get("unit_type", ""))
    matched: set[str] = set()

    art = str(meta.get("article_number") or "").strip()
    # Real Article provisions only; synthetic records never satisfy an Article target.
    if art and art in query.expected_articles and unit_type == "article":
        matched.add(f"article:{art}")

    # Exact synthetic explanatory record (requires allow_synthetic, enforced above).
    if (
        is_synth
        and unit_type == "synthetic_explanatory_record"
        and art in query.expected_synthetic_articles
    ):
        matched.add(f"synthetic_article:{art}")

    # Source-level Part omission notice: non-synthetic chunk on the expected page with anchors.
    if (
        query.expected_part_omission_notices
        and not is_synth
        and any(p in query.expected_pdf_pages for p in pdf_pages)
        and query.required_text_anchors
        and all(
            _normalize_text(a) in _normalize_text(content)
            for a in query.required_text_anchors
        )
    ):
        for part in query.expected_part_omission_notices:
            matched.add(f"part_omission_notice:{part}")

    sch = str(meta.get("schedule_number") or "").strip()
    if sch and sch in query.expected_schedules and unit_type == "schedule_section":
        if query.expected_schedule_sections:
            sec = str(meta.get("schedule_section") or "").strip()
            if sec in query.expected_schedule_sections:
                matched.add(f"schedule:{sch}")
        else:
            matched.add(f"schedule:{sch}")

    app = str(meta.get("appendix_number") or "").strip()
    if app and app in query.expected_appendices and unit_type == "appendix_section":
        matched.add(f"appendix:{app}")

    if query.expected_unit_type == "preamble" and unit_type == "preamble":
        matched.add("preamble")

    reason = (
        f"v2_metadata_match:{','.join(sorted(matched))}"
        if matched
        else "v2_metadata_non_matching"
    )
    return ChunkEvaluation(
        chunk_id=chunk_id,
        rank=rank,
        is_relevant=bool(matched),
        matched_targets=matched,
        is_front_matter_leak=front_leak,
        is_running_header_leak=header_leak,
        is_raw_footnote_leak=footnote_leak,
        is_synthetic=is_synth,
        pdf_pages=pdf_pages,
        attribution_reason=reason,
    )


def evaluate_v1_chunk(hit: dict[str, Any], query: EvalQuery) -> ChunkEvaluation:
    """Evaluate a retrieved v1 chunk fairly using non-TOC page range + text anchors."""
    meta = hit.get("metadata") or {}
    content = str(hit.get("content", ""))
    rank = int(hit.get("rank", 0))
    chunk_id = str(hit.get("id") or meta.get("chunk_id") or "")

    page_num = int(meta.get("page_number") or 0)
    pdf_pages = [page_num] if page_num > 0 else []
    front_leak = 1 <= page_num <= 31
    header_leak = detect_running_header_leak(content)
    footnote_leak = detect_raw_footnote_leak(content)

    if front_leak:
        return ChunkEvaluation(
            chunk_id=chunk_id,
            rank=rank,
            is_relevant=False,
            matched_targets=set(),
            is_front_matter_leak=True,
            is_running_header_leak=header_leak,
            is_raw_footnote_leak=footnote_leak,
            is_synthetic=False,
            pdf_pages=pdf_pages,
            attribution_reason=f"front_matter_toc_page_{page_num}",
        )

    if page_num not in query.expected_pdf_pages:
        return ChunkEvaluation(
            chunk_id=chunk_id,
            rank=rank,
            is_relevant=False,
            matched_targets=set(),
            is_front_matter_leak=False,
            is_running_header_leak=header_leak,
            is_raw_footnote_leak=footnote_leak,
            is_synthetic=False,
            pdf_pages=pdf_pages,
            attribution_reason=f"page_{page_num}_outside_expected_{query.expected_pdf_pages}",
        )

    norm_content = _normalize_text(content)
    targets = expected_target_ids(query)
    matched: set[str] = set()

    if query.target_anchors:
        for t_id in targets:
            t_anchors = query.target_anchors.get(t_id, [])
            if any(_normalize_text(a) in norm_content for a in t_anchors):
                matched.add(t_id)

    if not matched:
        anchors = query.required_text_anchors
        if anchors and any(_normalize_text(a) in norm_content for a in anchors):
            if len(targets) == 1:
                matched = set(targets)
            else:
                # Multiple expected targets without per-target anchors: match any anchor hit
                matched = {next(iter(sorted(targets)))}

    # Source-level Part omission notices require ALL anchors (page + full notice text), so a
    # neighbouring provision that merely shares one phrase is never credited.
    if (
        matched
        and query.expected_part_omission_notices
        and not all(_normalize_text(a) in norm_content for a in query.required_text_anchors)
    ):
        matched = set()

    reason = (
        f"v1_page_and_anchor_match:{page_num}"
        if matched
        else f"v1_same_page_{page_num}_missing_target_anchor"
    )
    return ChunkEvaluation(
        chunk_id=chunk_id,
        rank=rank,
        is_relevant=bool(matched),
        matched_targets=matched,
        is_front_matter_leak=False,
        is_running_header_leak=header_leak,
        is_raw_footnote_leak=footnote_leak,
        is_synthetic=False,
        pdf_pages=pdf_pages,
        attribution_reason=reason,
    )



def derive_slice_c_tracks(query: EvalQuery) -> tuple[EvalQuery, EvalQuery]:
    '''Split a Slice C query into two independent, non-combinable evaluation tracks.

    Returns (part_omission_notice_query, synthetic_article_record_query).
    The notice track is source-level only (synthetic records never qualify and no Article
    target exists, so no Exact Article Hit can be awarded). The synthetic track targets the
    explanatory record itself and is evaluated on v2 only (v1 has no such record).
    '''
    notice_q = replace(
        query,
        expected_articles=[],
        expected_synthetic_articles=[],
        allow_synthetic=False,
    )
    synthetic_q = replace(
        query,
        expected_articles=[],
        expected_part_omission_notices=[],
        expected_pdf_pages=[],
        required_text_anchors=[],
        allow_synthetic=True,
    )
    return notice_q, synthetic_q

