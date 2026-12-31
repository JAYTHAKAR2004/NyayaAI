"""M2-06.3 regression tests for M205-Q03, GEN-Q01/Q03 score invariance, and MISS-Q03 IPC warning."""

from __future__ import annotations

from app.rag.query_processor import LegalQueryProcessor
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import (
    ConstitutionV2Retriever,
    _ConstitutionPrecisionBM25,
)
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine


# ---------------------------------------------------------------------------
# 1. M205-Q03 — Constitutional lexical gap (topic_subheading + plural norm)
# ---------------------------------------------------------------------------


def test_constitution_bm25_symmetric_plural_normalization():
    assert _ConstitutionPrecisionBM25.tokenize("writ writs remedy remedies") == [
        "writ",
        "writ",
        "remedy",
        "remedy",
    ]
    assert _ConstitutionPrecisionBM25.tokenize("courts court rights right") == [
        "court",
        "court",
        "right",
        "right",
    ]
    # Words ending in ss/us/is/as are not mangled.
    assert _ConstitutionPrecisionBM25.tokenize("class basis status bias") == [
        "class",
        "basis",
        "status",
        "bias",
    ]


def test_m205_q03_and_paraphrased_constitutional_queries_find_verified_articles():
    const_ret = ConstitutionV2Retriever()
    bns_ret = BNSRetriever()
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=const_ret,
        bns_retriever=bns_ret,
    )

    res = engine.search(
        "Constitutional remedies writ jurisdiction Supreme Court",
        top_k=5,
        filters={"document_type": "constitution"},
    )
    assert res.candidates
    assert res.candidates[0].citation.provision_number == "32"
    assert res.candidates[0].citation.verified is True
    assert res.candidates[0].citation.source_reference == "constitution.pdf"
    assert all(c.citation.document_type == "constitution" for c in res.candidates)

    # Paraphrased variant without exact M205-Q03 wording also surfaces Article 32.
    res_para = engine.search(
        "supreme court writ powers for constitutional remedies",
        top_k=5,
        filters={"document_type": "constitution"},
    )
    assert any(c.citation.provision_number == "32" for c in res_para.candidates[:3])

    # topic_subheading indexing surfaces Right against Exploitation (Art 23 / 24).
    res_exp = engine.search(
        "right against exploitation",
        top_k=5,
        filters={"document_type": "constitution"},
    )
    assert any(c.citation.provision_number in {"23", "24"} for c in res_exp.candidates)


# ---------------------------------------------------------------------------
# 2. GEN-Q01 / GEN-Q03 — Cross-corpus BM25 score-scale dominance elimination
# ---------------------------------------------------------------------------


def test_cross_corpus_bm25_merge_is_invariant_to_raw_score_scale():
    class _StubConst:
        def __init__(self, score: float):
            self._score = score

        def search(self, _q: str, k: int = 5):
            return [
                {
                    "chunk_id": "const_art_21",
                    "content": "Protection of life and personal liberty according to procedure established by law.",
                    "score": self._score,
                    "metadata": {
                        "document_type": "constitution",
                        "article_number": "21",
                        "article_title": "Protection of life and personal liberty",
                        "source": "constitution.pdf",
                        "source_text_hash": "a" * 64,
                    },
                },
            ][:k]

    class _StubBns:
        def __init__(self, score: float):
            self._score = score

        def retrieve(self, _q: str, top_k: int = 5):
            return [
                {
                    "chunk_id": "bns_s225",
                    "content": "Public servant omitting to apprehend a person under sentence of law.",
                    "score": self._score,
                    "metadata": {
                        "document_type": "bns",
                        "section_number": "225",
                        "section_title": "Intentional omission to apprehend",
                        "source_file": "bns_2023_official_gazette_original.pdf",
                        "source_sha256": "b" * 64,
                    },
                },
            ][:top_k]

    # Run with normal BNS score vs absurdly inflated 1,000,000x BNS score.
    eng_normal = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConst(0.5),
        bns_retriever=_StubBns(10.0),
    )
    eng_inflated = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConst(0.5),
        bns_retriever=_StubBns(999_999.0),
    )
    query = "protection of life and personal liberty"
    r_normal = eng_normal.search(query, top_k=5)
    r_inflated = eng_inflated.search(query, top_k=5)

    assert [c.chunk_id for c in r_normal.candidates] == ["const_art_21", "bns_s225"]
    assert [c.chunk_id for c in r_inflated.candidates] == ["const_art_21", "bns_s225"]
    # Determinism across repeated runs.
    r_repeat = eng_inflated.search(query, top_k=5)
    assert [c.chunk_id for c in r_repeat.candidates] == [c.chunk_id for c in r_inflated.candidates]


