"""Papers and extracted page text.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "papers",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("title_source", sa.String(16), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("extractor", sa.String(100), nullable=True),
        sa.Column("needs_ocr", sa.Boolean(), nullable=False),
        sa.Column("extraction_job_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.Column("updated_at", sa.String(27), nullable=False),
        sa.CheckConstraint(
            "title_source IN ('filename', 'pdf_metadata', 'user')",
            name=op.f("ck_papers_title_source"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_papers_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_job_id"],
            ["jobs.id"],
            name=op.f("fk_papers_extraction_job_id_jobs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_papers")),
        sa.UniqueConstraint("project_id", "sha256", name=op.f("uq_papers_project_id_sha256")),
    )
    op.create_index(op.f("ix_papers_project_id"), "papers", ["project_id"])
    op.create_index(op.f("ix_papers_sha256"), "papers", ["sha256"])
    op.create_table(
        "paper_pages",
        sa.Column("paper_id", sa.String(36), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(64), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("warnings", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_paper_pages_paper_id_papers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("paper_id", "number", name=op.f("pk_paper_pages")),
    )


def downgrade() -> None:
    op.drop_table("paper_pages")
    op.drop_index(op.f("ix_papers_sha256"), table_name="papers")
    op.drop_index(op.f("ix_papers_project_id"), table_name="papers")
    op.drop_table("papers")
