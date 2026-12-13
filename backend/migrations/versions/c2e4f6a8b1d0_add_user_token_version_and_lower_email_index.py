"""add user token_version and case-insensitive email unique index

Revision ID: c2e4f6a8b1d0
Revises: a7f3c91e4b20
Create Date: 2026-12-13 18:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c2e4f6a8b1d0"
down_revision: Union[str, Sequence[str], None] = "a7f3c91e4b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {col["name"] for col in inspector.get_columns(table_name)}


def _existing_indexes(table_name: str) -> set[str]:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        rows = bind.execute(
            sa.text(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'index' AND tbl_name = :tbl"
            ),
            {"tbl": table_name},
        ).fetchall()
        return {str(row[0]) for row in rows if row[0]}
    inspector = sa.inspect(bind)
    return {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    """Add User.token_version and enforce case-insensitive email uniqueness safely."""
    bind = op.get_bind()

    duplicate_groups = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM ("
            "  SELECT LOWER(TRIM(email)) AS norm_email "
            "  FROM users "
            "  GROUP BY LOWER(TRIM(email)) "
            "  HAVING COUNT(*) > 1"
            ") AS dupes"
        )
    ).scalar_one()
    if duplicate_groups and int(duplicate_groups) > 0:
        raise RuntimeError(
            f"Cannot create case-insensitive unique email index: detected {int(duplicate_groups)} "
            "duplicate email group(s) differing only by case or whitespace. "
            "Reconcile duplicates before running this migration."
        )

    cols = _existing_columns("users")
    if "token_version" not in cols:
        op.add_column(
            "users",
            sa.Column(
                "token_version",
                sa.Integer(),
                server_default=sa.text("1"),
                nullable=False,
            ),
        )

    bind.execute(
        sa.text(
            "UPDATE users "
            "SET email = LOWER(TRIM(email)) "
            "WHERE email != LOWER(TRIM(email))"
        )
    )

    indexes = _existing_indexes("users")
    if "ix_users_email_lower" not in indexes:
        op.create_index(
            "ix_users_email_lower",
            "users",
            [sa.text("LOWER(email)")],
            unique=True,
        )


def downgrade() -> None:
    """Remove case-insensitive email unique index and User.token_version."""
    indexes = _existing_indexes("users")
    if "ix_users_email_lower" in indexes:
        op.drop_index("ix_users_email_lower", table_name="users")

    cols = _existing_columns("users")
    if "token_version" in cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("token_version")