def test_real_gen_q01_q02_q03_and_plural_framework_classification():
    qp = LegalQueryProcessor()
    pq_writs = qp.process("Power of High Courts to issue writs for fundamental rights")
    assert pq_writs.law_framework == "constitution"
    assert qp.process("Directive Principles of State Policy").law_framework == "constitution"

    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )

    # GEN-Q01: Constitution Article 21 ranks #1 (ahead of BNS s225).
    g1 = engine.search("equality before law and protection of life and liberty", top_k=5)
    assert g1.candidates[0].citation.document_type == "constitution"
    assert g1.candidates[0].citation.provision_number == "21"
    assert len({c.chunk_id for c in g1.candidates}) == len(g1.candidates)

    # GEN-Q02: BNS Section 351 remains #1 (no regression on BNS-dominant general query).
    g2 = engine.search("offence of criminal intimidation and threats to kill", top_k=5)
    assert g2.candidates[0].citation.document_type == "bns"
    assert g2.candidates[0].citation.provision_number == "351"

    # GEN-Q03: Constitution writ articles (32, 226) outrank BNS s226.
    g3 = engine.search("Power of High Courts to issue writs for fundamental rights", top_k=5)
    assert g3.candidates[0].citation.document_type == "constitution"
    assert g3.candidates[1].citation.document_type == "constitution"
    top_provs = [c.citation.provision_number for c in g3.candidates[:2]]
    assert "226" in top_provs


def test_single_corpus_filtered_queries_remain_isolated():
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    bns_only = engine.search(
        "Section 103 BNS punishment for murder",
        top_k=5,
        filters={"document_type": "bns"},
    )
    assert bns_only.candidates
    assert bns_only.candidates[0].citation.provision_number == "103"
    assert all(c.citation.document_type == "bns" for c in bns_only.candidates)


# ---------------------------------------------------------------------------
# 3. MISS-Q03 — IPC missing-source warning via document_type="ipc" filter
# ---------------------------------------------------------------------------


def test_ipc_warning_emitted_for_filter_and_query_text_without_affecting_other_filters():
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )

    # Explicit document_type="ipc" filter on query with NO "IPC" text token.
    r_filter = engine.search("murder punishment", top_k=5, filters={"document_type": "ipc"})
    assert r_filter.candidates == ()
    assert any("SOURCE NOT AVAILABLE" in w for w in r_filter.warnings)
    assert any("not automatically substituted" in w for w in r_filter.warnings)

    # Ordinary IPC query text (no filter) emits both temporal and SOURCE NOT AVAILABLE warnings.
    r_text = engine.search("Section 302 IPC punishment", top_k=5)
    assert r_text.candidates == ()
    assert r_text.temporal_warning is not None
    assert any("SOURCE NOT AVAILABLE" in w for w in r_text.warnings)

    # Unrelated filters do NOT emit IPC unavailable warnings.
    r_bns = engine.search("Section 103 BNS murder", top_k=5, filters={"document_type": "bns"})
    assert r_bns.candidates
    assert not any("IPC (1860) corpus is SOURCE NOT AVAILABLE" in w for w in r_bns.warnings)

    r_const = engine.search("Article 21", top_k=5, filters={"document_type": "constitution"})
    assert r_const.candidates
    assert not any("IPC (1860) corpus is SOURCE NOT AVAILABLE" in w for w in r_const.warnings)
