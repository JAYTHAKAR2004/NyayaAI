"""Offline Phase 2A dry-run validator for Constitution Chunker v2 indexing.

In Phase 2A, this CLI performs offline schema/scalar/batch validation ONLY.
Live ChromaDB writes and Gemini embedding calls are strictly disabled.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.v2_indexer import (
    DEFAULT_V2_COLLECTION,
    V1_PROTECTED_COLLECTION,
    prepare_dry_run_plan,
    verify_v1_embedding_provenance,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Offline dry-run validation for Constitution Chunker v2 indexing (Phase 2A)."
    )
    parser.add_argument(
        "--chunks-jsonl",
        type=Path,
        default=Path("reports/constitution_chunks_v2/chunks.jsonl"),
    )
    parser.add_argument(
        "--target-collection",
        type=str,
        default=DEFAULT_V2_COLLECTION,
    )
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--pace-seconds", type=int, default=32)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Validate offline only without connecting to ChromaDB or calling Gemini (default).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help="Blocked in Phase 2A: live indexing belongs exclusively to Phase 2B.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.execute:
        print(
            "ERROR: --execute is disabled in Stage 2 Phase 2A. "
            "No ChromaDB writes or Gemini embeddings are permitted until Phase 2B approval.",
            file=sys.stderr,
        )
        return 2

    plan = prepare_dry_run_plan(
        args.chunks_jsonl,
        target_collection=args.target_collection,
        batch_size=args.batch_size,
        pace_seconds=args.pace_seconds,
    )
    provenance_preview = verify_v1_embedding_provenance(
        v1_collection=V1_PROTECTED_COLLECTION,
        v1_collection_metadata=None,
        v1_vector_dimension=None,
        configured_provider="uninspected_offline",
        configured_model="uninspected_offline",
        configured_dimension=None,
    )

    payload = {
        "phase": "stage2_phase_2a_dry_run_only",
        "dry_run_plan": asdict(plan),
        "phase_2b_provenance_gate": asdict(provenance_preview),
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    if plan.validation_errors:
        print(
            f"Validation failed with {len(plan.validation_errors)} error(s).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

