"""Offline tests for the BNS 2023 flat-to-v2 schema adapter (M2-05.4)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION, V1_PROTECTED_COLLECTION
from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_V2_COLLECTION,
    BnsChromaV2ClientAdapter,
    BnsSchemaValidationError,
    build_bns_deterministic_id,
    build_bns_v2_provenance,
    convert_bns_chunk_to_v2,
    convert_bns_chunks_to_v2,
    run_bns_v2_dry_run,
    validate_bns_target_collection,
)
from app.rag.indexing.chroma_v2_adapter import ChromaV2ClientAdapter
from app.rag.indexing.v2_vector_indexer import UnsafeTargetCollectionError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BNS_CHUNKS_PATH = BACKEND_ROOT / "data/legal_corpus/bns/bns_chunks.jsonl"
EXPECTED_BNS_SOURCE_SHA = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"


def _sample_bns_chunk(**overrides) -> dict:
    base = {
        "document_id": "bns_2023",
        "document_type": "statute",
        "act_name": "THE BHARATIYA NYAYA SANHITA, 2023",
        "act_number": "No. 45 of 2023",
        "year": 2023,
        "chapter_number": "VI",
        "chapter_title": "OF OFFENCES AFFECTING THE HUMAN BODY",
        "section_number": "103",
        "section_title": "Punishment for murder.",
        "subsection_number": None,
        "clause_number": None,
        "chunk_id": "bns_2023_s103_c00_4be2cdee723d88ba",
        "chunk_index": 0,
        "chunk_type": "section_full",
        "content": "103. (1) Whoever commits murder shall be punished with death or imprisonment for life.",
        "extraction_method": "pypdf_coordinate_layout_v1",
        "gazette_identifier": "CG-DL-E-25122023-250883",
        "source_file": "bns_2023_official_gazette_original.pdf",
        "source_page_start": 31,
        "source_page_end": 31,
        "source_sha256": EXPECTED_BNS_SOURCE_SHA,
        "source_version": "official_gazette_enacted_2023_12_25",
    }
    base.update(overrides)
    return base


def test_valid_bns_conversion_and_metadata_preservation():
    raw = _sample_bns_chunk(subsection_number="1", clause_number="a")
    converted = convert_bns_chunk_to_v2(raw, expected_source_sha256=EXPECTED_BNS_SOURCE_SHA)

    assert converted["id"].startswith("bns_v1_")
    assert converted["content"] == raw["content"]  # verbatim preserved
    meta = converted["metadata"]
    assert meta["document_id"] == "bns_2023"
    assert meta["section_number"] == "103"
    assert meta["subsection_number"] == "1"
    assert meta["clause_number"] == "a"
    assert meta["chapter_number"] == "VI"
    assert meta["chapter_title"] == raw["chapter_title"]
    assert meta["source_chunk_id"] == raw["chunk_id"]
    assert meta["source_version"] == raw["source_version"]
    assert meta["source_sha256"] == EXPECTED_BNS_SOURCE_SHA
    assert meta["source_file"] == raw["source_file"]
    assert meta["gazette_identifier"] == raw["gazette_identifier"]
    assert meta["corpus_collection"] == DEFAULT_BNS_V2_COLLECTION
    assert meta["effective_from"] == "2024-07-01"
    assert meta["is_synthetic"] is False


def test_section_106_preserves_non_commencement_note():
    raw = _sample_bns_chunk(section_number="106", chunk_id="bns_2023_s106_c00_0eb0b03de9b98f43")
    converted = convert_bns_chunk_to_v2(raw)
    assert "NOT_IN_FORCE" in converted["metadata"]["commencement_note"]


def test_deterministic_ids_and_content_sensitivity():
    r1 = _sample_bns_chunk()
    r2 = copy.deepcopy(r1)
    r3 = _sample_bns_chunk(content=r1["content"] + " ")

    assert build_bns_deterministic_id(r1) == build_bns_deterministic_id(r2)
    assert build_bns_deterministic_id(r1) != build_bns_deterministic_id(r3)
    assert not build_bns_deterministic_id(r1).startswith("const_v2_")


def test_duplicate_detection_source_and_generated_ids():
    r1 = _sample_bns_chunk()
    r2 = copy.deepcopy(r1)
    with pytest.raises(BnsSchemaValidationError, match="duplicate source chunk_id"):
        convert_bns_chunks_to_v2([r1, r2])

    # Same source chunk_id with different content must still be rejected.
    r3 = _sample_bns_chunk(content="Different wording.")
    with pytest.raises(BnsSchemaValidationError, match="duplicate source chunk_id"):
        convert_bns_chunks_to_v2([r1, r3])


@pytest.mark.parametrize(
    "bad_override,expected_msg",
    [
        ({"section_number": ""}, "section_number"),
        ({"source_sha256": "not-a-sha"}, "64-character hex"),
        ({"source_sha256": "a" * 64}, "mismatch"),
        ({"source_page_start": 40, "source_page_end": 30}, "invalid source page range"),
        ({"year": 1860}, "expected year=2023"),
        ({"document_id": "ipc_1860"}, "unexpected document_id"),
        ({"document_type": "ipc"}, "forbidden document_type"),
        ({"content": "   "}, "empty required string field 'content'"),
        ({"chunk_index": True}, "required integer field 'chunk_index'"),
    ],
)
def test_rejects_missing_or_invalid_metadata_and_empty_text(bad_override, expected_msg):
    raw = _sample_bns_chunk(**bad_override)
    with pytest.raises(BnsSchemaValidationError, match=expected_msg):
        convert_bns_chunk_to_v2(raw, expected_source_sha256=EXPECTED_BNS_SOURCE_SHA)


def test_synthetic_chunk_handling():
    syn = _sample_bns_chunk(is_synthetic=True)
    assert convert_bns_chunk_to_v2(syn)["metadata"]["is_synthetic"] is True

    nonsyn = _sample_bns_chunk(is_synthetic=False)
    assert convert_bns_chunk_to_v2(nonsyn)["metadata"]["is_synthetic"] is False

    bad_syn = _sample_bns_chunk(is_synthetic="false")
    with pytest.raises(BnsSchemaValidationError, match="is_synthetic"):
        convert_bns_chunk_to_v2(bad_syn)


def test_strict_collection_isolation_constitution_unaffected():
    assert DEFAULT_BNS_V2_COLLECTION == "nyayaai_bns_2023_v1"
    assert DEFAULT_V2_COLLECTION == "nyayaai_constitution_v2"
    assert validate_bns_target_collection(DEFAULT_BNS_V2_COLLECTION) == DEFAULT_BNS_V2_COLLECTION

    for forbidden in (V1_PROTECTED_COLLECTION, DEFAULT_V2_COLLECTION, "other_collection"):
        with pytest.raises(UnsafeTargetCollectionError):
            validate_bns_target_collection(forbidden)

    # Constitution adapter remains strictly locked to nyayaai_constitution_v2.
    const_adapter = ChromaV2ClientAdapter(client=object())
    with pytest.raises(UnsafeTargetCollectionError):
        const_adapter.get_collection(DEFAULT_BNS_V2_COLLECTION)

    bns_adapter = BnsChromaV2ClientAdapter(client=object())
    with pytest.raises(UnsafeTargetCollectionError):
        bns_adapter.get_collection(DEFAULT_V2_COLLECTION)
    with pytest.raises(UnsafeTargetCollectionError):
        bns_adapter.get_collection(V1_PROTECTED_COLLECTION)


def test_bns_adapter_get_and_create_collection_pass_embedding_function_none():
    calls: list[tuple[str, dict]] = []
    prov = build_bns_v2_provenance()

    class _FakeCollection:
        name = DEFAULT_BNS_V2_COLLECTION
        metadata = prov.to_collection_metadata()
        configuration_json = {"hnsw": {"space": "l2"}}

        def count(self):
            return 0

    class _FakeClient:
        def create_collection(self, *, name, metadata, embedding_function):
            calls.append(("create", {"name": name, "embedding_function": embedding_function}))
            return _FakeCollection()

        def get_collection(self, *, name, embedding_function):
            calls.append(("get", {"name": name, "embedding_function": embedding_function}))
            return _FakeCollection()

    adapter = BnsChromaV2ClientAdapter(client=_FakeClient(), expected_provenance=prov)
    col = adapter.create_collection(DEFAULT_BNS_V2_COLLECTION, metadata=prov.to_collection_metadata())
    assert col.name == DEFAULT_BNS_V2_COLLECTION
    assert calls == [
        ("create", {"name": DEFAULT_BNS_V2_COLLECTION, "embedding_function": None}),
        ("get", {"name": DEFAULT_BNS_V2_COLLECTION, "embedding_function": None}),
    ]


@pytest.mark.skipif(not BNS_CHUNKS_PATH.is_file(), reason="bns_chunks.jsonl not present on disk")
def test_real_bns_corpus_full_dry_run_450_chunks_zero_errors():
    report = run_bns_v2_dry_run(
        BNS_CHUNKS_PATH,
        expected_source_sha256=EXPECTED_BNS_SOURCE_SHA,
    )
    assert report.dry_run is True
    assert report.target_collection == DEFAULT_BNS_V2_COLLECTION
    assert report.protected_v1_collection == V1_PROTECTED_COLLECTION
    assert report.input_chunk_count == 450
    assert report.unique_chunk_id_count == 450
    assert report.duplicate_id_validation_passed is True
    assert report.source_derived_chunk_count == 450
    assert report.synthetic_chunk_count == 0
    assert report.scalar_metadata_valid is True
    assert report.validation_errors == []
    assert report.estimated_batch_count == 9
    assert report.embedding_provider == "gemini"
    assert report.embedding_model == "gemini-embedding-001"
    assert report.expected_dimension == 3072
