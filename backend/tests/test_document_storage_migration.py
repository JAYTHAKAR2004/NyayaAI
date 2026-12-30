"""Focused Alembic migration tests for M2-04 Unit 2A-3 (isolated temporary SQLite DB)."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_migration_graph_single_head_and_parent():
    cfg = _alembic_config("sqlite://")
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert heads == ["a8d3f1c9e4b2"]
    rev_m205 = script.get_revision("a8d3f1c9e4b2")
    assert rev_m205 is not None
    assert rev_m205.down_revision == "c4a9e2b7d103"
    rev = script.get_revision("c4a9e2b7d103")
    assert rev is not None
    assert rev.down_revision == "f2b5d7e8a9c1"


def test_migration_upgrade_downgrade_upgrade_on_temp_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    db_file = tmp_path / "alembic_unit_2a3.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    cfg = _alembic_config(db_url)
    monkeypatch.setattr("app.core.config.settings.DATABASE_URL", db_url)

    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert "storage_blobs" in tables
        assert "document_storage_intents" in tables
        # OD-17: no storage_blob_readers table.
        assert "storage_blob_readers" not in tables

        blob_indexes = {idx["name"] for idx in inspector.get_indexes("storage_blobs")}
        assert {
            "uq_storage_blobs_active_doc",
            "ix_storage_blobs_reserved_lease",
            "ix_storage_blobs_cleanup",
        }.issubset(blob_indexes)

        intent_indexes = {idx["name"] for idx in inspector.get_indexes("document_storage_intents")}
        assert {
            "uq_intents_upload_idempotency",
            "uq_intents_one_creator_per_blob",
            "uq_intents_one_purge_per_blob",
            "ix_intents_retention",
        }.issubset(intent_indexes)

        # Verify FK deletion behaviors.
        blob_fks = {fk["constrained_columns"][0]: fk for fk in inspector.get_foreign_keys("storage_blobs")}
        assert "document_id" not in blob_fks
        assert blob_fks["user_id"]["referred_table"] == "users"
        assert blob_fks["user_id"]["options"].get("ondelete") == "SET NULL"

        intent_fks = {
            fk["constrained_columns"][0]: fk
            for fk in inspector.get_foreign_keys("document_storage_intents")
        }
        assert "document_id" not in intent_fks
        assert intent_fks["user_id"]["referred_table"] == "users"
        assert intent_fks["user_id"]["options"].get("ondelete") == "SET NULL"
        assert intent_fks["blob_key"]["referred_table"] == "storage_blobs"
        assert intent_fks["blob_key"]["options"].get("ondelete") == "RESTRICT"

        # OD-19: confirm NO trigger exists on documents.
        with engine.connect() as conn:
            triggers = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='documents'")
            ).fetchall()
            assert triggers == []
    finally:
        engine.dispose()

    # Downgrade strictly removes only the two new tables; Phase 1 tables remain intact.
    command.downgrade(cfg, "f2b5d7e8a9c1")
    engine = create_engine(db_url)
    try:
        tables_after = set(inspect(engine).get_table_names())
        assert "storage_blobs" not in tables_after
        assert "document_storage_intents" not in tables_after
        assert {"users", "complaints", "documents"}.issubset(tables_after)
    finally:
        engine.dispose()

    # Re-upgrade cleanly.
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        tables_final = set(inspect(engine).get_table_names())
        assert {"storage_blobs", "document_storage_intents"}.issubset(tables_final)
    finally:
        engine.dispose()
