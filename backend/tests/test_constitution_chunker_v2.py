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
from app.rag.chunking.v2.constitution_chunker_v2 import (
    ConstitutionChunkerV2,
    validate_article_zero_text_loss,
)
from app.rag.chunking.v2.models import (
    LegalChunkV2,
    ReconstructedArticle,
    SourceSpan,
    compute_source_hash,
)
from app.rag.chunking.v2.text_cleaner import (
    CleanedPage,
    clean_page_record,
    load_cleaned_pages,
    resolve_page_footnotes,
)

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
    assert len(report.unresolved_or_ambiguous_footnotes) == 3
    assert {
        (item["unit_id"], item["pdf_page_number"], item["marker"])
        for item in report.unresolved_or_ambiguous_footnotes
    } == {
        ("80", 67, "**"),
        ("214", 130, "1"),
        ("332A", 223, "1"),
    }
    assert all(
        item["resolution_status"] == "unresolved"
        for item in report.unresolved_or_ambiguous_footnotes
    )


def test_determinism_and_continuation_breadcrumbs(corpus_run):
    """Two consecutive runs produce identical chunk IDs & hashes, and continuations preserve context."""
    chunks_a, report_a = corpus_run
    chunker_b = ConstitutionChunkerV2(target_chunk_size=1200, soft_max_chunk_size=1500)
    chunks_b, report_b = chunker_b.run(STRUCTURE_JSON, PAGE_TEXT_JSONL)

    assert len(chunks_a) == len(chunks_b) == 801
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
    nested_continuations = [
        c for c in continuations if str(c.metadata.get("parent_clause_path", ""))
    ]
    assert len(nested_continuations) > 0
    for cont in continuations:
        assert "[Continued" in cont.content
        p_path = str(cont.metadata.get("parent_clause_path", ""))
        if p_path:
            assert f"[Continued | Parent: {p_path}]" in cont.content
        assert len(cont.source_spans) >= 1
        assert cont.clause_paths or cont.metadata["chunk_type"] == "provision_continuation"


def test_synthetic_nested_article_zero_text_loss_and_no_duplication():
    """Multi-level synthetic Article (>soft_max) preserves (1), (a)-(b), (i)-(ii), proviso & explanation."""
    filler_a = "This sub-clause safeguards statutory procedural rights across all public proceedings. " * 6
    filler_b = "This sub-clause governs reasoned administrative decisions and timely appellate notice. " * 6
    body = (
        "998. Comprehensive procedural safeguards.—\n"
        "(1) Every citizen shall enjoy the following protections:\n"
        f"(a) {filler_a}\n"
        f"(b) {filler_b}\n"
        "(i) first Roman ground guaranteeing written reasons;\n"
        "(ii) second Roman ground guaranteeing fair hearing;\n"
        "Provided that emergency interim orders shall record reasons in writing.\n"
        "(2) The appropriate Legislature may prescribe uniform implementation rules.\n"
        "Explanation.—For the purposes of this article, notice includes electronic service."
    )
    clauses, ambig = parse_clause_hierarchy(body)
    assert ambig == []

    art = ReconstructedArticle(
        article_number="998",
        base_number=998,
        suffix="",
        title="Comprehensive procedural safeguards",
        part_number="III",
        part_title="FUNDAMENTAL RIGHTS",
        chapter_number=None,
        chapter_title=None,
        topic_subheading=None,
        body_text=body,
        pdf_pages=[998],
        printed_pages=["998"],
        source_spans=[SourceSpan(998, "998", 0, len(body), 0, len(body))],
        source_text_hash=compute_source_hash(body),
        provision_status="active",
        editorial_origin="original",
        is_active=True,
        is_omitted=False,
        is_repealed=False,
        is_inserted=False,
        is_substituted=False,
        omission_evidence="",
        manual_review_status="verified",
        boundary_validation_status="verified_exact",
        clauses=clauses,
        ambiguous_clauses=[],
        amendments=[],
        unresolved_footnotes=[],
        boundary_notes=[],
    )

    chunker = ConstitutionChunkerV2(target_chunk_size=650, soft_max_chunk_size=900)
    emitted = chunker._chunk_article(art)
    assert len(emitted) >= 2

    joined = "\n".join(c.content for c in emitted)
    assert "(1) Every citizen shall enjoy the following protections:" in joined
    assert "(a) This sub-clause safeguards" in joined
    assert "(b) This sub-clause governs" in joined
    assert "(i) first Roman ground" in joined
    assert "(ii) second Roman ground" in joined
    assert "Provided that emergency interim orders" in joined
    assert "(2) The appropriate Legislature" in joined
    assert "Explanation.—For the purposes of this article" in joined
    # Parent intro line must appear once (never duplicated into child continuation chunks)
    assert joined.count("Every citizen shall enjoy the following protections:") == 1

    res = validate_article_zero_text_loss(art, emitted)
    assert res["validation_status"] == "pass"
    assert res["missing_characters"] == 0
    assert res["duplicate_characters"] == 0
    assert res["unmatched_characters"] == 0

    assert any(
        str(c.metadata.get("parent_clause_path", "")) == "(1)"
        and "[Continued | Parent: (1)]" in c.content
        for c in emitted[1:]
    )


