"""Add knowledge_documents table.

Revision ID: 0003_knowledge_documents
Revises: 0002_optimization_runs
Create Date: 2026-11-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_knowledge_documents"
down_revision: Union[str, Sequence[str], None] = "0002_optimization_runs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.String(length=64), nullable=False),
        sa.Column("doc_family", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("doc_type", sa.String(length=32), nullable=False),
        sa.Column("domain", sa.String(length=32), nullable=False),
        sa.Column("version", sa.String(length=24), nullable=False),
        sa.Column("upload_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("access_permissions", sa.String(length=32), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("extraction_method", sa.String(length=24), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_knowledge_documents_document_id"), "knowledge_documents", ["document_id"], unique=True)
    op.create_index(op.f("ix_knowledge_documents_doc_family"), "knowledge_documents", ["doc_family"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_knowledge_documents_doc_family"), table_name="knowledge_documents")
    op.drop_index(op.f("ix_knowledge_documents_document_id"), table_name="knowledge_documents")
    op.drop_table("knowledge_documents")
