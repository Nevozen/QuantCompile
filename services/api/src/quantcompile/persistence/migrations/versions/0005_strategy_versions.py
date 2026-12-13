"""Reviewed signal code bound to an approved specification revision."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "strategy_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("specification_revision_id", sa.String(36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        sa.Column("runtime", sa.String(32), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.Column("decided_by", sa.String(200)),
        sa.Column("decided_at", sa.String(27)),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["specification_revision_id"], ["specification_revisions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("specification_revision_id", "version"),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'superseded', 'rejected')",
            name=op.f("ck_strategy_versions_status"),
        ),
    )
    op.create_index("ix_strategy_versions_project_id", "strategy_versions", ["project_id"])


def downgrade() -> None:
    op.drop_table("strategy_versions")
