"""CLI for Constitution Chunker v2 indexing dry-run validation and gated execution.

Defaults strictly to offline dry-run via `V2VectorIndexer.dry_run(...)`.
Live Gemini embedding generation and ChromaDB writes remain locked until explicit
approval; `--execute`, `NYAYAAI_ENABLE_V2_INDEXING=true` in os.environ, internal
`PHASE_2B_LIVE_EXECUTION_ENABLED`, and live client wiring are all required.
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
    verify_v1_embedding_provenance,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    DEFAULT_V2_MODEL,
    DEFAULT_V2_PROVIDER,
    LIVE_INDEXING_ENV_VAR,
    PHASE_2B_LIVE_EXECUTION_ENABLED,
    LiveIndexingDisabledError,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    assert_live_execution_authorized,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Offline dry-run validator for Constitution Chunker v2 indexing."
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

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Run offline validation and produce indexing plan with zero external I/O (default).",
    )
    mode_group.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help=f"Attempt live indexing (requires {LIVE_INDEXING_ENV_VAR}=true and internal lock unlocked).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        indexer = V2VectorIndexer(
            target_collection=args.target_collection,
            provenance=V2EmbeddingProvenance(),
            batch_size=args.batch_size,
        )
    except (UnsafeTargetCollectionError, ProvenanceValidationError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.execute:
        try:
            assert_live_execution_authorized(execute=True)
        except LiveIndexingDisabledError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        # Never silently fall through to dry-run if --execute is requested without live wiring.
        print(
            "ERROR: Live CLI execution client wiring is not enabled; refusing to fall back to dry-run.",
            file=sys.stderr,
        )
        return 2

    try:
        dry_run_report = indexer.dry_run(args.chunks_jsonl)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: Failed to read or validate chunks JSONL ({args.chunks_jsonl}): {exc}", file=sys.stderr)
        return 2

    provenance_preview = verify_v1_embedding_provenance(
        v1_collection=V1_PROTECTED_COLLECTION,
        v1_collection_metadata=None,
        v1_vector_dimension=DEFAULT_V2_DIMENSION,
        configured_provider=DEFAULT_V2_PROVIDER,
        configured_model=DEFAULT_V2_MODEL,
        configured_dimension=DEFAULT_V2_DIMENSION,
    )

    payload = {
        "phase": "phase2b_isolated_v2_dry_run",
        "live_execution_gates": {
            "cli_execute_flag_required": "--execute",
            "env_opt_in_required": f"{LIVE_INDEXING_ENV_VAR}=true",
            "phase_2b_live_execution_enabled": PHASE_2B_LIVE_EXECUTION_ENABLED,
        },
        "dry_run_report": asdict(dry_run_report),
        "v1_provenance_gate": asdict(provenance_preview),
        "v1_baseline_note": "Static pre-flight baseline figure (3072 dims, metadata=null); original v1 model remains UNKNOWN.",
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    if dry_run_report.validation_errors:
        print(
            f"Validation failed with {len(dry_run_report.validation_errors)} error(s).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