def test_article_19_preserves_all_seven_freedoms(corpus_run):
    """Article 19 must preserve (1)(a)-(g) alongside clauses (2)-(6)."""
    chunks, _ = corpus_run
    a19_chunks = [c for c in chunks if c.metadata.get("article_number") == "19"]
    assert len(a19_chunks) >= 3
    full_19 = " ".join(a19_chunks[0].content.split() + [ " ".join(c.content.split()) for c in a19_chunks[1:] ])

    expected_fragments = [
        "(a) to freedom of speech and expression",
        "(b) to assemble peaceably and without arms",
        "(c) to form associations or unions",
        "(d) to move freely throughout the territory of India",
        "(e) to reside and settle in any part of the territory of India",
        "(f)*",
        "(g) to practise any profession, or to carry on any occupation, trade or business",
        "(2) Nothing in sub-clause (a)",
        "(3) Nothing in sub-clause (b)",
        "(4) Nothing in sub-clause (c)",
        "(5) Nothing in",
        "(6) Nothing in sub-clause (g)",
    ]
    for frag in expected_fragments:
        assert frag in full_19, f"Missing Article 19 fragment: {frag}"


def test_all_505_articles_zero_text_loss_and_key_repairs(corpus_run):
    """Every one of the 505 Articles (especially 31A, 239AA, 352, 356, 370, 371A) must pass zero-text-loss."""
    _, report = corpus_run
    zl = report.zero_text_loss_validation
    assert zl["total_articles"] == 505
    assert zl["passed_articles"] == 505
    assert zl["failed_articles"] == 0
    assert zl["uncertain_articles"] == 0
    assert zl["total_missing_characters"] == 0
    assert zl["total_duplicate_characters"] == 0
    assert zl["total_unmatched_characters"] == 0
    assert zl["mismatches"] == []

    by_num = {row["article_number"]: row for row in zl["articles"]}
    for key_art in ("15", "19", "22", "31A", "239AA", "338", "352", "356", "368", "370", "371A", "371D"):
        row = by_num[key_art]
        assert row["validation_status"] == "pass"
        assert row["missing_characters"] == 0
        assert row["duplicate_characters"] == 0
        assert row["unmatched_characters"] == 0
        assert row["emitted_characters"] == row["reconstructed_characters"] > 0


