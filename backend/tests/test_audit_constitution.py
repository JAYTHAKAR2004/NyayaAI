"""Regression tests for the Indian Constitution structural audit tool.

Covers all 8 manually verified edge cases from `constitution.pdf` (6 accepted
Articles: 31D, 32A, 268A, 329A, 359A, 330A; 2 rejected footnote candidates on
PDF pages 88 and 187), context-aware glued footnote stripping, active vs.
omitted classification, and cross-artifact consistency across JSON, CSV, and
Markdown outputs.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts.audit_constitution import (
    ManualReviewCandidate,
    PageRecord,
    _classify_editorial_origin,
    _parse_article_heading,
    _try_strip_glued_footnote_marker,
    extract_main_constitution_hierarchy,
)

BACKEND_ROOT = Path(__file__).resolve().parent.parent
AUDIT_DIR = BACKEND_ROOT / "reports" / "constitution_audit"


def _make_main_page(
    page_number: int,
    body_text: str,
    footnotes: dict[str, str] | None = None,
) -> PageRecord:
    return PageRecord(
        pdf_page_index=page_number - 1,
        pdf_page_number=page_number,
        printed_page_number=None,
        region="Main Constitution",
        char_count=len(body_text),
        line_count=len(body_text.splitlines()),
        running_header=None,
        raw_text=body_text,
        body_text=body_text,
        footnote_text="\n".join(
            f"{k}. {v}" for k, v in (footnotes or {}).items()
        ),
        footnotes=footnotes or {},
    )


# ---------------------------------------------------------------------------
# Unit Regression Tests for Glued Marker Stripping & Verified Cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_num", "last_base", "rest", "footnotes", "part", "expected"),
    [
        (
            "731D",
            31,
            "[Saving of laws in respect of anti-national activities.].—Omitted",
            {"7": "Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 5."},
            "III",
            ("31D", "7", True),
        ),
        (
            "132A",
            32,
            "[Constitutional validity of State laws not to be considered in",
            {"1": "Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 6."},
            "III",
            ("32A", "1", True),
        ),
        (
            "4268A",
            268,
            "[Service tax levied by Union and collected and appropriated by",
            {"4": "Ins. by the Constitution (Eighty-eighth Amendment) Act, 2003, s. 2."},
            "XII",
            ("268A", "4", True),
        ),
        (
            "3329A",
            329,
            "[Special provision as to elections to Parliament in the case of",
            {"3": "Ins. by the Constitution (Thirty-ninth Amendment) Act, 1975, s. 4."},
            "XV",
            ("329A", "3", True),
        ),
        (
            "3359A",
            359,
            "[Application of this Part to the State of Punjab.].—Omitted by",
            {"3": "Ins. by the Constitution (Fifty-ninth Amendment) Act, 1988, s. 3."},
            "XVIII",
            ("359A", "3", True),
        ),
    ],
)
def test_context_aware_glued_footnote_stripping_verified_cases(
    raw_num: str,
    last_base: int,
    rest: str,
    footnotes: dict[str, str],
    part: str,
    expected: tuple[str, str, bool],
) -> None:
    result = _try_strip_glued_footnote_marker(
        art_num=raw_num,
        last_base_num=last_base,
        rest=rest,
        page_footnotes=footnotes,
        active_part=part,
    )
    assert result == expected


def test_glued_marker_is_not_stripped_indiscriminately() -> None:
    # Leading digit must NOT be stripped without footnote/bracket corroboration
    assert (
        _try_strip_glued_footnote_marker(
            art_num="132A",
            last_base_num=32,
            rest="Some unrelated provision without brackets.—",
            page_footnotes={},
            active_part="III",
        )
        == ("132A", None, False)
    )
    # Leading digit must NOT be stripped if resulting number violates Part range
    assert (
        _try_strip_glued_footnote_marker(
            art_num="132A",
            last_base_num=32,
            rest="[Constitutional validity...].—Omitted",
            page_footnotes={"1": "Ins. by ..."},
            active_part="V",  # Part V expects 52-151, not 32
        )
        == ("132A", None, False)
    )


def test_six_verified_accepted_articles_extraction() -> None:
    pages = [
        _make_main_page(
            49,
            "PART III\nFUNDAMENTAL RIGHTS\n"
            "31C. Saving of laws giving effect to certain directive principles.—Text.\n"
            "731D. [Saving of laws in respect of anti-national activities.].—Omitted\n"
            "by the Constitution (Forty-third Amendment) Act, 1977, s. 2 (w.e.f. 13-4-1978).",
            footnotes={"7": "Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 5."},
        ),
        _make_main_page(
            50,
            "32. Remedies for enforcement of rights conferred by this Part.—Text.\n"
            "132A. [Constitutional validity of State laws not to be considered in\n"
            "proceedings under article 32.].—Omitted by the Constitution (Forty-third\n"
            "Amendment) Act, 1977, s. 3 (w.e.f. 13-4-1978).",
            footnotes={"1": "Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 6."},
        ),
        _make_main_page(51, "33. Power of Parliament to modify the rights.—Text."),
        _make_main_page(
            184,
            "PART XII\nFINANCE, PROPERTY, CONTRACTS AND SUITS\n"
            "268. Duties levied by the Union but collected and appropriated by the States.—Text.\n"
            "4268A. [Service tax levied by Union and collected and appropriated by\n"
            "the Union and the States.].—Omitted by the Constitution (One Hundred and\n"
            "First Amendment) Act, 2016, s. 7 (w.e.f. 16-9-2016).",
            footnotes={"4": "Ins. by the Constitution (Eighty-eighth Amendment) Act, 2003, s. 2."},
        ),
        _make_main_page(185, "269. Taxes levied and collected by the Union.—Text."),
        _make_main_page(
            219,
            "PART XV\nELECTIONS\n"
            "329. Bar to interference by courts in electoral matters.—Text.\n"
            "3329A. [Special provision as to elections to Parliament in the case of\n"
            "Prime Minister and Speaker.].—Omitted by the Constitution (Forty-fourth\n"
            "Amendment) Act, 1978, s. 36 (w.e.f. 20-6-1979).",
            footnotes={"3": "Ins. by the Constitution (Thirty-ninth Amendment) Act, 1975, s. 4."},
        ),
        _make_main_page(
            221,
            "PART XVI\nSPECIAL PROVISIONS RELATING TO CERTAIN CLASSES\n"
            "330. Reservation of seats for Scheduled Castes and Scheduled Tribes.—Text.\n"
            "1[330A. Reservation of seats for women in the House of the People.-\n"
            "(1) Seats shall be reserved for women in the House of the People.",
            footnotes={"1": "Ins. by the Constitution (One Hundred and Sixth Amendment) Act, 2023, s. 3."},
        ),
        _make_main_page(222, "331. Representation of the Anglo-Indian community.—Text."),
        _make_main_page(
            248,
            "PART XVIII\nEMERGENCY PROVISIONS\n"
            "359. Suspension of the enforcement of the rights conferred by Part III.—Text.\n"
            "3359A. [Application of this Part to the State of Punjab.].—Omitted by\n"
            "the Constitution (Sixty-third Amendment) Act, 1989, s. 3 (w.e.f. 6-1-1990).\n"
            "360. Provisions as to financial emergency.—(1) If the President is satisfied.",
            footnotes={"3": "Ins. by the Constitution (Fifty-ninth Amendment) Act, 1988, s. 3."},
        ),
    ]
    review_candidates: list[ManualReviewCandidate] = []
    _, _, articles = extract_main_constitution_hierarchy(pages, [], review_candidates)
    by_num = {a.article_number: a for a in articles}

    expected_omitted = {
        "31D": "7",
        "32A": "1",
        "268A": "4",
        "329A": "3",
        "359A": "3",
    }
    for art_no, marker in expected_omitted.items():
        art = by_num[art_no]
        assert art.provision_status == "omitted"
        assert art.is_omitted is True
        assert art.is_omitted_or_repealed is True
        assert art.is_inserted is True
        assert art.editorial_origin == "inserted"
        assert art.footnote_marker == marker
        assert art.manual_review_status == "verified_manual_review"
        assert art.uncertain_boundaries is False
        assert art.confidence == "high"

    # Article 359A omission_evidence must not leak Article 360 text
    assert "360." not in (by_num["359A"].omission_evidence or "")

    # Article 330A must be active and inserted (NOT omitted)
    art_330a = by_num["330A"]
    assert art_330a.provision_status == "active"
    assert art_330a.is_omitted is False
    assert art_330a.is_omitted_or_repealed is False
    assert art_330a.is_inserted is True
    assert art_330a.editorial_origin == "inserted"
    assert art_330a.footnote_marker == "1"
    assert art_330a.manual_review_status == "verified_manual_review"
    assert art_330a.uncertain_boundaries is False
    assert art_330a.confidence == "high"

    verified_cands = {
        (c.pdf_page_number, c.candidate_number): c
        for c in review_candidates
        if c.disposition == "verified_manual_review"
    }
    assert len(verified_cands) == 6
    assert all(c.verification_status == "verified_accepted" for c in verified_cands.values())


def test_two_verified_rejected_candidates_stay_rejected() -> None:
    pages = [
        _make_main_page(
            88,
            "PART V\nTHE UNION\nCHAPTER IV.—THE UNION JUDICIARY\n"
            "124. Establishment and constitution of Supreme Court.—Text.\n"
            "3. The first proviso was omitted by s. 2, ibid. The proviso was as under:—",
        ),
        _make_main_page(
            187,
            "PART XII\nFINANCE, PROPERTY, CONTRACTS AND SUITS\n"
            "272. [Taxes which are levied and collected by the Union.].—Omitted by\n"
            "the Constitution (Eightieth Amendment) Act, 2000, s. 4.\n"
            "4. (w.e.f. 9-6-2000).\n"
            "273. Grants in lieu of export duty on jute and jute products.—Text.",
        ),
    ]
    review_candidates: list[ManualReviewCandidate] = []
    _, _, articles = extract_main_constitution_hierarchy(pages, [], review_candidates)

    detected_nums = {a.article_number for a in articles}
    assert "3" not in detected_nums
    assert "4" not in detected_nums

    rejected = {
        (c.pdf_page_number, c.candidate_number): c
        for c in review_candidates
        if c.verification_status == "verified_rejected"
    }
    assert (88, "3") in rejected
    assert (187, "4") in rejected
    assert rejected[(88, "3")].disposition == "verified_manual_review"
    assert rejected[(187, "4")].disposition == "verified_manual_review"


def test_heading_does_not_mark_active_clause_with_omitted_asterisks() -> None:
    parsed = _parse_article_heading(
        "Composition of the Council of States.—(1) 1[2*** The Council of States",
        ["shall consist of representatives. Omitted words note."],
    )
    assert parsed["valid"] is True
    assert parsed["is_omitted"] is False
    assert parsed["is_repealed"] is False


def test_substituted_classification_uses_footnote_not_bracket_alone() -> None:
    origin, is_ins, is_sub = _classify_editorial_origin(
        base_number=226,
        suffix="",
        footnote_marker="2",
        has_leading_bracket=True,
        page_footnotes={"2": "Subs. by the Constitution (Forty-second Amendment) Act, 1976, s. 38 for art. 226."},
    )
    assert origin == "substituted"
    assert is_ins is False
    assert is_sub is True


# ---------------------------------------------------------------------------
# End-to-End Verification Against Regenerated 402-Page Audit Artifacts
# ---------------------------------------------------------------------------


def test_generated_audit_artifacts_agree_and_match_verified_cases() -> None:
    json_path = AUDIT_DIR / "constitution_structure.json"
    csv_path = AUDIT_DIR / "manual_review_candidates.csv"
    report_path = AUDIT_DIR / "constitution_structure_report.md"

    assert json_path.exists()
    assert csv_path.exists()
    assert report_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    validation = data["validation"]
    assert data["metadata"]["total_pages"] == 402
    assert validation["total_pages_processed"] == 402
    assert validation["expected_active_articles_not_detected"] == []
    assert validation["duplicate_article_detections"] == {}
    assert validation["sequence_anomalies"] == []
    assert validation["impossible_part_associations"] == []

    by_num = {a["article_number"]: a for a in data["articles"]}

    # 6 verified accepted cases in generated JSON
    for omitted_art, marker in [("31D", "7"), ("32A", "1"), ("268A", "4"), ("329A", "3"), ("359A", "3")]:
        rec = by_num[omitted_art]
        assert rec["provision_status"] == "omitted"
        assert rec["is_omitted"] is True
        assert rec["editorial_origin"] == "inserted"
        assert rec["footnote_marker"] == marker
        assert rec["manual_review_status"] == "verified_manual_review"
        assert rec["uncertain_boundaries"] is False

    rec_330a = by_num["330A"]
    assert rec_330a["provision_status"] == "active"
    assert rec_330a["is_omitted"] is False
    assert rec_330a["is_inserted"] is True
    assert rec_330a["editorial_origin"] == "inserted"
    assert rec_330a["footnote_marker"] == "1"
    assert rec_330a["manual_review_status"] == "verified_manual_review"

    # Active target Articles must remain active
    for active_art in ("21", "21A", "80", "214", "226", "268", "356", "371"):
        assert by_num[active_art]["provision_status"] == "active"

    # Cross-check manual_review_candidates.csv counts against JSON & Markdown
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    verified_accepted_rows = [
        r for r in rows
        if r["disposition"] == "verified_manual_review" and r["verification_status"] == "verified_accepted"
    ]
    verified_rejected_rows = [
        r for r in rows
        if r["disposition"] == "verified_manual_review" and r["verification_status"] == "verified_rejected"
    ]
    footnote_rows = [r for r in rows if r["disposition"] == "footnote_false_positive"]
    unverified_rows = [
        r for r in rows if r["disposition"] in ("accepted_uncertain", "rejected_ambiguous")
    ]

    assert len(verified_accepted_rows) == 6
    assert len(verified_rejected_rows) == 2
    assert len(footnote_rows) == 470
    assert len(unverified_rows) == 0
    assert len(rows) == validation["manual_review_candidates_count"] == 478
    assert validation["verified_manual_review_accepted_count"] == 6
    assert validation["verified_manual_review_rejected_count"] == 2
    assert validation["footnote_review_candidates_count"] == 470
    assert validation["unverified_uncertain_articles_count"] == 0
    assert validation["unverified_rejected_ambiguous_count"] == 0

    report_text = report_path.read_text(encoding="utf-8")
    assert "Verified Manual-Review Accepted Articles (6)" in report_text
    assert "Verified Manual-Review Rejected Candidates (2)" in report_text
    assert "Total Rows in `manual_review_candidates.csv`:** 478" in report_text
