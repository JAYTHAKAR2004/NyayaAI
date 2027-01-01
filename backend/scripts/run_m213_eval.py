"""Reproducible offline deterministic evaluation runner for M2-13 Advanced Legal AI.

Separates:
- A. Offline deterministic evaluation (multilingual detection, follow-up resolution,
     ambiguous clarification, IPC abstention, BM25 baseline link).
- B. Mocked LLM evaluation (tracked in pytest suite `test_m213_advanced_legal_ai.py`).
- C. Live provider evaluation (NOT RUN — requires separate Gemini authorization).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.contextual_followup import ContextualFollowUpResolver
from app.rag.multilingual import analyze_multilingual_query
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine


def run_evaluation() -> dict[str, object]:
    ml_cases = [
        ("What does Article 21 protect?", "en", ("21",), ()),
        ("अनुच्छेद २१ जीवन और व्यक्तिगत स्वतंत्रता", "hi", ("21",), ()),
        ("અનુચ્છેદ ૩૨ બંધારણીય ઉપચાર", "gu", ("32",), ()),
        ("Explain Section 103 BNS हत्या punishment", "mixed", (), ("103",)),
    ]
    ml_passed = 0
    ml_details = []
    for q, exp_lang, exp_arts, exp_secs in ml_cases:
        res = analyze_multilingual_query(q)
        ok = (
            res.detected_language == exp_lang
            and res.article_numbers == exp_arts
            and res.section_numbers == exp_secs
        )
        if ok:
            ml_passed += 1
        ml_details.append({"query": q, "detected": res.detected_language, "arts": list(res.article_numbers), "secs": list(res.section_numbers), "pass": ok})

    followup_cases = [
        ("What are its important exceptions?", [{"role": "user", "content": "Explain Article 21"}], "resolved", False),
        ("Explain its applicability.", [{"role": "user", "content": "Compare Article 21 and Section 103 BNS"}], "needs_clarification", True),
        ("Explain its applicability.", [], "no_prior_context", True),
        ("What is Article 14?", [{"role": "user", "content": "Explain Article 21"}], "explicit", False),
    ]
    fu_passed = 0
    fu_details = []
    for q, hist, exp_status, exp_clarify in followup_cases:
        res = ContextualFollowUpResolver.resolve(q, hist)
        ok = res.resolution_status == exp_status and res.needs_clarification == exp_clarify
        if ok:
            fu_passed += 1
        fu_details.append({"query": q, "status": res.resolution_status, "needs_clarification": res.needs_clarification, "pass": ok})

    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    ipc_res = engine.search("What is the punishment under Section 302 IPC?", filters={"document_type": "ipc"}, top_k=5)
    ipc_abstained = len(ipc_res.candidates) == 0 and any("IPC" in w for w in ipc_res.warnings)

    m207_path = BACKEND_ROOT / "reports/m207_hybrid_rag_eval_results.json"
    m207_baseline = None
    if m207_path.is_file():
        data = json.loads(m207_path.read_text(encoding="utf-8"))
        m207_baseline = data.get("summary") or data.get("bm25_only") or {"source": str(m207_path.name)}

    result = {
        "milestone": "M2-13",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "evaluation_tiers": {
            "offline_deterministic": {
                "multilingual_detection_accuracy": round(ml_passed / len(ml_cases), 4),
                "multilingual_passed": ml_passed,
                "multilingual_total": len(ml_cases),
                "multilingual_details": ml_details,
                "followup_resolution_accuracy": round(fu_passed / len(followup_cases), 4),
                "followup_passed": fu_passed,
                "followup_total": len(followup_cases),
                "followup_details": fu_details,
                "ipc_missing_source_abstention": ipc_abstained,
            },
            "mocked_llm": {
                "suite": "backend/tests/test_m213_advanced_legal_ai.py",
                "note": "Executed separately via pytest; zero live Gemini calls.",
            },
            "live_provider": {
                "status": "NOT_RUN",
                "reason": "Live Gemini API calls are not authorized in M2-13.",
            },
        },
        "m207_bm25_baseline_reference": m207_baseline,
    }
    out_path = BACKEND_ROOT / "reports/m213_advanced_eval_results.json"
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), indent=2, ensure_ascii=False))