def test_zero_text_loss_validator_rejects_defects():
    """Validator must flag missing, duplicated, unmatched, and empty comparisons instead of passing."""
    body = "21. Protection of life and personal liberty.—No person shall be deprived of his life."
    art = ReconstructedArticle(
        article_number="21",
        base_number=21,
        suffix="",
        title="Protection of life",
        part_number="III",
        part_title="FUNDAMENTAL RIGHTS",
        chapter_number=None,
        chapter_title=None,
        topic_subheading=None,
        body_text=body,
        pdf_pages=[42],
        printed_pages=["11"],
        source_spans=[SourceSpan(42, "11", 0, len(body), 0, len(body))],
        source_text_hash=compute_source_hash(body),
        provision_status="active",
        editorial_origin="original",
        is_active=True,
        is_omitted=False,
        is_repealed=False,
        is_inserted=False,
        is_substituted=False,
        omission_evidence="",
        manual_review_status="verified",
        boundary_validation_status="verified_exact",
        clauses=[],
        ambiguous_clauses=[],
        amendments=[],
        unresolved_footnotes=[],
        boundary_notes=[],
    )

    missing_chunk = LegalChunkV2(
        id="c_miss",
        content="21. Protection of life and personal liberty.—",
        metadata={"chunk_index": 0, "is_synthetic": False},
    )
    res_miss = validate_article_zero_text_loss(art, [missing_chunk])
    assert res_miss["validation_status"] == "fail_missing_text"
    assert res_miss["missing_characters"] > 0

    dup_chunk = LegalChunkV2(
        id="c_dup_1",
        content=body,
        metadata={"chunk_index": 0, "is_synthetic": False},
    )
    dup_chunk_2 = LegalChunkV2(
        id="c_dup_2",
        content="[Constitution of India | Part III | Article 21: Protection of life] [Continued]\nProtection of life and personal liberty.",
        metadata={"chunk_index": 1, "is_synthetic": False},
    )
    res_dup = validate_article_zero_text_loss(art, [dup_chunk, dup_chunk_2])
    assert res_dup["validation_status"] == "fail_duplicate_text"
    assert res_dup["duplicate_characters"] > 0

    extra_chunk = LegalChunkV2(
        id="c_extra",
        content=body + " Fabricated trailing clause.",
        metadata={"chunk_index": 0, "is_synthetic": False},
    )
    res_extra = validate_article_zero_text_loss(art, [extra_chunk])
    assert res_extra["validation_status"] == "fail_unmatched_text"
    assert res_extra["unmatched_characters"] > 0

    res_empty = validate_article_zero_text_loss(art, [])
    assert res_empty["validation_status"] == "uncertain_empty"


def test_article_124_page_88_footnote_extraction_and_clause_preservation(corpus_run):
    """PDF page 88 footnotes (1, *, 2, 3, 4) must separate cleanly without removing Art. 124 clauses."""
    p88_rec = next(
        json.loads(line)
        for line in PAGE_TEXT_JSONL.read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line)["pdf_page_number"] == 88
    )
    cleaned = clean_page_record(p88_rec)

    for marker in ("1", "\uf02a", "2", "3", "4"):
        assert marker in cleaned.footnotes, f"Missing p.88 footnote marker {marker!r}"
    assert "The first proviso was omitted by s. 2, ibid." in cleaned.footnotes["3"]
    assert "Supreme Court (Number of Judges) Amendment Act, 2026" in cleaned.footnotes["\uf02a"]

    leaked_markers = [
        "1. Ins. by the Constitution (Thirty-eighth Amendment)",
        "Now “thirty-seven” vide the Supreme Court",
        "2. Subs. by the Constitution (Ninety-ninth Amendment)",
        "3. The first proviso was omitted by s. 2",
        "4. Subs. by s. 2, ibid.",
    ]
    for leak in leaked_markers:
        assert leak not in cleaned.body_text

    # Genuine constitutional provisions on page 88 must remain intact in body_text
    preserved_clauses = [
        "124. Establishment and constitution of the Supreme Court.—(1)",
        "(2) Every Judge of the Supreme Court shall be appointed",
        "3[* * * * *]",
        "4[Provided that]—",
        "(a) a Judge may, by writing under his hand",
        "(b) a Judge may be removed from his office",
    ]
    for clause_txt in preserved_clauses:
        assert clause_txt in cleaned.body_text

    chunks, _ = corpus_run
    a124_chunks = [c for c in chunks if c.metadata.get("article_number") == "124"]
    assert len(a124_chunks) >= 2
    full_124 = "\n".join(c.content for c in a124_chunks)
    for leak in leaked_markers:
        assert leak not in full_124
    for clause_txt in preserved_clauses:
        assert clause_txt in full_124
    assert all(c.metadata["unresolved_footnotes_count"] == 0 for c in a124_chunks)

    # Safeguard: numbered Article headings like "3. Formation of new States..." must NOT be stripped
    art3_rec = {
        "pdf_page_index": 33,
        "pdf_page_number": 34,
        "printed_page_number": "3",
        "classification": "Main Constitution",
        "running_header": None,
        "text": (
            "3 THE CONSTITUTION OF INDIA\n"
            "(Part I.—The Union and its Territory)\n\n"
            "3. Formation of new States and alteration of areas, boundaries or names of existing States.—"
            "Parliament may by law form a new State.\n"
            "4. Laws made under articles 2 and 3.—Any law referred to in article 2 or article 3.\n\n"
            "1. Subs. by the Constitution (Fifth Amendment) Act, 1955, s. 2."
        ),
    }
    cleaned_art3 = clean_page_record(art3_rec)
    assert "3. Formation of new States" in cleaned_art3.body_text
    assert "4. Laws made under articles 2 and 3" in cleaned_art3.body_text
    assert "1. Subs. by" not in cleaned_art3.body_text
    assert "1" in cleaned_art3.footnotes


