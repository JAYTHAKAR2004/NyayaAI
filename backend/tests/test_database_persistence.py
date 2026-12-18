"""Offline database persistence, Alembic migration, and cross-user isolation tests."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.models  # noqa: F401
from app.core.security import hash_password
from app.db.base import Base
from app.models.complaint import Complaint
from app.models.conversation import (
    Conversation,
    LegalAssessmentRecord,
    Message,
    MessageCitation,
)
from app.models.legal_provision import LegalProvision
from app.models.user import User
from app.services import (
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    ConversationService,
    ConversationValidationError,
    StructuredCitation,
)


@pytest.fixture
def db_session() -> Session:
    """Isolated in-memory SQLite session with foreign-key enforcement enabled."""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _create_user(db: Session, *, email: str, full_name: str = "Test Citizen") -> User:
    user = User(
        full_name=full_name,
        email=email,
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create_complaint(db: Session, *, user_id: uuid.UUID, title: str = "Salary non-payment") -> Complaint:
    complaint = Complaint(
        user_id=user_id,
        title=title,
        description="Employer has withheld three months of earned salary despite written requests.",
        category="Employment & Labour",
        status="draft",
    )
    db.add(complaint)
    db.commit()
    db.refresh(complaint)
    return complaint


def _sample_citation() -> StructuredCitation:
    return StructuredCitation(
        source_id="const_v2_e3062f6f1011bdc6ea1a8db5",
        source="constitution.pdf",
        unit_type="article",
        article_number="21",
        article_title="Protection of life and personal liberty",
        part_number="III",
        part_title="FUNDAMENTAL RIGHTS",
        schedule_number=None,
        appendix_number=None,
        clause_paths=[],
        pdf_start_page=42,
        pdf_end_page=42,
        printed_page_range="11",
        provision_status="active",
        is_synthetic=False,
        retrieval_channels=["bm25"],
        bm25_rank=1,
        bm25_score=5.515,
        vector_rank=None,
        vector_score=None,
        rrf_score=0.01639344,
        excerpt="21. Protection of life and personal liberty.",
    )


# ---------------------------------------------------------------------------
# 1. Schema Registration & Core Persistence
# ---------------------------------------------------------------------------


def test_all_expected_tables_registered_on_base_metadata(db_session: Session) -> None:
    inspector = inspect(db_session.get_bind())
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "complaints",
        "legal_provisions",
        "conversations",
        "messages",
        "legal_assessments",
        "message_citations",
    }.issubset(tables)


def test_persist_conversation_messages_citations_assessment_and_relationships(
    db_session: Session,
) -> None:
    user = _create_user(db_session, email="alice@example.com", full_name="Alice")
    complaint = _create_complaint(db_session, user_id=user.id)
    provision = LegalProvision(
        law_name="Constitution of India",
        provision_number="Article 21",
        title="Protection of life and personal liberty",
        provision_type="article",
        legal_text="No person shall be deprived of his life or personal liberty except according to procedure established by law.",
    )
    db_session.add(provision)
    db_session.commit()
    db_session.refresh(provision)

    conv = ConversationService.create_conversation(
        db_session,
        user_id=user.id,
        module="complaint",
        title="Wage dispute intake",
        language="en",
        linked_complaint_id=complaint.id,
        case_information={"case_category": "Employment", "stage": "initial_complaint"},
    )

    user_msg = ConversationService.add_user_message(
        db_session,
        conversation_id=conv.id,
        user_id=user.id,
        content="My employer stopped paying wages and threatened me.",
        stage="initial_complaint",
    )
    assert user_msg.role == "user"

    structured_cit = _sample_citation()
    dict_cit = {
        "source_id": "prov_art_21",
        "source": "constitution.pdf",
        "legal_provision_id": str(provision.id),
        "article_number": "21",
        "article_title": "Protection of life and personal liberty",
        "excerpt": "Protection of life and personal liberty.",
        "rrf_score": 0.015,
    }
    assistant_msg = ConversationService.add_assistant_turn(
        db_session,
        conversation_id=conv.id,
        user_id=user.id,
        content="Here is preliminary legal information based on retrieved provisions.",
        stage="preliminary_assessment",
        is_emergency=False,
        metadata_json={"retrieval_mode": "bm25_only"},
        citations=[structured_cit, dict_cit],
        assessment={
            "assessment_type": "complaint",
            "summary": "Preliminary wage-dispute legal information.",
            "is_emergency": False,
            "case_information": {"case_category": "Employment", "stage": "preliminary_assessment"},
            "provisions": [{"law": "Constitution", "article": "21"}],
            "recommended_next_steps": ["Consult a qualified advocate", "Preserve salary slips"],
            "limitations": ["Dense vector coverage partial (50/801)."],
            "structured_payload": {"has_sufficient_context": True},
        },
        updated_case_information={"case_category": "Employment", "stage": "preliminary_assessment"},
        complaint_id=complaint.id,
    )

    # Verify persistence and ORM relationships
    reloaded = ConversationService.get_user_conversation(
        db_session,
        conversation_id=conv.id,
        user_id=user.id,
        load_messages=True,
    )
    assert len(reloaded.messages) == 2
    assert reloaded.linked_complaint_id == complaint.id
    assert reloaded.case_information == {"case_category": "Employment", "stage": "preliminary_assessment"}
    assert reloaded.user.email == "alice@example.com"
    assert complaint.conversations[0].id == conv.id

    stored_assistant = reloaded.messages[1]
    assert stored_assistant.id == assistant_msg.id
    assert len(stored_assistant.citations) == 2
    assert stored_assistant.citations[0].source_id == "const_v2_e3062f6f1011bdc6ea1a8db5"
    assert stored_assistant.citations[0].pdf_start_page == 42
    assert stored_assistant.citations[0].citation_metadata["bm25_rank"] == 1
    assert stored_assistant.citations[1].legal_provision_id == provision.id
    assert provision.citations[0].id == stored_assistant.citations[1].id

    assert stored_assistant.assessment is not None
    assert stored_assistant.assessment.summary == "Preliminary wage-dispute legal information."
    assert stored_assistant.assessment.complaint_id == complaint.id
    assert len(user.conversations) == 1
    assert len(user.legal_assessments) == 1
    assert len(user.citations) == 2


# ---------------------------------------------------------------------------
# 2. Cross-User Ownership & Isolation Enforcement
# ---------------------------------------------------------------------------


def test_cross_user_isolation_blocks_all_unauthorized_access(db_session: Session) -> None:
    alice = _create_user(db_session, email="alice.iso@example.com", full_name="Alice")
    bob = _create_user(db_session, email="bob.iso@example.com", full_name="Bob")

    alice_complaint = _create_complaint(db_session, user_id=alice.id, title="Alice complaint")
    alice_conv = ConversationService.create_conversation(
        db_session,
        user_id=alice.id,
        module="constitution",
        title="Alice Article 21 session",
        language="en",
    )
    ConversationService.add_user_message(
        db_session,
        conversation_id=alice_conv.id,
        user_id=alice.id,
        content="Explain Article 21",
    )
    alice_assistant = ConversationService.add_assistant_turn(
        db_session,
        conversation_id=alice_conv.id,
        user_id=alice.id,
        content="Article 21 explanation",
        citations=[_sample_citation()],
        assessment={
            "assessment_type": "constitution",
            "summary": "Article 21 summary",
        },
    )
    alice_assessment_id = alice_assistant.assessment.id

    bob_conv = ConversationService.create_conversation(
        db_session,
        user_id=bob.id,
        module="constitution",
        title="Bob Article 19 session",
    )

    # List isolation
    alice_list = ConversationService.list_user_conversations(db_session, user_id=alice.id)
    bob_list = ConversationService.list_user_conversations(db_session, user_id=bob.id)
    assert [c.id for c in alice_list] == [alice_conv.id]
    assert [c.id for c in bob_list] == [bob_conv.id]

    # Bob cannot read, append, update, view citations/assessment, link complaint, or delete Alice's records
    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.get_user_conversation(db_session, conversation_id=alice_conv.id, user_id=bob.id)

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.get_conversation_messages(db_session, conversation_id=alice_conv.id, user_id=bob.id)

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.add_user_message(
            db_session,
            conversation_id=alice_conv.id,
            user_id=bob.id,
            content="Injected turn",
        )

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.add_assistant_turn(
            db_session,
            conversation_id=alice_conv.id,
            user_id=bob.id,
            content="Injected assistant",
        )

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.update_conversation_case_info(
            db_session,
            conversation_id=alice_conv.id,
            user_id=bob.id,
            case_information={"tampered": True},
        )

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.get_user_assessment(db_session, assessment_id=alice_assessment_id, user_id=bob.id)

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.get_message_citations(db_session, message_id=alice_assistant.id, user_id=bob.id)

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.create_conversation(
            db_session,
            user_id=bob.id,
            module="complaint",
            title="Cross-user complaint hijack",
            linked_complaint_id=alice_complaint.id,
        )

    with pytest.raises(ConversationAccessDeniedError):
        ConversationService.delete_user_conversation(db_session, conversation_id=alice_conv.id, user_id=bob.id)

    # Confirm Alice's conversation still intact with 2 messages
    alice_msgs = ConversationService.get_conversation_messages(
        db_session,
        conversation_id=alice_conv.id,
        user_id=alice.id,
    )
    assert len(alice_msgs) == 2


# ---------------------------------------------------------------------------
# 3. Transactional Rollback, Cascades & Validation
# ---------------------------------------------------------------------------


def test_atomic_rollback_on_invalid_citation_in_assistant_turn(db_session: Session) -> None:
    user = _create_user(db_session, email="tx@example.com")
    conv = ConversationService.create_conversation(
        db_session,
        user_id=user.id,
        module="complaint",
        title="Tx Rollback Check",
        case_information={"stage": "initial"},
    )

    # Second citation lacks source_id -> must roll back assistant message & first citation & case update
    with pytest.raises(ConversationValidationError, match="source_id"):
        ConversationService.add_assistant_turn(
            db_session,
            conversation_id=conv.id,
            user_id=user.id,
            content="Partial answer that must roll back",
            citations=[
                _sample_citation(),
                {"source": "constitution.pdf", "source_id": ""},
            ],
            assessment={"summary": "Must not commit"},
            updated_case_information={"stage": "corrupted"},
        )

    assert db_session.scalars(select(Message).where(Message.conversation_id == conv.id)).all() == []
    assert db_session.scalars(select(MessageCitation).where(MessageCitation.user_id == user.id)).all() == []
    assert db_session.scalars(select(LegalAssessmentRecord).where(LegalAssessmentRecord.user_id == user.id)).all() == []
    refreshed = ConversationService.get_user_conversation(db_session, conversation_id=conv.id, user_id=user.id)
    assert refreshed.case_information == {"stage": "initial"}


def test_cascades_and_set_null_foreign_keys(db_session: Session) -> None:
    user = _create_user(db_session, email="cascade@example.com")
    complaint = _create_complaint(db_session, user_id=user.id)
    conv = ConversationService.create_conversation(
        db_session,
        user_id=user.id,
        module="complaint",
        title="Cascade Test",
        linked_complaint_id=complaint.id,
    )
    msg = ConversationService.add_assistant_turn(
        db_session,
        conversation_id=conv.id,
        user_id=user.id,
        content="Response with assessment and citation.",
        citations=[_sample_citation()],
        assessment={"summary": "Cascade summary"},
        complaint_id=complaint.id,
    )
    assessment_id = msg.assessment.id

    # Deleting linked complaint sets FK to NULL instead of deleting conversation/assessment
    db_session.delete(complaint)
    db_session.commit()
    db_session.expire_all()

    conv_after = ConversationService.get_user_conversation(db_session, conversation_id=conv.id, user_id=user.id)
    assessment_after = ConversationService.get_user_assessment(
        db_session,
        assessment_id=assessment_id,
        user_id=user.id,
    )
    assert conv_after.linked_complaint_id is None
    assert assessment_after.complaint_id is None

    # Deleting conversation cascades to messages, citations, and assessments
    ConversationService.delete_user_conversation(db_session, conversation_id=conv.id, user_id=user.id)
    assert db_session.scalars(select(Message).where(Message.conversation_id == conv.id)).all() == []
    assert db_session.scalars(select(MessageCitation).where(MessageCitation.user_id == user.id)).all() == []
    assert db_session.scalars(select(LegalAssessmentRecord).where(LegalAssessmentRecord.user_id == user.id)).all() == []


def test_validation_and_not_found_errors(db_session: Session) -> None:
    user = _create_user(db_session, email="val@example.com")
    with pytest.raises(ConversationValidationError, match="module"):
        ConversationService.create_conversation(
            db_session,
            user_id=user.id,
            module="invalid_mod",
            title="Bad module",
        )
    with pytest.raises(ConversationValidationError, match="language"):
        ConversationService.create_conversation(
            db_session,
            user_id=user.id,
            module="constitution",
            title="Bad lang",
            language="de",
        )
    with pytest.raises(ConversationNotFoundError):
        ConversationService.get_user_conversation(
            db_session,
            conversation_id=uuid.uuid4(),
            user_id=user.id,
        )


# ---------------------------------------------------------------------------
# 4. Alembic Migration Upgrade / Downgrade Verification (Isolated SQLite)
# ---------------------------------------------------------------------------


def test_alembic_upgrade_and_downgrade_non_destructive(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_persistence_test.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"

    alembic_exe = str(Path(sys.executable).with_name("alembic.exe"))
    up = subprocess.run(
        [alembic_exe, "upgrade", "head"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Running upgrade 94d725d37f78 -> a7f3c91e4b20" in (up.stdout + up.stderr)
    assert "Running upgrade a7f3c91e4b20 -> c2e4f6a8b1d0" in (up.stdout + up.stderr)

    from sqlalchemy import text as sa_text

    eng = create_engine(env["DATABASE_URL"])
    inspector = inspect(eng)
    tables_after_up = set(inspector.get_table_names())
    user_cols = {col["name"] for col in inspector.get_columns("users")}
    with eng.connect() as conn:
        user_indexes = {
            str(r[0])
            for r in conn.execute(
                sa_text(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'index' AND tbl_name = 'users'"
                )
            ).fetchall()
            if r[0]
        }
    eng.dispose()
    assert {
        "alembic_version",
        "users",
        "complaints",
        "legal_provisions",
        "conversations",
        "messages",
        "legal_assessments",
        "message_citations",
    }.issubset(tables_after_up)
    assert "token_version" in user_cols
    assert "ix_users_email_lower" in user_indexes

    down_user_sec = subprocess.run(
        [alembic_exe, "downgrade", "a7f3c91e4b20"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Running downgrade c2e4f6a8b1d0 -> a7f3c91e4b20" in (
        down_user_sec.stdout + down_user_sec.stderr
    )

    down = subprocess.run(
        [alembic_exe, "downgrade", "94d725d37f78"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Running downgrade a7f3c91e4b20 -> 94d725d37f78" in (down.stdout + down.stderr)

    eng2 = create_engine(env["DATABASE_URL"])
    tables_after_down = set(inspect(eng2).get_table_names())
    eng2.dispose()
    assert {"users", "complaints", "legal_provisions"}.issubset(tables_after_down)
    assert not (
        {"conversations", "messages", "legal_assessments", "message_citations"}
        & tables_after_down
    )

