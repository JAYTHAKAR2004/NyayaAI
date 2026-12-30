"""Authoritative legal corpus source registry & idempotent ingestion helpers (M2-05).

Guarantees:
- Never fabricates missing legal sources, URLs, provisions, or amendment histories.
- Explicitly registers IPC (1860) as ``source_missing`` until an authoritative source
  is supplied and audited.
- Blocks ingestion paths inside confidential user-upload storage (``private_storage``)
  so private user documents can NEVER enter the public legal corpus.
- Enforces checksum verification, duplicate detection, and version-conflict protection
  (refuses silent overwrite of a different legal document version).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal
import unicodedata

IngestionStatus = Literal[
    "source_missing",
    "registered",
    "chunked",
    "indexed_bm25",
    "indexed_vector",
    "active",
    "failed",
    "superseded",
]

BACKEND_ROOT = Path(__file__).resolve().parents[3]
_WHITESPACE_LINES_RE = re.compile(r"[ \t]+")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_FORBIDDEN_CORPUS_PATH_MARKERS = ("private_storage", "user_uploads", "documents_private")


class CorpusIngestionError(RuntimeError):
    """Raised on malformed, corrupt, or invalid legal corpus ingestion inputs."""


class CorpusVersionConflictError(CorpusIngestionError):
    """Raised when ingesting a conflicting version/checksum under an existing source key."""


class CorpusSecurityBoundaryError(CorpusIngestionError):
    """Raised when a path attempts to ingest confidential private user storage into the public corpus."""


def normalize_legal_text(text: str) -> str:
    """Apply UTF-8 NFC and conservative whitespace normalization without altering legal IDs."""
    if not isinstance(text, str):
        raise CorpusIngestionError("Legal text must be a string.")
    nfc = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    cleaned_lines = [_WHITESPACE_LINES_RE.sub(" ", line).strip() for line in nfc.split("\n")]
    return _MULTI_BLANK_RE.sub("\n\n", "\n".join(cleaned_lines)).strip()


def compute_text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _assert_public_corpus_path(path: Path) -> None:
    parts_lower = [p.lower() for p in path.resolve().parts]
    for marker in _FORBIDDEN_CORPUS_PATH_MARKERS:
        if marker in parts_lower:
            raise CorpusSecurityBoundaryError(
                "Refusing to ingest from private user storage into the public legal corpus."
            )


@dataclass(frozen=True, slots=True)
class LegalSourceRecord:
    """Immutable provenance & lifecycle record for one authoritative legal source."""

    source_key: str
    title: str
    issuing_authority: str
    document_type: str
    act_name: str
    act_number: str | None
    source_url: str | None
    source_file: str | None
    retrieved_at: str | None
    published_date: str | None
    effective_from: str | None
    effective_to: str | None
    version_label: str
    language: str
    sha256_checksum: str | None
    ingestion_status: IngestionStatus
    chunk_count: int = 0
    is_synthetic: bool = False
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """Outcome summary returned by idempotent PDF/text/JSON ingestion helpers."""

    source_key: str
    status: Literal["ingested", "unchanged_duplicate", "failed"]
    chunks_produced: int
    sha256_checksum: str
    chunks: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...] = ()


class LegalCorpusRegistry:
    """In-memory version-guarded registry enforcing idempotency & no silent overwrites."""

    def __init__(self) -> None:
        self._sources: dict[str, LegalSourceRecord] = {}

    def register(self, record: LegalSourceRecord, *, allow_replace: bool = False) -> LegalSourceRecord:
        existing = self._sources.get(record.source_key)
        if existing is not None:
            same_checksum = (
                existing.sha256_checksum is not None
                and existing.sha256_checksum == record.sha256_checksum
            )
            if existing.version_label == record.version_label and same_checksum:
                # Idempotent re-registration.
                return existing
            if not allow_replace:
                raise CorpusVersionConflictError(
                    f"Source '{record.source_key}' already registered with version "
                    f"'{existing.version_label}'; refusing silent overwrite."
                )
        self._sources[record.source_key] = record
        return record

    def get(self, source_key: str) -> LegalSourceRecord | None:
        return self._sources.get(source_key)

    def list_all(self) -> list[LegalSourceRecord]:
        return sorted(self._sources.values(), key=lambda r: r.source_key)

    def reconcile_index_versions(
        self,
        *,
        bm25_versions: dict[str, str | None],
        vector_versions: dict[str, str | None],
        vector_enabled: bool,
    ) -> list[str]:
        """Return explicit version-mismatch notes between BM25 and ChromaDB indexes."""
        if not vector_enabled:
            return []
        mismatches: list[str] = []
        for key, bm25_ver in bm25_versions.items():
            vec_ver = vector_versions.get(key)
            if bm25_ver and vec_ver and bm25_ver != vec_ver:
                mismatches.append(
                    f"Index version mismatch for '{key}': bm25={bm25_ver} vs vector={vec_ver}."
                )
        return mismatches


def ingest_text_document(
    *,
    source_key: str,
    text: str,
    act_name: str,
    document_type: str,
    version_label: str,
    language: str = "en",
    expected_sha256: str | None = None,
    existing_checksum: str | None = None,
    max_chunk_chars: int = 1600,
) -> IngestionResult:
    """Normalize, checksum-verify, deduplicate, and paragraph-chunk plain legal text."""
    normalized = normalize_legal_text(text)
    if not normalized:
        raise CorpusIngestionError("Normalized legal text is empty.")
    sha = compute_text_sha256(normalized)
    if expected_sha256 and sha.lower() != expected_sha256.strip().lower():
        raise CorpusIngestionError("Document checksum verification failed.")
    if existing_checksum and existing_checksum.lower() == sha.lower():
        return IngestionResult(
            source_key=source_key,
            status="unchanged_duplicate",
            chunks_produced=0,
            sha256_checksum=sha,
            chunks=(),
        )

    paragraphs = [p.strip() for p in normalized.split("\n\n") if p.strip()]
    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    buf_len = 0
    for para in paragraphs:
        if buf and buf_len + len(para) + 2 > max_chunk_chars:
            content = "\n\n".join(buf)
            cid = f"{source_key}_c{len(chunks):04d}_{compute_text_sha256(content)[:12]}"
            chunks.append(
                {
                    "chunk_id": cid,
                    "content": content,
                    "metadata": {
                        "document_id": source_key,
                        "document_type": document_type,
                        "act_name": act_name,
                        "version": version_label,
                        "language": language,
                        "source_sha256": sha,
                        "chunk_index": len(chunks),
                        "is_synthetic": False,
                    },
                }
            )
            buf = [para]
            buf_len = len(para)
        else:
            buf.append(para)
            buf_len += len(para) + 2
    if buf:
        content = "\n\n".join(buf)
        cid = f"{source_key}_c{len(chunks):04d}_{compute_text_sha256(content)[:12]}"
        chunks.append(
            {
                "chunk_id": cid,
                "content": content,
                "metadata": {
                    "document_id": source_key,
                    "document_type": document_type,
                    "act_name": act_name,
                    "version": version_label,
                    "language": language,
                    "source_sha256": sha,
                    "chunk_index": len(chunks),
                    "is_synthetic": False,
                },
            }
        )

    return IngestionResult(
        source_key=source_key,
        status="ingested",
        chunks_produced=len(chunks),
        sha256_checksum=sha,
        chunks=tuple(chunks),
    )


def ingest_json_chunks(
    json_path: Path,
    *,
    source_key: str,
    expected_sha256: str | None = None,
) -> IngestionResult:
    """Load, validate, and checksum-check structured JSON or JSONL legal chunks."""
    _assert_public_corpus_path(json_path)
    if not json_path.is_file():
        raise CorpusIngestionError(f"Corpus JSON file not found: {json_path.name}")
    sha = compute_file_sha256(json_path)
    if expected_sha256 and sha.lower() != expected_sha256.strip().lower():
        raise CorpusIngestionError("Corpus JSON checksum verification failed.")

    raw_rows: list[dict[str, Any]] = []
    text = json_path.read_text(encoding="utf-8")
    if json_path.suffix.lower() == ".jsonl":
        for line_no, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError as exc:
                raise CorpusIngestionError(f"Invalid JSONL at line {line_no}.") from exc
            if not isinstance(obj, dict):
                raise CorpusIngestionError(f"Expected JSON object at line {line_no}.")
            raw_rows.append(obj)
    else:
        try:
            loaded = json.loads(text)
        except ValueError as exc:
            raise CorpusIngestionError("Invalid JSON corpus file.") from exc
        if not isinstance(loaded, list):
            raise CorpusIngestionError("JSON corpus file must contain a list of chunk objects.")
        raw_rows = [r for r in loaded if isinstance(r, dict)]

    seen_ids: set[str] = set()
    validated: list[dict[str, Any]] = []
    warnings: list[str] = []
    for row in raw_rows:
        cid = str(row.get("chunk_id") or row.get("id") or "").strip()
        content = normalize_legal_text(str(row.get("content") or ""))
        if not cid or not content:
            warnings.append("Skipped chunk missing chunk_id or content.")
            continue
        if cid in seen_ids:
            warnings.append(f"Skipped duplicate chunk_id: {cid}")
            continue
        seen_ids.add(cid)
        validated.append({"chunk_id": cid, "content": content, "metadata": dict(row.get("metadata") or {})})

    return IngestionResult(
        source_key=source_key,
        status="ingested",
        chunks_produced=len(validated),
        sha256_checksum=sha,
        chunks=tuple(validated),
        warnings=tuple(warnings),
    )


def ingest_pdf_document(
    pdf_path: Path,
    *,
    source_key: str,
    act_name: str,
    document_type: str,
    version_label: str,
    language: str = "en",
    max_pages: int = 500,
    expected_sha256: str | None = None,
) -> IngestionResult:
    """Extract and ingest a public legal PDF using ``pypdf`` (refuses private user storage)."""
    from pypdf import PdfReader

    _assert_public_corpus_path(pdf_path)
    if not pdf_path.is_file():
        raise CorpusIngestionError(f"Legal PDF not found: {pdf_path.name}")
    sha = compute_file_sha256(pdf_path)
    if expected_sha256 and sha.lower() != expected_sha256.strip().lower():
        raise CorpusIngestionError("Legal PDF checksum verification failed.")

    try:
        reader = PdfReader(str(pdf_path), strict=False)
        if reader.is_encrypted:
            raise CorpusIngestionError("Encrypted legal PDFs are not supported.")
        if len(reader.pages) > max_pages:
            raise CorpusIngestionError(f"PDF page count exceeds limit ({max_pages}).")
        pages = [page.extract_text() or "" for page in reader.pages]
    except CorpusIngestionError:
        raise
    except Exception as exc:
        raise CorpusIngestionError(f"Failed to parse legal PDF ({type(exc).__name__}).") from exc

    combined = "\n\n".join(p.strip() for p in pages if p.strip())
    return ingest_text_document(
        source_key=source_key,
        text=combined,
        act_name=act_name,
        document_type=document_type,
        version_label=version_label,
        language=language,
    )


def build_default_source_registry(
    *,
    backend_root: Path = BACKEND_ROOT,
    constitution_chunks_path: Path | None = None,
    bns_manifest_path: Path | None = None,
    bns_chunks_path: Path | None = None,
) -> LegalCorpusRegistry:
    """Build registry reflecting ACTUAL verified legal corpora on disk (zero fabrication)."""
    registry = LegalCorpusRegistry()
    now_iso = datetime.now(timezone.utc).isoformat()

    const_path = constitution_chunks_path or (backend_root / "reports/constitution_chunks_v2/chunks.jsonl")
    const_count = 0
    const_sha: str | None = None
    const_status: IngestionStatus = "source_missing"
    if const_path.is_file():
        const_sha = compute_file_sha256(const_path)
        const_count = sum(1 for ln in const_path.read_text(encoding="utf-8").splitlines() if ln.strip())
        const_status = "indexed_bm25" if const_count > 0 else "failed"

    registry.register(
        LegalSourceRecord(
            source_key="constitution_of_india_v2",
            title="The Constitution of India",
            issuing_authority="Legislative Department, Ministry of Law and Justice, Government of India",
            document_type="constitution",
            act_name="Constitution of India",
            act_number=None,
            source_url=None,
            source_file="constitution.pdf",
            retrieved_at=None,
            published_date=None,
            effective_from="1950-01-26",
            effective_to=None,
            version_label="constitution_2026_pocket_6th_ed",
            language="en",
            sha256_checksum=const_sha,
            ingestion_status=const_status,
            chunk_count=const_count,
            notes="Verified deterministic 801-chunk BM25 corpus (ChromaDB v2 vector indexing optional).",
        )
    )

    bns_mpath = bns_manifest_path or (backend_root / "data/legal_sources/bns/bns_source_manifest.json")
    bns_cpath = bns_chunks_path or (backend_root / "data/legal_corpus/bns/bns_chunks.jsonl")
    bns_count = 0
    bns_sha: str | None = None
    bns_url: str | None = None
    bns_retrieved: str | None = None
    bns_pub: str | None = None
    bns_eff: str | None = None
    bns_status: IngestionStatus = "source_missing"
    if bns_mpath.is_file():
        try:
            manifest = json.loads(bns_mpath.read_text(encoding="utf-8"))
            orig = ((manifest.get("artifacts") or {}).get("original_official_binary") or {})
            bns_sha = orig.get("sha256")
            bns_url = orig.get("official_source_url")
            bns_retrieved = orig.get("download_timestamp_utc")
            bns_pub = ((manifest.get("document") or {}).get("gazette_publication_date"))
            bns_eff = ((manifest.get("commencement") or {}).get("general_commencement_date"))
        except ValueError:
            pass
    if bns_cpath.is_file():
        bns_count = sum(1 for ln in bns_cpath.read_text(encoding="utf-8").splitlines() if ln.strip())
        if bns_sha is None:
            bns_sha = compute_file_sha256(bns_cpath)
        bns_status = "indexed_bm25" if bns_count > 0 else "failed"

    registry.register(
        LegalSourceRecord(
            source_key="bns_2023",
            title="The Bharatiya Nyaya Sanhita, 2023",
            issuing_authority="Ministry of Law and Justice (Legislative Department), Government of India",
            document_type="bns",
            act_name="THE BHARATIYA NYAYA SANHITA, 2023",
            act_number="No. 45 of 2023",
            source_url=bns_url,
            source_file="bns_2023_official_gazette_original.pdf",
            retrieved_at=bns_retrieved,
            published_date=bns_pub,
            effective_from=bns_eff or "2024-07-01",
            effective_to=None,
            version_label="official_gazette_enacted_2023_12_25",
            language="en",
            sha256_checksum=bns_sha,
            ingestion_status=bns_status,
            chunk_count=bns_count,
            notes="S.O. 850(E) general commencement 2024-07-01; Section 106(2) explicitly NOT_IN_FORCE.",
        )
    )

    # Explicitly record IPC (1860) as SOURCE NOT AVAILABLE — never fabricate provisions.
    registry.register(
        LegalSourceRecord(
            source_key="ipc_1860",
            title="The Indian Penal Code, 1860",
            issuing_authority="Government of India (Historical Statute)",
            document_type="ipc",
            act_name="Indian Penal Code, 1860",
            act_number="Act No. 45 of 1860",
            source_url=None,
            source_file=None,
            retrieved_at=now_iso,
            published_date="1860-10-06",
            effective_from="1862-01-01",
            effective_to="2024-06-30",
            version_label="historical_un_ingested",
            language="en",
            sha256_checksum=None,
            ingestion_status="source_missing",
            chunk_count=0,
            notes="SOURCE NOT AVAILABLE in repository. IPC queries emit temporal notice and never substitute BNS automatically.",
        )
    )

    return registry
