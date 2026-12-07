"""CLI for Constitution Chunker v2 indexing dry-run validation and gated execution.

Defaults strictly to offline dry-run via `V2VectorIndexer.dry_run(...)`.
Live ChromaDB collection creation and Gemini embedding writes remain locked until
explicit approval: `--create-collection-only` / `--execute`,
`NYAYAAI_ENABLE_V2_INDEXING=true` in `os.environ`, internal
`PHASE_2B_LIVE_EXECUTION_ENABLED=True`, and `CLI_LIVE_CLIENT_WIRING_ENABLED=True`
(or injected test clients) are all required.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.v2_indexer import (
    DEFAULT_V2_COLLECTION,
    V1_PROTECTED_COLLECTION,
    verify_v1_embedding_provenance,
)
from app.rag.indexing.chroma_v2_adapter import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
    ChromaV2ClientAdapter,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    DEFAULT_V2_MODEL,
    DEFAULT_V2_PROVIDER,
    LIVE_INDEXING_ENV_VAR,
    MAX_CANARY_BATCHES,
    PHASE_2B_LIVE_EXECUTION_ENABLED,
    ChunkValidationError,
    ChromaClientProtocol,
    ConcurrentIndexingError,
    EmbeddingProviderProtocol,
    EmbeddingValidationError,
    LiveIndexingDisabledError,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    assert_live_execution_authorized,
)

# Secondary CLI gate keeping default subprocess live execution unwired until explicit rollout.
CLI_LIVE_CLIENT_WIRING_ENABLED = False


def _build_live_chroma_adapter(
    *,
    host: str,
    port: int,
    provenance: V2EmbeddingProvenance,
) -> ChromaV2ClientAdapter:
    return ChromaV2ClientAdapter(
        host=host,
        port=port,
        expected_provenance=provenance,
    )


def _build_live_embedding_service() -> EmbeddingProviderProtocol:
    from app.rag.embeddings.embedding_service import EmbeddingService

    return EmbeddingService()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Constitution Chunker v2 indexing validator and controlled execution CLI."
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
    parser.add_argument("--chroma-host", type=str, default=DEFAULT_CHROMA_HOST)
    parser.add_argument("--chroma-port", type=int, default=DEFAULT_CHROMA_PORT)
    parser.add_argument(
        "--max-batches",
        type=int,
        default=None,
        help="Optional positive integer canary batch cap (valid only with --execute).",
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Run offline validation and produce indexing plan with zero external I/O (default).",
    )
    mode_group.add_argument(
        "--create-collection-only",
        action="store_true",
        default=False,
        help="Create/verify the isolated v2 collection with zero embeddings or document writes.",
    )
    mode_group.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help=f"Attempt live indexing (requires {LIVE_INDEXING_ENV_VAR}=true and internal lock unlocked).",
    )
    return parser.parse_args(argv)


def _validate_cli_options(args: argparse.Namespace) -> str | None:
    if not isinstance(args.chroma_host, str) or not args.chroma_host.strip():
        return "--chroma-host must be a non-empty string."
    if not (1 <= int(args.chroma_port) <= 65535):
        return "--chroma-port must be between 1 and 65535."
    if args.max_batches is not None:
        if not args.execute:
            return "--max-batches is only valid with --execute."
        if args.max_batches <= 0:
            return "--max-batches must be a positive integer."
        if args.max_batches > MAX_CANARY_BATCHES:
            return f"--max-batches must not exceed {MAX_CANARY_BATCHES}."
    return None


def main(
    argv: list[str] | None = None,
    *,
    chroma_client: ChromaClientProtocol | None = None,
    embedding_service: EmbeddingProviderProtocol | None = None,
) -> int:
    args = parse_args(argv)
    option_error = _validate_cli_options(args)
    if option_error:
        print(f"ERROR: {option_error}", file=sys.stderr)
        return 2

    provenance = V2EmbeddingProvenance()
    try:
        dry_indexer = V2VectorIndexer(
            target_collection=args.target_collection,
            provenance=provenance,
            batch_size=args.batch_size,
        )
    except (UnsafeTargetCollectionError, ProvenanceValidationError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.create_collection_only:
        if args.target_collection != DEFAULT_V2_COLLECTION:
            print(
                f"ERROR: --create-collection-only requires exact target collection '{DEFAULT_V2_COLLECTION}'.",
                file=sys.stderr,
            )
            return 2

        try:
            assert_live_execution_authorized(execute=True)
        except LiveIndexingDisabledError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        if chroma_client is None and not CLI_LIVE_CLIENT_WIRING_ENABLED:
            print(
                "ERROR: Live CLI execution client wiring is not enabled; refusing to fall back to dry-run.",
                file=sys.stderr,
            )
            return 2

        try:
            active_chroma = chroma_client or _build_live_chroma_adapter(
                host=args.chroma_host.strip(),
                port=int(args.chroma_port),
                provenance=provenance,
            )
            indexer = V2VectorIndexer(
                target_collection=args.target_collection,
                provenance=provenance,
                batch_size=args.batch_size,
                chroma_client=active_chroma,
            )
            creation_result = indexer.create_v2_collection_only(execute=True)
        except (
            UnsafeTargetCollectionError,
            ProvenanceValidationError,
            ConcurrentIndexingError,
            ChromaConnectionError,
            ChromaCollectionNotFoundError,
            LiveIndexingDisabledError,
            ImportError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        payload: dict[str, Any] = {
            "phase": "phase2c_create_v2_collection_only",
            "mode": "create_collection_only",
            "live_api_used": False,
            "result": asdict(creation_result),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.execute:
        if args.target_collection != DEFAULT_V2_COLLECTION:
            print(
                f"ERROR: --execute requires exact target collection '{DEFAULT_V2_COLLECTION}'.",
                file=sys.stderr,
            )
            return 2

        try:
            assert_live_execution_authorized(execute=True)
        except LiveIndexingDisabledError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        if (chroma_client is None or embedding_service is None) and not CLI_LIVE_CLIENT_WIRING_ENABLED:
            print(
                "ERROR: Live CLI execution client wiring is not enabled; refusing to fall back to dry-run.",
                file=sys.stderr,
            )
            return 2

        try:
            active_chroma = chroma_client or _build_live_chroma_adapter(
                host=args.chroma_host.strip(),
                port=int(args.chroma_port),
                provenance=provenance,
            )
            active_emb = embedding_service or _build_live_embedding_service()
            indexer = V2VectorIndexer(
                target_collection=args.target_collection,
                provenance=provenance,
                batch_size=args.batch_size,
                chroma_client=active_chroma,
                embedding_service=active_emb,
            )
            exec_result = indexer.index_chunks(
                args.chunks_jsonl,
                execute=True,
                max_batches=args.max_batches,
            )
        except (
            FileNotFoundError,
            json.JSONDecodeError,
            UnsafeTargetCollectionError,
            ProvenanceValidationError,
            ChunkValidationError,
            EmbeddingValidationError,
            ConcurrentIndexingError,
            ChromaConnectionError,
            ChromaCollectionNotFoundError,
            LiveIndexingDisabledError,
            ImportError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        exec_payload: dict[str, Any] = {
            "phase": "phase2c_isolated_v2_execute",
            "mode": "execute_canary" if args.max_batches is not None else "execute_full",
            "result": asdict(exec_result),
        }
        print(json.dumps(exec_payload, indent=2, ensure_ascii=False))
        return 0

    try:
        dry_run_report = dry_indexer.dry_run(args.chunks_jsonl)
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

    dry_payload = {
        "phase": "phase2b_isolated_v2_dry_run",
        "mode": "dry_run",
        "live_execution_gates": {
            "cli_execute_flag_required": "--execute",
            "env_opt_in_required": f"{LIVE_INDEXING_ENV_VAR}=true",
            "phase_2b_live_execution_enabled": PHASE_2B_LIVE_EXECUTION_ENABLED,
            "cli_live_client_wiring_enabled": CLI_LIVE_CLIENT_WIRING_ENABLED,
        },
        "dry_run_report": asdict(dry_run_report),
        "v1_provenance_gate": asdict(provenance_preview),
        "v1_baseline_note": "Static pre-flight baseline figure (3072 dims, metadata=null); original v1 model remains UNKNOWN.",
    }
    print(json.dumps(dry_payload, indent=2, ensure_ascii=False))

    if dry_run_report.validation_errors:
        print(
            f"Validation failed with {len(dry_run_report.validation_errors)} error(s).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
