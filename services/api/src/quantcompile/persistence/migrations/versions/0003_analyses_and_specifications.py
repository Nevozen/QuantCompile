"""Manual analyses, specification revisions and approvals.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_STATES = "status IN ('draft', 'approved', 'superseded')"


def _timestamp(name: str, nullable: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String(27), nullable=nullable)


def _project_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["project_id"],
        ["projects.id"],
        name=op.f(f"fk_{table}_project_id_projects"),
        ondelete="CASCADE",
    )


def _revision_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("issue_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        _timestamp("created_at"),
        sa.Column("approved_by", sa.String(200), nullable=True),
        _timestamp("approved_at", nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "analyses",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("paper_id", sa.String(36), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        *_revision_columns(),
        sa.CheckConstraint(_STATES, name=op.f("ck_analyses_status")),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_analyses_paper_id_papers"),
            ondelete="CASCADE",
        ),
        _project_fk("analyses"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyses")),
        sa.UniqueConstraint("paper_id", "revision", name=op.f("uq_analyses_paper_id_revision")),
    )
    op.create_index(op.f("ix_analyses_paper_id"), "analyses", ["paper_id"])
    op.create_index(op.f("ix_analyses_project_id"), "analyses", ["project_id"])

    op.create_table(
        "specifications",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("paper_id", sa.String(36), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["papers.id"],
            name=op.f("fk_specifications_paper_id_papers"),
            ondelete="SET NULL",
        ),
        _project_fk("specifications"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_specifications")),
    )
    op.create_index(op.f("ix_specifications_project_id"), "specifications", ["project_id"])

    op.create_table(
        "specification_revisions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("specification_id", sa.String(36), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=True),
        *_revision_columns(),
        sa.CheckConstraint(_STATES, name=op.f("ck_specification_revisions_status")),
        sa.ForeignKeyConstraint(
            ["specification_id"],
            ["specifications.id"],
            name=op.f("fk_specification_revisions_specification_id_specifications"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_specification_revisions")),
        sa.UniqueConstraint(
            "specification_id",
            "revision",
            name=op.f("uq_specification_revisions_specification_id_revision"),
        ),
    )
    op.create_index(
        op.f("ix_specification_revisions_specification_id"),
        "specification_revisions",
        ["specification_id"],
    )

    op.create_table(
        "approvals",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("artifact_type", sa.String(32), nullable=False),
        sa.Column("artifact_id", sa.String(36), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("actor", sa.String(200), nullable=False),
        _timestamp("created_at"),
        _project_fk("approvals"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
    )
    op.create_index(op.f("ix_approvals_project_id"), "approvals", ["project_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_approvals_project_id"), table_name="approvals")
    op.drop_table("approvals")
    op.drop_index(
        op.f("ix_specification_revisions_specification_id"), table_name="specification_revisions"
    )
    op.drop_table("specification_revisions")
    op.drop_index(op.f("ix_specifications_project_id"), table_name="specifications")
    op.drop_table("specifications")
    op.drop_index(op.f("ix_analyses_project_id"), table_name="analyses")
    op.drop_index(op.f("ix_analyses_paper_id"), table_name="analyses")
    op.drop_table("analyses")
