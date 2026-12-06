"""Data models, provenance contracts, and deterministic ID utilities for Chunker v2."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

RECONSTRUCTION_VERSION = "v2.0"
DEFAULT_CORPUS_VERSION = "constitution_2026_pocket_6th_ed"
DEFAULT_SOURCE_PDF = "constitution.pdf"

ProvisionStatus = Literal["active", "omitted", "repealed"]
EditorialOrigin = Literal["original", "inserted", "substituted"]
BoundaryStatus = Literal["verified_exact", "uncertain_boundary", "overlapping_boundary"]
FootnoteResolution = Literal["resolved_same_page", "ambiguous_unattached", "unresolved"]
NodeType = Literal["clause", "sub_clause", "sub_sub_clause", "proviso", "explanation"]


def make_chunk_id(
    corpus_version: str,
    region_code: str,
    unit_type: str,
    unit_id: str,
    clause_scope: str,
    chunk_index: int,
    content: str,
) -> str:
    """Generate a deterministic, content-verified chunk ID prefixed with `const_v2_`."""
    normalized = " ".join(content.split())
    payload = (
        f"{RECONSTRUCTION_VERSION}|{corpus_version}|{region_code}|"
        f"{unit_type}|{unit_id}|{clause_scope}|{chunk_index}|{normalized}"
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
    return f"const_v2_{digest}"


def compute_source_hash(text: str) -> str:
    """Return a short deterministic SHA-256 hash of reconstructed source text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


@dataclass
class SourceSpan:
    """Maps a slice of reconstructed text back to its cleaned PDF page offsets."""

    pdf_page_number: int
    printed_page_number: str | None
    char_start: int
    char_end: int
    source_char_start: int
    source_char_end: int


@dataclass
class AmendmentNote:
    """Page-local amendment footnote or unresolved inline marker reference."""

    pdf_page_number: int
    marker: str
    text: str
    source_offset: int
    resolution_status: FootnoteResolution
    note: str = ""


@dataclass
class ClauseNode:
    """Hierarchical node inside an Article or Schedule paragraph."""

    clause_id: str
    path: str
    level: int
    node_type: NodeType
    text: str
    start_offset: int
    end_offset: int
    ambiguous_marker: bool = False
    ambiguity_reason: str = ""
    children: list[ClauseNode] = field(default_factory=list)


@dataclass
class ReconstructedArticle:
    """Complete multi-page Article reconstructed from cleaned body pages."""

    article_number: str
    base_number: int
    suffix: str
    title: str
    part_number: str
    part_title: str
    chapter_number: str | None
    chapter_title: str | None
    topic_subheading: str | None
    body_text: str
    source_spans: list[SourceSpan]
    pdf_pages: list[int]
    printed_pages: list[str]
    clauses: list[ClauseNode]
    ambiguous_clauses: list[dict[str, Any]]
    amendments: list[AmendmentNote]
    unresolved_footnotes: list[AmendmentNote]
    provision_status: ProvisionStatus
    editorial_origin: EditorialOrigin
    is_active: bool
    is_omitted: bool
    is_repealed: bool
    is_inserted: bool
    is_substituted: bool
    omission_evidence: str
    manual_review_status: str
    boundary_validation_status: BoundaryStatus
    boundary_notes: list[str]
    source_text_hash: str


@dataclass
class LegalChunkV2:
    """Final chunk artifact compatible with both JSONL and scalar ChromaDB metadata."""

    id: str
    content: str
    metadata: dict[str, str | int | float | bool]
    source_spans: list[SourceSpan] = field(default_factory=list)
    clause_paths: list[str] = field(default_factory=list)
    amendments: list[AmendmentNote] = field(default_factory=list)

    def to_vector_dict(self) -> dict[str, Any]:
        """Return a ChromaDB-compatible payload with strictly scalar metadata."""
        for key, value in self.metadata.items():
            if isinstance(value, bool):
                continue
            if not isinstance(value, (str, int, float)):
                raise TypeError(
                    f"Metadata key '{key}' has non-scalar type {type(value).__name__} "
                    f"in chunk {self.id}"
                )
        return {
            "id": self.id,
            "content": self.content,
            "metadata": dict(self.metadata),
        }

    def to_jsonl_dict(self) -> dict[str, Any]:
        """Return full structured JSONL payload including spans, clauses, and footnotes."""
        return {
            "id": self.id,
            "content": self.content,
            "metadata": dict(self.metadata),
            "source_spans": [asdict(s) for s in self.source_spans],
            "clause_paths": list(self.clause_paths),
            "amendments": [asdict(a) for a in self.amendments],
        }


@dataclass
class ChunkingReport:
    """Audit metrics and validation report for Chunker v2 output."""

    reconstruction_version: str
    corpus_version: str
    source_pdf: str
    total_chunks: int
    source_derived_chunks: int
    synthetic_records_count: int
    chunks_by_region: dict[str, int]
    chunks_by_unit_type: dict[str, int]
    article_coverage: dict[str, Any]
    multi_page_articles_reconstructed: int
    schedule_coverage: list[dict[str, Any]]
    appendix_coverage: list[dict[str, Any]]
    uncertain_or_overlapping_boundaries: list[dict[str, Any]]
    unresolved_or_ambiguous_footnotes: list[dict[str, Any]]
    ambiguous_clause_markers: list[dict[str, Any]]
    chunk_size_distribution: dict[str, Any]
    deterministic_id_verified: bool
    contamination_checks: dict[str, int]
    metadata_scalar_valid: bool
    zero_text_loss_validation: dict[str, Any] = field(default_factory=dict)

