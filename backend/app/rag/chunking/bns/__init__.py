"""Dedicated offline extraction, section parsing, and chunking for BNS 2023."""

from app.rag.chunking.bns.bns_chunker import chunk_bns_sections
from app.rag.chunking.bns.models import (
    BNS_ACT_NAME,
    BNS_ACT_NUMBER,
    BNS_DOCUMENT_ID,
    BNS_DOCUMENT_TYPE,
    BNS_EXTRACTION_METHOD,
    BNS_GAZETTE_IDENTIFIER,
    BNS_SOURCE_FILE,
    BNS_SOURCE_VERSION,
    BNS_YEAR,
    BnsChunkRecord,
    BnsExtractionWarning,
    BnsSectionRecord,
    ExtractedBnsPage,
    PositionedLine,
    compute_bytes_sha256,
    compute_file_sha256,
    verify_source_pdf_hash,
)
from app.rag.chunking.bns.pdf_extractor import (
    extract_bns_pdf_pages,
    normalize_chapter_heading_text,
)
from app.rag.chunking.bns.section_parser import parse_bns_sections
from app.rag.chunking.bns.validator import serialize_jsonl_bytes, validate_bns_corpus

__all__ = [
    "BNS_ACT_NAME",
    "BNS_ACT_NUMBER",
    "BNS_DOCUMENT_ID",
    "BNS_DOCUMENT_TYPE",
    "BNS_EXTRACTION_METHOD",
    "BNS_GAZETTE_IDENTIFIER",
    "BNS_SOURCE_FILE",
    "BNS_SOURCE_VERSION",
    "BNS_YEAR",
    "BnsChunkRecord",
    "BnsExtractionWarning",
    "BnsSectionRecord",
    "ExtractedBnsPage",
    "PositionedLine",
    "chunk_bns_sections",
    "compute_bytes_sha256",
    "compute_file_sha256",
    "extract_bns_pdf_pages",
    "normalize_chapter_heading_text",
    "parse_bns_sections",
    "serialize_jsonl_bytes",
    "validate_bns_corpus",
    "verify_source_pdf_hash",
]
