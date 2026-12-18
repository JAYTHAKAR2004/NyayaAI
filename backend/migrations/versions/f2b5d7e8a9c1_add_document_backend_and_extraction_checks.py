"""add document storage backend and extraction method check constraints

Revision ID: f2b5d7e8a9c1
Revises: e1a4c8d9f2b3
Create Date: 2026-12-18 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2b5d7e8a9c1"
down_revision: Union[str, Sequence[str], None] = "e1a4c8d9f2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Enforce allowed storage_backend and extraction_method values at database level."""
    with op.batch_alter_table("documents", schema=None) as batch_op:
        batch_op.create_check_constraint(
            "ck_documents_storage_backend_valid",
            "storage_backend IN ('local')",
        )
        batch_op.create_check_constraint(
            "ck_documents_extraction_method_valid",
            "extraction_method IS NULL OR extraction_method IN ('pymupdf_text', 'ocr_tesseract', 'docx_xml', 'mixed_pdf_ocr', 'none')",
        )


def downgrade() -> None:
    """Remove storage_backend and extraction_method check constraints."""
    with op.batch_alter_table("documents", schema=None) as batch_op:
        batch_op.drop_constraint("ck_documents_extraction_method_valid", type_="check")
        batch_op.drop_constraint("ck_documents_storage_backend_valid", type_="check")
