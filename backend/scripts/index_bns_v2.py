"""CLI wrapper for BNS 2023 vector indexing dry-run validation and gated execution (M2-06.1).

Design guarantees:
- Reuses `convert_bns_chunks_to_v2()`, `load_bns_chunks_jsonl()`,
  `BnsChromaV2ClientAdapter`, and `V2VectorIndexer` directly (zero duplication).
- Targets ONLY `nyayaai_bns_2023_v1`; refuses protected v1 (`nyayaai_legal_documents`),
  Constitution v2 (`nyayaai_constitution_v2`), or any other collection name.
- Preserves `V2VectorIndexer` idempotency (skips already-indexed canary/existing IDs),
  exponential retry/backoff, pacing, embedding validation, and atomic `_ProcessFileLock`.
- Defaults strictly to `--dry-run` (zero Gemini or ChromaDB I/O).
- Keeps all live execution gates locked:
  `PHASE_2B_LIVE_EXECUTION_ENABLED=False`, `BNS_CLI_LIVE_CLIENT_WIRING_ENABLED=False`,
  and `NYAYAAI_ENABLE_V2_INDEXING` required in `os.environ`.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_V2_COLLECTION,
    BnsChromaV2ClientAdapter,
    BnsSchemaValidationError,
    build_bns_v2_provenance,
    convert_bns_chunks_to_v2,
    load_bns_chunks_jsonl,
    validate_bns_target_collection,
)
from app.rag.indexing.chroma_v2_adapter import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
)
from app.rag.indexing.v2_vector_indexer import (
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
    V2CollectionCreationResult,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    _ProcessFileLock,
    assert_live_execution_authorized,
)

# Secondary CLI gate keeping default subprocess live execution unwired until explicit rollout.
BNS_CLI_LIVE_CLIENT_WIRING_ENABLED = False
DEFAULT_BNS_CHUNKS_PATH = Path("data/legal_corpus/bns/bns_chunks.jsonl")
DEFAULT_BNS_SOURCE_SHA256 = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
DEFAULT_BNS_BATCH_SIZE = 50
DEFAULT_BNS_PACE_SECONDS = 32.0
DEFAULT_BNS_MAX_RETRIES = 5


def _build_live_bns_chroma_adapter(
    *,
    host: str,
    port: int,
    provenance: V2EmbeddingProvenance,
) -> BnsChromaV2ClientAdapter:
    return BnsChromaV2ClientAdapter(
        host=host,
        port=port,
        expected_provenance=provenance,
    )


def _build_live_embedding_service() -> EmbeddingProviderProtocol:
    from app.rag.embeddings.embedding_service import EmbeddingService

    return EmbeddingService()


def _create_bns_collection_only(
    *,
    chroma_client: Any,
    target_collection: str,
    provenance: V2EmbeddingProvenance,
    lock_file: Path,
) -> V2CollectionCreationResult:
    """Create or verify `nyayaai_bns_2023_v1` with zero embeddings or writes."""
    target = validate_bns_target_collection(target_collection)
    with _ProcessFileLock(lock_file):
        existing_items = chroma_client.list_collections()
        existing_names = {
            item if isinstance(item, str) else getattr(item, "name", "")
            for item in existing_items
        }
        already_existed = target in existing_names
        created = False

        if already_existed:
            collection = chroma_client.get_collection(
                target,
                validate_provenance=True,
                check_sample_dimension=True,
            )
        else:
            try:
                collection = chroma_client.create_collection(
                    target,
                    metadata=provenance.to_collection_metadata(),
                )
                created = True
            except Exception as exc:
                err_text = f"{type(exc).__name__} {exc}".lower()
                if "already exists" in err_text or "unique" in err_text:
                    already_existed = True
                    created = False
                    collection = chroma_client.get_collection(
                        target,
                        validate_provenance=True,
                        check_sample_dimension=True,
                    )
                else:
                    raise

        persisted_metadata = getattr(collection, "metadata", None)
        if not isinstance(persisted_metadata, dict):
            raise ProvenanceValidationError(
                "Persisted BNS collection metadata missing after creation check."
            )
        return V2CollectionCreationResult(
            target_collection=target,
            created=created,
            already_existed=already_existed,
            existing_count=int(collection.count()),
            collection_metadata=dict(persisted_metadata),
            executed=True,
        )


def _load_and_convert_bns_chunks(
    chunks_jsonl: Path,
    *,
    expected_source_sha256: str | None,
) -> list[dict[str, Any]]:
    raw_chunks = load_bns_chunks_jsonl(chunks_jsonl)
    return convert_bns_chunks_to_v2(
        raw_chunks,
        expected_source_sha256=expected_source_sha256,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="BNS 2023 vector indexing validator and gated execution CLI (nyayaai_bns_2023_v1)."
    )
    parser.add_argument(
        "--chunks-jsonl",
        type=Path,
        default=DEFAULT_BNS_CHUNKS_PATH,
    )
    parser.add_argument(
        "--target-collection",
        type=str,
        default=DEFAULT_BNS_V2_COLLECTION,
    )
    parser.add_argument(
        "--expected-source-sha256",
        type=str,
        default=DEFAULT_BNS_SOURCE_SHA256,
    )
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BNS_BATCH_SIZE)
    parser.add_argument("--pace-seconds", type=float, default=DEFAULT_BNS_PACE_SECONDS)
    parser.add_argument("--max-retries", type=int, default=DEFAULT_BNS_MAX_RETRIES)
    parser.add_argument("--lock-file", type=Path, default=None)
    parser.add_argument("--chroma-host", type=str, default=DEFAULT_CHROMA_HOST)
    parser.add_argument("--chroma-port", type=int, default=DEFAULT_CHROMA_PORT)
    parser.add_argument(
        "--max-batches",
        type=int,
        default=None,
        help="Optional positive integer batch cap (valid only with --execute).",
    )
    parser.add_argument(
        "--already-indexed-count",
        type=int,
        default=0,
        help="Informational count for dry-run remaining-chunk planning only (e.g. 50 for canary).",
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Run offline validation and produce BNS indexing plan with zero external I/O (default).",
    )
    mode_group.add_argument(
        "--create-collection-only",
        action="store_true",
        default=False,
        help="Create/verify isolated nyayaai_bns_2023_v1 with zero embeddings or document writes.",
    )
    mode_group.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help=f"Attempt live BNS indexing (requires {LIVE_INDEXING_ENV_VAR}=true and internal lock unlocked).",
    )
    return parser.parse_args(argv)


def _validate_cli_options(args: argparse.Namespace) -> str | None:
    if not isinstance(args.chroma_host, str) or not args.chroma_host.strip():
        return "--chroma-host must be a non-empty string."
    if not (1 <= int(args.chroma_port) <= 65535):
        return "--chroma-port must be between 1 and 65535."
    if args.already_indexed_count < 0:
        return "--already-indexed-count must be >= 0."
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
    chroma_client: ChromaClientProtocol | Any | None = None,
    embedding_service: EmbeddingProviderProtocol | None = None,
) -> int:
    args = parse_args(argv)
    option_error = _validate_cli_options(args)
    if option_error:
        print(f"ERROR: {option_error}", file=sys.stderr)
        return 2

    provenance = build_bns_v2_provenance()
    try:
        target = validate_bns_target_collection(args.target_collection)
        lock_file = args.lock_file or (
            Path(tempfile.gettempdir()) / f"nyayaai_v2_index_{target}.lock"
        )
        dry_indexer = V2VectorIndexer(
            target_collection=target,
            provenance=provenance,
            batch_size=args.batch_size,
            pace_seconds=args.pace_seconds,
            max_retries=args.max_retries,
            lock_file=lock_file,
        )
    except (UnsafeTargetCollectionError, ProvenanceValidationError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    expected_sha = (args.expected_source_sha256 or "").strip() or None

    if args.create_collection_only:
        try:
            assert_live_execution_authorized(execute=True)
        except LiveIndexingDisabledError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        if chroma_client is None and not BNS_CLI_LIVE_CLIENT_WIRING_ENABLED:
            print(
                "ERROR: Live BNS CLI execution client wiring is not enabled; refusing to fall back to dry-run.",
                file=sys.stderr,
            )
            return 2

        try:
            active_chroma = chroma_client or _build_live_bns_chroma_adapter(
                host=args.chroma_host.strip(),
                port=int(args.chroma_port),
                provenance=provenance,
            )
            creation_result = _create_bns_collection_only(
                chroma_client=active_chroma,
                target_collection=target,
                provenance=provenance,
                lock_file=lock_file,
            )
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
            "phase": "m2061_bns_create_collection_only",
            "mode": "create_collection_only",
            "live_api_used": False,
            "result": asdict(creation_result),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.execute:
        try:
            assert_live_execution_authorized(execute=True)
        except LiveIndexingDisabledError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        if (chroma_client is None or embedding_service is None) and not BNS_CLI_LIVE_CLIENT_WIRING_ENABLED:
            print(
                "ERROR: Live BNS CLI execution client wiring is not enabled; refusing to fall back to dry-run.",
                file=sys.stderr,
            )
            return 2

        try:
            converted = _load_and_convert_bns_chunks(
                args.chunks_jsonl,
                expected_source_sha256=expected_sha,
            )
            active_chroma = chroma_client or _build_live_bns_chroma_adapter(
                host=args.chroma_host.strip(),
                port=int(args.chroma_port),
                provenance=provenance,
            )
            active_emb = embedding_service or _build_live_embedding_service()
            indexer = V2VectorIndexer(
                target_collection=target,
                provenance=provenance,
                batch_size=args.batch_size,
                pace_seconds=args.pace_seconds,
                max_retries=args.max_retries,
                lock_file=lock_file,
                chroma_client=active_chroma,
                embedding_service=active_emb,
            )
            exec_result = indexer.index_chunks(
                converted,
                execute=True,
                max_batches=args.max_batches,
            )
        except (
            FileNotFoundError,
            json.JSONDecodeError,
            BnsSchemaValidationError,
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
            "phase": "m2061_bns_v2_execute",
            "mode": "execute_capped" if args.max_batches is not None else "execute_full",
            "result": asdict(exec_result),
        }
        print(json.dumps(exec_payload, indent=2, ensure_ascii=False))
        return 0

    try:
        converted = _load_and_convert_bns_chunks(
            args.chunks_jsonl,
            expected_source_sha256=expected_sha,
        )
        dry_run_report = dry_indexer.dry_run(converted)
    except (FileNotFoundError, json.JSONDecodeError, BnsSchemaValidationError, ValueError) as exc:
        print(f"ERROR: Failed to read or validate BNS chunks JSONL ({args.chunks_jsonl}): {exc}", file=sys.stderr)
        return 2

    remaining_est = max(0, dry_run_report.input_chunk_count - args.already_indexed_count)
    remaining_batches = (
        (remaining_est + args.batch_size - 1) // args.batch_size
        if remaining_est > 0
        else 0
    )

    dry_payload = {
        "phase": "m2061_bns_v2_dry_run",
        "mode": "dry_run",
        "live_execution_gates": {
            "cli_execute_flag_required": "--execute",
            "env_opt_in_required": f"{LIVE_INDEXING_ENV_VAR}=true",
            "phase_2b_live_execution_enabled": PHASE_2B_LIVE_EXECUTION_ENABLED,
            "bns_cli_live_client_wiring_enabled": BNS_CLI_LIVE_CLIENT_WIRING_ENABLED,
        },
        "planning": {
            "assumed_already_indexed_count": args.already_indexed_count,
            "estimated_remaining_chunks": remaining_est,
            "estimated_remaining_batches": remaining_batches,
            "batch_size": args.batch_size,
            "pace_seconds": args.pace_seconds,
            "max_retries": args.max_retries,
        },
        "dry_run_report": asdict(dry_run_report),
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