def _raw_page(pdf_page_number: int) -> dict:
    for line in PAGE_TEXT_JSONL.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            if rec["pdf_page_number"] == pdf_page_number:
                return rec
    raise AssertionError(f"Page {pdf_page_number} not found in page_text.jsonl")


def test_schedule_ii_page_299_preserves_paragraph_11_and_part_e(corpus_run):
    """PDF page 299 Paragraph 11 ('11. In this Part...') and PART E must stay in body_text."""
    cleaned = clean_page_record(_raw_page(299))

    expected_body = [
        "11. In this Part, unless the context otherwise requires,—",
        "(a) the expression “Chief Justice” includes an acting Chief Justice",
        "(b) “actual service” includes—",
        "(i) time spent by a Judge on duty",
        "(ii) vacations, excluding any time",
        "(iii) joining time on transfer",
        "PART E",
        "PROVISIONS AS TO THE COMPTROLLER AND AUDITOR-GENERAL OF INDIA",
        "12. (1) There shall be paid to the Comptroller and Auditor-General",
    ]
    for snippet in expected_body:
        assert snippet in cleaned.body_text, f"Missing on p.299 body_text: {snippet}"

    assert "*" in cleaned.footnotes
    assert "The Comptroller and Auditor-General of India shall be paid" in cleaned.footnotes["*"]
    assert "The Comptroller and Auditor-General of India shall be paid" not in cleaned.body_text

    chunks, _ = corpus_run
    sch2_text = "\n".join(
        c.content for c in chunks
        if c.metadata.get("unit_type") == "schedule_section"
        and c.metadata.get("schedule_number") == "II"
    )
    for snippet in expected_body:
        assert snippet in sch2_text
    assert "The Comptroller and Auditor-General of India shall be paid" not in sch2_text


def test_schedule_v_page_309_preserves_paragraph_6_scheduled_areas(corpus_run):
    """PDF page 309 Paragraph 6 ('6. Scheduled Areas.—...') must stay in body_text."""
    cleaned = clean_page_record(_raw_page(309))

    expected_body = [
        "PART C",
        "SCHEDULED AREAS",
        "6. Scheduled Areas.—(1) In this Constitution, the expression",
        "“Scheduled Areas” means such areas as the President may by order",
        "(2) The President may at any time by order",
        "(a) direct that the whole or any specified part of a Scheduled Area",
        "2[(aa) increase the area of any Scheduled Area in a State",
        "(b) alter, but only by way of rectification of boundaries",
    ]
    for snippet in expected_body:
        assert snippet in cleaned.body_text, f"Missing on p.309 body_text: {snippet}"

    for marker in ("1", "\uf02a", "\uf02a\uf02a", "2"):
        assert marker in cleaned.footnotes
    assert "1. The words “or Rajpramukh” omitted" not in cleaned.body_text
    assert "See the Scheduled Areas (Part A States) Order" not in cleaned.body_text

    chunks, _ = corpus_run
    sch5_text = "\n".join(
        c.content for c in chunks
        if c.metadata.get("unit_type") == "schedule_section"
        and c.metadata.get("schedule_number") == "V"
    )
    for snippet in expected_body:
        assert snippet in sch5_text
    assert "1. The words “or Rajpramukh” omitted" not in sch5_text


