"""Stage 1 regression tests for NyayaAI Constitution Chunker v2."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.chunking.v2.clause_parser import parse_clause_hierarchy
from app.rag.chunking.v2.constitution_chunker_v2 import ConstitutionChunkerV2
from app.rag.chunking.v2.models import LegalChunkV2
from app.rag.chunking.v2.text_cleaner import CleanedPage, resolve_page_footnotes

STRUCTURE_JSON = BACKEND_ROOT / "reports" / "constitution_audit" / "constitution_structure.json"
PAGE_TEXT_JSONL = BACKEND_ROOT / "reports" / "constitution_audit" / "page_text.jsonl"
CHUNKS_JSONL = BACKEND_ROOT / "reports" / "constitution_chunks_v2" / "chunks.jsonl"
STATS_JSON = BACKEND_ROOT / "reports" / "constitution_chunks_v2" / "chunk_stats.json"


@pytest.fixture(scope="module")
def corpus_run():
    """Run Chunker v2 over the audited Constitution corpus once per test module."""
    chunker = ConstitutionChunkerV2(target_chunk_size=1200, soft_max_chunk_size=1500)
    chunks, report = chunker.run(STRUCTURE_JSON, PAGE_TEXT_JSONL)
    return chunks, report


@pytest.fixture(scope="module")
def persisted_chunks() -> list[dict]:
    """Load persisted JSONL chunks produced by the offline build CLI."""
    assert CHUNKS_JSONL.exists(), f"Missing generated chunks JSONL: {CHUNKS_JSONL}"
    return [
        json.loads(line)
        for line in CHUNKS_JSONL.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.fixture(scope="module")
def structure_data() -> dict:
    """Load audited Constitution structure JSON."""
    return json.loads(STRUCTURE_JSON.read_text(encoding="utf-8"))


def test_chroma_scalar_metadata_contract(corpus_run, persisted_chunks):
    """Every emitted chunk must satisfy ChromaDB scalar metadata rules and reject non-scalars."""
    chunks, report = corpus_run
    assert report.metadata_scalar_valid is True
    assert len(persisted_chunks) == len(chunks)

    for ch in chunks:
        vec = ch.to_vector_dict()
        assert set(vec.keys()) == {"id", "content", "metadata"}
        for key, value in vec["metadata"].items():
            assert isinstance(value, (str, int, float, bool)), (
                f"Chunk {ch.id} metadata '{key}' has invalid type {type(value).__name__}"
            )

    for raw in persisted_chunks:
        for key, value in raw["metadata"].items():
            assert isinstance(value, (str, int, float, bool)), (
                f"Persisted chunk {raw['id']} metadata '{key}' is not scalar"
            )

    bad_list_chunk = LegalChunkV2(
        id="bad_list",
        content="test",
        metadata={"tags": ["a", "b"]},  # type: ignore[dict-item]
    )
    with pytest.raises(TypeError):
        bad_list_chunk.to_vector_dict()

    bad_none_chunk = LegalChunkV2(
        id="bad_none",
        content="test",
        metadata={"chapter_number": None},  # type: ignore[dict-item]
    )
    with pytest.raises(TypeError):
        bad_none_chunk.to_vector_dict()


def test_region_exclusion_and_zero_contamination(corpus_run):
    """Cover/Preface/Abbreviations/Contents (pp. 1-31) and raw noise must be excluded."""
    chunks, report = corpus_run

    source_chunks = [c for c in chunks if not c.metadata["is_synthetic"]]
    for ch in source_chunks:
        assert int(ch.metadata["pdf_start_page"]) >= 32
        assert "THE CONSTITUTION OF INDIA" not in ch.content

    assert report.contamination_checks["running_header_leaks"] == 0
    assert report.contamination_checks["front_matter_or_contents_leaks"] == 0
    assert report.contamination_checks["footnote_block_leaks"] == 0
    assert report.contamination_checks["duplicate_chunk_ids"] == 0


def test_preamble_chunk_and_amendments(corpus_run):
    """Preamble chunk must come from PDF p. 32 and resolve its 42nd Amendment footnotes."""
    chunks, _ = corpus_run
    preambles = [c for c in chunks if c.metadata["unit_type"] == "preamble"]
    assert len(preambles) == 1
    p = preambles[0]
    assert p.metadata["pdf_start_page"] == 32
    assert p.metadata["pdf_end_page"] == 32
    assert p.metadata["footnote_resolution_status"] == "all_resolved"
    assert p.metadata["amendment_notes_count"] == 2
    assert "WE, THE PEOPLE OF INDIA" in p.content
    assert "Forty-second Amendment" in str(p.metadata["amendment_notes"])


def test_full_article_schedule_and_appendix_coverage(corpus_run, structure_data):
    """All 505 source-derived Articles, 12 Schedules, and 3 Appendices must be chunked."""
    chunks, report = corpus_run

    expected_articles = {a["article_number"] for a in structure_data["articles"]}
    assert len(expected_articles) == 505
    assert report.article_coverage["audited_articles_total"] == 505
    assert report.article_coverage["reconstructed_articles_total"] == 505
    assert report.article_coverage["chunked_unique_articles"] == 505
    assert report.article_coverage["missing_from_chunks"] == []
    assert report.multi_page_articles_reconstructed == 142

    actual_articles = {
        str(c.metadata["article_number"])
        for c in chunks
        if c.metadata["unit_type"] == "article"
    }
    assert actual_articles == expected_articles

    expected_schedules = {
        "I", "II", "III", "IV", "V", "VI",
        "VII", "VIII", "IX", "X", "XI", "XII",
    }
    actual_schedules = {
        str(c.metadata["schedule_number"])
        for c in chunks
        if c.metadata["unit_type"] == "schedule_section"
    }
    assert actual_schedules == expected_schedules

    s7_lists = {
        str(c.metadata["schedule_section"])
        for c in chunks
        if c.metadata["unit_type"] == "schedule_section"
        and c.metadata["schedule_number"] == "VII"
    }
    assert {
        "List I—Union List",
        "List II—State List",
        "List III—Concurrent List",
    }.issubset(s7_lists)

    actual_appendices = {
        str(c.metadata["appendix_number"])
        for c in chunks
        if c.metadata["unit_type"] == "appendix_section"
    }
    assert actual_appendices == {"I", "II", "III"}


def test_article_238_synthetic_explanatory_record(corpus_run):
    """Absent Article 238 must be isolated in a synthetic explanatory record with page 0."""
    chunks, report = corpus_run
    assert report.synthetic_records_count == 1

    synthetics = [
        c for c in chunks if c.metadata["unit_type"] == "synthetic_explanatory_record"
    ]
    assert len(synthetics) == 1
    art238 = synthetics[0]
    assert art238.metadata["is_synthetic"] is True
    assert art238.metadata["document_region"] == "synthetic_explanatory"
    assert art238.metadata["article_number"] == "238"
    assert art238.metadata["part_number"] == "VII"
    assert art238.metadata["pdf_start_page"] == 0
    assert art238.metadata["pdf_end_page"] == 0
    assert art238.metadata["provision_status"] == "omitted"
    assert art238.metadata["is_omitted"] is True
    assert art238.metadata["is_active"] is False
    assert art238.metadata["boundary_validation_status"] == "not_applicable_synthetic"
    assert "Seventh Amendment" in str(art238.metadata["omission_evidence"])
    assert "[Synthetic Explanatory Record" in art238.content


def test_multi_page_and_exact_article_boundaries(corpus_run):
    """Multi-page Articles must span across pages with zero uncertain/overlapping boundaries."""
    chunks, report = corpus_run
    assert report.uncertain_or_overlapping_boundaries == []

    by_art: dict[str, list[LegalChunkV2]] = {}
    for c in chunks:
        if c.metadata["unit_type"] == "article":
            by_art.setdefault(str(c.metadata["article_number"]), []).append(c)

    expected_page_spans = {
        "80": (67, 68),
        "226": (135, 136),
        "239AA": (144, 146),
        "356": (242, 245),
        "360": (248, 249),
    }
    for art_no, (exp_start, exp_end) in expected_page_spans.items():
        art_chunks = by_art[art_no]
        got_start = min(int(c.metadata["pdf_start_page"]) for c in art_chunks)
        got_end = max(int(c.metadata["pdf_end_page"]) for c in art_chunks)
        assert (got_start, got_end) == (exp_start, exp_end), (
            f"Article {art_no} span mismatch: {(got_start, got_end)}"
        )
        for c in art_chunks:
            assert c.metadata["boundary_validation_status"] == "verified_exact"

    # Verify clean 359A -> 360 boundary and previously problematic anchors
    assert "Provisions as to financial emergency" in "\n".join(c.content for c in by_art["360"])
    assert "Provisions as to financial emergency" not in "\n".join(c.content for c in by_art["359A"])
    for anchored in ("239AA", "330A", "334", "338", "368"):
        assert anchored in by_art
        assert all(c.metadata["boundary_validation_status"] == "verified_exact" for c in by_art[anchored])


def test_independent_provision_status_and_editorial_origin(corpus_run):
    """Legal status (active/omitted) and editorial origin (inserted/substituted/original) stay independent."""
    chunks, _ = corpus_run
    by_art: dict[str, LegalChunkV2] = {}
    for c in chunks:
        if c.metadata["unit_type"] == "article":
            by_art.setdefault(str(c.metadata["article_number"]), c)

    expected = {
        # (provision_status, editorial_origin, is_active, is_omitted, is_inserted, is_substituted)
        "21": ("active", "original", True, False, False, False),
        "21A": ("active", "inserted", True, False, True, False),
        "31D": ("omitted", "inserted", False, True, True, False),
        "32A": ("omitted", "inserted", False, True, True, False),
        "80": ("active", "original", True, False, False, False),
        "214": ("active", "original", True, False, False, False),
        "226": ("active", "substituted", True, False, False, True),
        "268": ("active", "original", True, False, False, False),
        "268A": ("omitted", "inserted", False, True, True, False),
        "329A": ("omitted", "inserted", False, True, True, False),
        "330A": ("active", "inserted", True, False, True, False),
        "356": ("active", "original", True, False, False, False),
        "359A": ("omitted", "inserted", False, True, True, False),
        "371": ("active", "substituted", True, False, False, True),
    }

    for art_no, exp in expected.items():
        m = by_art[art_no].metadata
        actual = (
            m["provision_status"],
            m["editorial_origin"],
            m["is_active"],
            m["is_omitted"],
            m["is_inserted"],
            m["is_substituted"],
        )
        assert actual == exp, f"Article {art_no} status mismatch: {actual} != {exp}"


def test_nested_clause_hierarchy_parser(corpus_run):
    """Clause parser handles inline/bracketed/proviso/explanation and Roman vs alphabetic disambiguation."""
    sample = (
        "19. Protection of certain rights regarding freedom of speech, etc.—"
        "(1) All citizens shall have the right—\n"
        "(a) to freedom of speech and expression;\n"
        "(g) to practise any profession;\n"
        "(h) to hold inquiry;\n"
        "(i) to inspect records;\n"
        "(j) to publish reports.\n"
        "1[(1A) Special sub-clause inserted in brackets.]\n"
        "Provided that reasonable restrictions apply:\n"
        "(i) first Roman ground;\n"
        "(ii) second Roman ground.\n"
        "(2) General interpretation rule.\n"
        "Explanation.—For the purposes of this article, law includes bye-law."
    )
    nodes, ambiguous = parse_clause_hierarchy(sample)
    assert ambiguous == []
    assert [n.clause_id for n in nodes] == ["(1)", "(1A)", "(2)"]

    sub_markers = [ch.clause_id for ch in nodes[0].children]
    assert "(a)" in sub_markers
    assert "(h)" in sub_markers
    assert "(i)" in sub_markers
    assert "(j)" in sub_markers
    h_node = next(ch for ch in nodes[0].children if ch.clause_id == "(h)")
    i_node = next(ch for ch in nodes[0].children if ch.clause_id == "(i)")
    assert h_node.node_type == "sub_clause"
    assert i_node.node_type == "sub_clause"

    c1a_children = [ch.node_type for ch in nodes[1].children]
    assert "proviso" in c1a_children
    assert "explanation" in [ch.node_type for ch in nodes[2].children]
    roman_children = [ch for ch in nodes[1].children if ch.node_type == "sub_sub_clause"]
    assert [ch.clause_id for ch in roman_children] == ["(i)", "(ii)"]

    # Ambiguous standalone "(v)" unit check
    ambig_sample = "999. Sample.—(1) Main text:\n(v) standalone condition without neighbors."
    _, flagged = parse_clause_hierarchy(ambig_sample)
    assert any(item["clause_id"] == "(v)" for item in flagged)

    # Corpus report flags Art. 243ZL (1)/(v)
    _, report = corpus_run
    assert any(
        item["article_number"] == "243ZL" and item["path"] == "(1)/(v)"
        for item in report.ambiguous_clause_markers
    )


def test_footnote_association_and_page_local_isolation(corpus_run):
    """Footnotes must resolve only on the same PDF page; cross-page notes are not guessed."""
    p10 = CleanedPage(
        pdf_page_index=9,
        pdf_page_number=10,
        printed_page_number="10",
        classification="Main Constitution",
        running_header=None,
        raw_text="",
        body_text="2[Inserted text] and 3[Unwrapped text from next page].",
        footnote_text="2. Ins. by Act X of 2000.",
        footnotes={"2": "Ins. by Act X of 2000."},
    )
    resolved, unresolved = resolve_page_footnotes(p10.body_text, p10)
    assert len(resolved) == 1
    assert resolved[0].marker == "2"
    assert resolved[0].resolution_status == "resolved_same_page"
    assert "Ins. by Act X of 2000." in resolved[0].text

    assert len(unresolved) == 1
    assert unresolved[0].marker == "3"
    assert unresolved[0].resolution_status == "unresolved"
    assert unresolved[0].text == ""

    _, report = corpus_run
    assert len(report.unresolved_or_ambiguous_footnotes) == 46
    assert all(
        item["resolution_status"] == "unresolved"
        for item in report.unresolved_or_ambiguous_footnotes
    )


def test_determinism_and_continuation_breadcrumbs(corpus_run):
    """Two consecutive runs produce identical chunk IDs & hashes, and continuations preserve context."""
    chunks_a, report_a = corpus_run
    chunker_b = ConstitutionChunkerV2(target_chunk_size=1200, soft_max_chunk_size=1500)
    chunks_b, report_b = chunker_b.run(STRUCTURE_JSON, PAGE_TEXT_JSONL)

    assert len(chunks_a) == len(chunks_b) == 701
    assert [c.id for c in chunks_a] == [c.id for c in chunks_b]
    assert [c.metadata["source_text_hash"] for c in chunks_a] == [
        c.metadata["source_text_hash"] for c in chunks_b
    ]
    assert report_a.chunk_size_distribution == report_b.chunk_size_distribution

    continuations = [
        c for c in chunks_a
        if c.metadata["unit_type"] == "article" and int(c.metadata["chunk_index"]) > 0
    ]
    assert len(continuations) > 0
    for cont in continuations:
        assert "[Continued" in cont.content
        assert len(cont.source_spans) >= 1
        assert cont.clause_paths or cont.metadata["chunk_type"] == "provision_continuation"
