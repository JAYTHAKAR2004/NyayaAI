"""add conversation and assessment persistence

Revision ID: a7f3c91e4b20
Revises: 94d725d37f78
Create Date: 2026-12-07 23:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a7f3c91e4b20"
down_revision: Union[str, Sequence[str], None] = "94d725d37f78"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    """Create missing legal_provisions and conversation persistence tables non-destructively."""
    existing = _existing_tables()

    if "legal_provisions" not in existing:
        op.create_table(
            "legal_provisions",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("law_name", sa.String(length=200), nullable=False),
            sa.Column("provision_number", sa.String(length=50), nullable=False),
            sa.Column("title", sa.String(length=300), nullable=False),
            sa.Column("provision_type", sa.String(length=50), nullable=False),
            sa.Column("legal_text", sa.Text(), nullable=False),
            sa.Column("source_url", sa.Text(), nullable=True),
            sa.Column("effective_from", sa.Date(), nullable=True),
            sa.Column("effective_until", sa.Date(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_legal_provisions_law_name",
            "legal_provisions",
            ["law_name"],
            unique=False,
        )

    if "conversations" not in existing:
        op.create_table(
            "conversations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("module", sa.String(length=30), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("language", sa.String(length=10), server_default="en", nullable=False),
            sa.Column("linked_complaint_id", sa.Uuid(), nullable=True),
            sa.Column("case_information", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["linked_complaint_id"], ["complaints.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_conversations_user_id", "conversations", ["user_id"], unique=False)
        op.create_index("ix_conversations_module", "conversations", ["module"], unique=False)
        op.create_index(
            "ix_conversations_linked_complaint_id",
            "conversations",
            ["linked_complaint_id"],
            unique=False,
        )

    if "messages" not in existing:
        op.create_table(
            "messages",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("conversation_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("stage", sa.String(length=50), nullable=True),
            sa.Column("is_emergency", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"], unique=False)
        op.create_index("ix_messages_user_id", "messages", ["user_id"], unique=False)
        op.create_index("ix_messages_created_at", "messages", ["created_at"], unique=False)

    if "legal_assessments" not in existing:
        op.create_table(
            "legal_assessments",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("conversation_id", sa.Uuid(), nullable=False),
            sa.Column("message_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("complaint_id", sa.Uuid(), nullable=True),
            sa.Column("assessment_type", sa.String(length=30), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("is_emergency", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("case_information", sa.JSON(), nullable=True),
            sa.Column("provisions", sa.JSON(), nullable=True),
            sa.Column("recommended_next_steps", sa.JSON(), nullable=True),
            sa.Column("limitations", sa.JSON(), nullable=True),
            sa.Column("structured_payload", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_legal_assessments_conversation_id",
            "legal_assessments",
            ["conversation_id"],
            unique=False,
        )
        op.create_index(
            "ix_legal_assessments_message_id",
            "legal_assessments",
            ["message_id"],
            unique=True,
        )
        op.create_index("ix_legal_assessments_user_id", "legal_assessments", ["user_id"], unique=False)
        op.create_index(
            "ix_legal_assessments_complaint_id",
            "legal_assessments",
            ["complaint_id"],
            unique=False,
        )

    if "message_citations" not in existing:
        op.create_table(
            "message_citations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("message_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("legal_provision_id", sa.Uuid(), nullable=True),
            sa.Column("source_id", sa.String(length=128), nullable=False),
            sa.Column("source", sa.String(length=255), nullable=False),
            sa.Column("unit_type", sa.String(length=50), nullable=True),
            sa.Column("article_number", sa.String(length=50), nullable=True),
            sa.Column("article_title", sa.String(length=300), nullable=True),
            sa.Column("part_number", sa.String(length=50), nullable=True),
            sa.Column("schedule_number", sa.String(length=50), nullable=True),
            sa.Column("appendix_number", sa.String(length=50), nullable=True),
            sa.Column("pdf_start_page", sa.Integer(), nullable=True),
            sa.Column("pdf_end_page", sa.Integer(), nullable=True),
            sa.Column("printed_page_range", sa.String(length=100), nullable=True),
            sa.Column("provision_status", sa.String(length=50), nullable=True),
            sa.Column("is_synthetic", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("rank", sa.Integer(), server_default="1", nullable=False),
            sa.Column("rrf_score", sa.Float(), nullable=True),
            sa.Column("excerpt", sa.Text(), nullable=True),
            sa.Column("citation_metadata", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(
                ["legal_provision_id"],
                ["legal_provisions.id"],
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_message_citations_message_id", "message_citations", ["message_id"], unique=False)
        op.create_index("ix_message_citations_user_id", "message_citations", ["user_id"], unique=False)
        op.create_index(
            "ix_message_citations_legal_provision_id",
            "message_citations",
            ["legal_provision_id"],
            unique=False,
        )
        op.create_index("ix_message_citations_source_id", "message_citations", ["source_id"], unique=False)
        op.create_index(
            "ix_message_citations_article_number",
            "message_citations",
            ["article_number"],
            unique=False,
        )


def downgrade() -> None:
    """Drop conversation persistence tables cleanly while preserving users, complaints, and legal_provisions."""
    existing = _existing_tables()

    if "message_citations" in existing:
        op.drop_index("ix_message_citations_article_number", table_name="message_citations")
        op.drop_index("ix_message_citations_source_id", table_name="message_citations")
        op.drop_index("ix_message_citations_legal_provision_id", table_name="message_citations")
        op.drop_index("ix_message_citations_user_id", table_name="message_citations")
        op.drop_index("ix_message_citations_message_id", table_name="message_citations")
        op.drop_table("message_citations")

    if "legal_assessments" in existing:
        op.drop_index("ix_legal_assessments_complaint_id", table_name="legal_assessments")
        op.drop_index("ix_legal_assessments_user_id", table_name="legal_assessments")
        op.drop_index("ix_legal_assessments_message_id", table_name="legal_assessments")
        op.drop_index("ix_legal_assessments_conversation_id", table_name="legal_assessments")
        op.drop_table("legal_assessments")

    if "messages" in existing:
        op.drop_index("ix_messages_created_at", table_name="messages")
        op.drop_index("ix_messages_user_id", table_name="messages")
        op.drop_index("ix_messages_conversation_id", table_name="messages")
        op.drop_table("messages")

    if "conversations" in existing:
        op.drop_index("ix_conversations_linked_complaint_id", table_name="conversations")
        op.drop_index("ix_conversations_module", table_name="conversations")
        op.drop_index("ix_conversations_user_id", table_name="conversations")
        op.drop_table("conversations")