def test_schedule_footnote_extraction_and_table_merge(corpus_run):
    """Schedule footnotes across Schedules I/IV/VI must extract cleanly and TABLE merges with PART I."""
    cleaned_pages = load_cleaned_pages(PAGE_TEXT_JSONL)

    # Check Schedule I p.289 (1. **Entry 15..., 4 Ins. by...), Schedule IV p.304 (1. Fourth Schedule Subs...)
    assert "1" in cleaned_pages[289].footnotes
    assert "4" in cleaned_pages[289].footnotes
    assert "**Entry 15 relating to Jammu and Kashmir" not in cleaned_pages[289].body_text
    assert "4 Ins. by" not in cleaned_pages[289].body_text

    assert "1" in cleaned_pages[304].footnotes
    assert "Fourth Schedule Subs. by" in cleaned_pages[304].footnotes["1"]
    assert "1. Fourth Schedule Subs. by" not in cleaned_pages[304].body_text

    # Check Schedule VI p.312 (1. Ins. by..., 2. Paragraph 2 has been amended...)
    for m in ("1", "2", "3"):
        assert m in cleaned_pages[312].footnotes
    assert "1. Ins. by the North-Eastern Areas" not in cleaned_pages[312].body_text
    assert "2. Paragraph 2 has been amended" not in cleaned_pages[312].body_text

    # Check Schedule VI p.315-317 (2. Paragraph 3 has been amended... + (Foot-note Continue))
    assert "2" in cleaned_pages[315].footnotes
    assert "Paragraph 3 has been amended" in cleaned_pages[315].footnotes["2"]
    assert "2. Paragraph 3 has been amended" not in cleaned_pages[315].body_text
    assert cleaned_pages[316].body_text == ""
    assert "(Foot-note Continue)" in cleaned_pages[316].footnote_text
    assert cleaned_pages[317].body_text == ""

    # Check Schedule VI p.328, p.332, p.337, p.339
    assert "1" in cleaned_pages[328].footnotes
    assert "Paragraph 12AA ins. by" in cleaned_pages[328].footnotes["1"]
    assert "2" in cleaned_pages[332].footnotes
    assert "1" in cleaned_pages[337].footnotes
    assert "Sub. by" in cleaned_pages[337].footnotes["1"]
    assert "1" in cleaned_pages[339].footnotes and "2" in cleaned_pages[339].footnotes

    # Verify emitted Schedule chunks have zero footnote leaks and no orphan 'TABLE' chunk
    chunks, report = corpus_run
    assert report.contamination_checks["footnote_block_leaks"] == 0
    assert report.zero_text_loss_validation["passed_articles"] == 505

    sch_chunks = [c for c in chunks if c.metadata.get("unit_type") == "schedule_section"]
    sch6_chunks = [c for c in sch_chunks if c.metadata.get("schedule_number") == "VI"]
    assert not any(c.content.strip() == "TABLE" for c in sch6_chunks)
    assert any(
        "TABLE" in c.content and "PART I" in c.content and "The North Cachar Hills District" in c.content
        for c in sch6_chunks
    )

    forbidden_schedule_leaks = [
        "**Entry 15 relating to Jammu and Kashmir deleted",
        "1. Fourth Schedule Subs. by",
        "1. Ins. by the North-Eastern Areas",
        "1. Sub. by the Government of Union Territory",
        "2. Paragraph 2 has been amended",
        "2. Paragraph 3 has been amended",
        "(Foot-note Continue)",
    ]
    all_sch_text = "\n".join(c.content for c in sch_chunks)
    for leak in forbidden_schedule_leaks:
        assert leak not in all_sch_text, f"Leaked Schedule footnote still present: {leak}"


