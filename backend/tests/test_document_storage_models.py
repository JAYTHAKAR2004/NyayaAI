"""Focused unit and isolated SQLite tests for M2-04 Unit 2A-3 storage models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.core.security import hash_password
from app.db.base import Base
import app.models  # noqa: F401
from app.models.document_storage import (
    DocumentStorageIntent,
    STORAGE_BLOB_KEY_PATTERN,
    REQUEST_FINGERPRINT_HEX_PATTERN,
    StorageBlob,
)
from app.models.user import User


def _make_blob_key(doc_id: uuid.UUID | None = None, suffix: str | None = None) -> str:
    doc_hex = (doc_id or uuid.uuid4()).hex
    rand_hex = suffix or uuid.uuid4().hex
    return f"objects/{doc_hex[:2]}/{doc_hex[2:4]}/{doc_hex}_{rand_hex}.enc"


def _make_sqlite_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _seed_user(db) -> User:
    user = User(
        full_name="Storage Model Tester",
        email=f"storage-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _make_blob(
    *,
    doc_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    blob_key: str | None = None,
    staging_dir_id: uuid.UUID | None = None,
    state: str = "RESERVED",
    lease_expires_at: datetime | None = ...,  # type: ignore[assignment]
    purged_at: datetime | None = None,
    quarantine_reason: str | None = None,
) -> StorageBlob:
    resolved_doc = doc_id or uuid.uuid4()
    if lease_expires_at is ...:
        lease_expires_at = (
            datetime.now(timezone.utc) + timedelta(minutes=5)
            if state == "RESERVED"
            else None
        )
    return StorageBlob(
        blob_key=blob_key or _make_blob_key(resolved_doc),
        document_id=resolved_doc,
        user_id=user_id,
        staging_dir_id=staging_dir_id or uuid.uuid4(),
        state=state,
        lease_expires_at=lease_expires_at,
        purged_at=purged_at,
        quarantine_reason=quarantine_reason,
    )


def test_metadata_registration_foreign_keys_and_no_unapproved_tables():
    assert "storage_blobs" in Base.metadata.tables
    assert "document_storage_intents" in Base.metadata.tables
    # OD-17: Option A — no storage_blob_readers table.
    assert "storage_blob_readers" not in Base.metadata.tables

    blobs_table = Base.metadata.tables["storage_blobs"]
    intents_table = Base.metadata.tables["document_storage_intents"]

    # Deliberately NO foreign key to documents on either table.
    assert len(blobs_table.c.document_id.foreign_keys) == 0
    assert len(intents_table.c.document_id.foreign_keys) == 0

    # I5: user_id MUST be nullable and ON DELETE SET NULL (never CASCADE).
    for table in (blobs_table, intents_table):
        assert table.c.user_id.nullable is True
        user_fks = list(table.c.user_id.foreign_keys)
        assert len(user_fks) == 1
        assert user_fks[0].target_fullname == "users.id"
        assert user_fks[0].ondelete == "SET NULL"

    # blob_key FK on document_storage_intents MUST be ON DELETE RESTRICT.
    blob_fks = list(intents_table.c.blob_key.foreign_keys)
    assert len(blob_fks) == 1
    assert blob_fks[0].target_fullname == "storage_blobs.blob_key"
    assert blob_fks[0].ondelete == "RESTRICT"

    # PostgreSQL DDL includes exact regex CHECKs and partial unique index WHERE clauses.
    pg_dialect = postgresql.dialect()
    pg_blobs_ddl = str(CreateTable(blobs_table).compile(dialect=pg_dialect))
    pg_intents_ddl = str(CreateTable(intents_table).compile(dialect=pg_dialect))
    assert f"blob_key ~ '{STORAGE_BLOB_KEY_PATTERN}'" in pg_blobs_ddl
    assert f"request_fingerprint ~ '{REQUEST_FINGERPRINT_HEX_PATTERN}'" in pg_intents_ddl

    blob_indexes = {idx.name: idx for idx in blobs_table.indexes}
    assert blob_indexes["uq_storage_blobs_active_doc"].unique is True
    assert str(blob_indexes["uq_storage_blobs_active_doc"].dialect_options["postgresql"]["where"]) == "state = 'ACTIVE'"
    assert "ix_storage_blobs_reserved_lease" in blob_indexes
    assert "ix_storage_blobs_cleanup" in blob_indexes

    intent_indexes = {idx.name: idx for idx in intents_table.indexes}
    assert intent_indexes["uq_intents_upload_idempotency"].unique is True
    assert intent_indexes["uq_intents_one_creator_per_blob"].unique is True
    assert intent_indexes["uq_intents_one_purge_per_blob"].unique is True
    assert "ix_intents_retention" in intent_indexes


def test_storage_blob_constraints_and_active_uniqueness():
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc_id = uuid.uuid4()

            # Valid ACTIVE blob
            active = _make_blob(doc_id=doc_id, user_id=user.id, state="ACTIVE")
            db.add(active)
            db.commit()
            assert "StorageBlob(" in repr(active)
            assert active.blob_key not in repr(active)

            # Second ACTIVE blob for the same document_id is rejected
            dup_active = _make_blob(doc_id=doc_id, user_id=user.id, state="ACTIVE")
            db.add(dup_active)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # RESERVED blob for the same document_id (e.g., rotation candidate) IS allowed
            candidate = _make_blob(doc_id=doc_id, user_id=user.id, state="RESERVED")
            db.add(candidate)
            db.commit()

            # Invalid blob_key format, states, lease, purged_at, and quarantine_reason checks
            now = datetime.now(timezone.utc)
            invalid_blobs = [
                _make_blob(blob_key="bad/path.enc"),
                _make_blob(blob_key=_make_blob_key().upper()),
                _make_blob(state="UNKNOWN"),
                _make_blob(state="RESERVED", lease_expires_at=None),
                _make_blob(state="PURGED", purged_at=None),
                _make_blob(state="ACTIVE", purged_at=now),
                _make_blob(state="QUARANTINED", quarantine_reason=None),
            ]
            for bad in invalid_blobs:
                db.add(bad)
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()

            # Duplicate staging_dir_id rejected
            dup_staging = _make_blob(staging_dir_id=active.staging_dir_id, state="CLEANUP_PENDING")
            db.add(dup_staging)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()


def test_intent_constraints_history_separation_and_user_deletion_safety():
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc_id = uuid.uuid4()
            blob = _make_blob(doc_id=doc_id, user_id=user.id, state="CLEANUP_PENDING")
            db.add(blob)
            db.flush()

            idem_key = uuid.uuid4()
            fp = "a" * 64
            upload_intent = DocumentStorageIntent(
                kind="UPLOAD",
                user_id=user.id,
                document_id=doc_id,
                blob_key=blob.blob_key,
                idempotency_key=idem_key,
                request_fingerprint=fp,
                state="COMMITTED",
            )
            # I4: UPLOAD/COMMITTED + PURGE/CLEANUP_PENDING for the same blob_key is valid.
            purge_intent = DocumentStorageIntent(
                kind="PURGE",
                user_id=user.id,
                document_id=doc_id,
                blob_key=blob.blob_key,
                idempotency_key=None,
                state="CLEANUP_PENDING",
            )
            db.add_all([upload_intent, purge_intent])
            db.commit()

            # Duplicate PURGE intent for same blob rejected
            db.add(
                DocumentStorageIntent(
                    kind="PURGE",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    state="CLEANUP_PENDING",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Duplicate creator intent (ROTATION alongside UPLOAD) for same blob rejected
            db.add(
                DocumentStorageIntent(
                    kind="ROTATION",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    state="RESERVED",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Duplicate active (user_id, idempotency_key) rejected
            other_blob = _make_blob(doc_id=uuid.uuid4(), user_id=user.id, state="RESERVED")
            db.add(other_blob)
            db.flush()
            db.add(
                DocumentStorageIntent(
                    kind="UPLOAD",
                    user_id=user.id,
                    document_id=other_blob.document_id,
                    blob_key=other_blob.blob_key,
                    idempotency_key=idem_key,
                    state="RESERVED",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Illegal (kind, state) and fingerprint/idempotency/quarantine checks
            bad_intents = [
                DocumentStorageIntent(
                    kind="PURGE",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    state="RESERVED",
                ),
                DocumentStorageIntent(
                    kind="PURGE",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    state="COMMITTED",
                ),
                DocumentStorageIntent(
                    kind="UPLOAD",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    idempotency_key=None,
                    state="RESERVED",
                ),
                DocumentStorageIntent(
                    kind="PURGE",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    idempotency_key=uuid.uuid4(),
                    state="CLEANUP_PENDING",
                ),
                DocumentStorageIntent(
                    kind="UPLOAD",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    idempotency_key=uuid.uuid4(),
                    request_fingerprint="NOT_HEX",
                    state="DONE",
                ),
                DocumentStorageIntent(
                    kind="UPLOAD",
                    user_id=user.id,
                    document_id=doc_id,
                    blob_key=blob.blob_key,
                    idempotency_key=uuid.uuid4(),
                    state="QUARANTINED",
                    quarantine_reason=None,
                ),
            ]
            for bad in bad_intents:
                db.add(bad)
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()

            # ON DELETE RESTRICT prevents deleting storage_blobs while intents reference it
            with pytest.raises(IntegrityError):
                db.execute(
                    text("DELETE FROM storage_blobs WHERE blob_key = :k"),
                    {"k": blob.blob_key},
                )
                db.commit()
            db.rollback()

            # I5: Deleting user via SQL preserves storage_blobs & intents with user_id = NULL
            blob_key = blob.blob_key
            upload_id = upload_intent.id
            purge_id = purge_intent.id
            db.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user.id.hex})
            db.commit()
            db.expire_all()

            kept_blob = db.get(StorageBlob, blob_key)
            kept_upload = db.get(DocumentStorageIntent, upload_id)
            kept_purge = db.get(DocumentStorageIntent, purge_id)
            assert kept_blob is not None and kept_blob.user_id is None
            assert kept_upload is not None and kept_upload.user_id is None
            assert kept_purge is not None and kept_purge.user_id is None

            # Non-terminal UPLOAD intent with user_id=NULL may have idempotency_key scrubbed
            scrubbed_blob = _make_blob(doc_id=uuid.uuid4(), user_id=None, state="CLEANUP_PENDING")
            db.add(scrubbed_blob)
            db.flush()
            db.add(
                DocumentStorageIntent(
                    kind="UPLOAD",
                    user_id=None,
                    document_id=scrubbed_blob.document_id,
                    blob_key=scrubbed_blob.blob_key,
                    idempotency_key=None,
                    state="CLEANUP_PENDING",
                )
            )
            db.commit()

            # Retention order: deleting intents first allows deleting the blob cleanly
            db.execute(
                text("DELETE FROM document_storage_intents WHERE blob_key = :k"),
                {"k": blob_key},
            )
            db.execute(
                text("DELETE FROM storage_blobs WHERE blob_key = :k"),
                {"k": blob_key},
            )
            db.commit()
            assert db.get(StorageBlob, blob_key) is None
    finally:
        engine.dispose()