def test_appendix_i_part_iii_legal_aware_split_integrity(corpus_run):
    """Oversized Appendix I Part III chunk splits into 4 legal-aware deterministic children."""
    from app.rag.chunking.v2.schedule_appendix_chunker import (
        APPENDIX_I_PART_III_CHILD_LABELS,
        OVERSIZED_APPENDIX_I_PARENT_ID,
        _collect_region_pages,
        _split_by_pattern_and_group,
    )
    from app.rag.chunking.v2.text_cleaner import load_cleaned_pages

    chunks, report = corpus_run
    assert report.total_chunks == 801
    assert report.source_derived_chunks == 800
    assert report.synthetic_records_count == 1
    assert len({c.id for c in chunks}) == 801

    # Original oversized chunk must be replaced, never emitted directly
    assert all(c.id != OVERSIZED_APPENDIX_I_PARENT_ID for c in chunks)

    children = [
        c for c in chunks
        if c.metadata.get("parent_chunk_id") == OVERSIZED_APPENDIX_I_PARENT_ID
    ]
    assert len(children) == 4

    # Rebuild determinism for children and full 801-chunk corpus
    chunks_second, _ = ConstitutionChunkerV2(
        target_chunk_size=1200, soft_max_chunk_size=1500
    ).run(STRUCTURE_JSON, PAGE_TEXT_JSONL)
    assert [c.id for c in chunks] == [c.id for c in chunks_second]

    expected_pages = [(384, 385), (385, 387), (387, 390), (390, 390)]
    for idx, ch in enumerate(children):
        m = ch.metadata
        assert m["unit_type"] == "appendix_section"
        assert m["appendix_number"] == "I"
        assert m["appendix_title"] == "THE CONSTITUTION (ONE HUNDREDTH AMENDMENT)"
        assert m["appendix_part"] == "PART III"
        assert m["appendix_schedule"] == "THE THIRD SCHEDULE"
        assert m["is_synthetic"] is False
        assert m["parent_chunk_id"] == OVERSIZED_APPENDIX_I_PARENT_ID
        assert m["parent_chunk_index"] == 4
        assert m["child_index"] == idx
        assert m["child_total"] == 4
        assert APPENDIX_I_PART_III_CHILD_LABELS[idx] in m["parent_section_breadcrumb"]
        assert (m["pdf_start_page"], m["pdf_end_page"]) == expected_pages[idx]
        assert f"| {APPENDIX_I_PART_III_CHILD_LABELS[idx]}]" in ch.content.splitlines()[0]

    # Exact text reconstruction and non-overlapping continuous source spans
    structure_data = json.loads(STRUCTURE_JSON.read_text(encoding="utf-8"))
    cleaned_pages = load_cleaned_pages(PAGE_TEXT_JSONL)
    app1 = next(a for a in structure_data["appendices"] if a["appendix_number"] == "I")
    full_app1_text, _, _, _ = _collect_region_pages(
        cleaned_pages, int(app1["start_page"]), int(app1["end_page"])
    )
    sec_re = __import__("re").compile(
        r"(?m)^\s*(?:PART\s+[IVX]+|THE\s+FIRST\s+SCHEDULE|\d+\.\s+[A-Z][^\n]+)"
    )
    grouped = _split_by_pattern_and_group(full_app1_text, sec_re, target_size=1200, soft_max=1550)
    expected_parent_body = grouped[4][0]

    reconstructed_body = "\n".join(ch.content.split("\n", 1)[1] for ch in children)
    assert reconstructed_body == expected_parent_body

    # Check source-span continuity across all 4 children (no gaps, no overlaps within page offsets)
    span_records = []
    for ch in children:
        running_cursor = 0
        for sp in ch.source_spans:
            assert sp.char_start >= running_cursor
            assert sp.char_end > sp.char_start
            assert sp.source_char_end > sp.source_char_start
            running_cursor = sp.char_end
            span_records.append((sp.pdf_page_number, sp.source_char_start, sp.source_char_end))

    for (p_prev, _, e_prev), (p_next, s_next, _) in zip(span_records, span_records[1:]):
        if p_prev == p_next:
            assert s_next >= e_prev, f"Overlapping span on p.{p_prev}: {e_prev} > {s_next}"
        else:
            assert p_next == p_prev + 1

    # Offline BGE-M3 proxy token threshold check (< 1,800 proxy tokens for all children and entire corpus)
    hf_dir = Path.home() / ".cache" / "huggingface" / "hub" / "models--BAAI--bge-m3"
    tok_files = list(hf_dir.rglob("tokenizer.json")) if hf_dir.exists() else []
    if tok_files:
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(tok_files[0]))
        for ch in children:
            n_tok = len(tok.encode(ch.content, add_special_tokens=False).ids)
            assert n_tok < 1800, f"Child {ch.id} exceeds proxy token cap: {n_tok}"
        assert all(
            len(tok.encode(c.content, add_special_tokens=False).ids) < 1800
            for c in chunks
        )

