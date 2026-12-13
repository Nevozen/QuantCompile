"""Immutable dataset versions and references to raw, Parquet and quality artifacts."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("declaration", sa.Text(), nullable=False),
        sa.Column("csv_sha256", sa.String(64), nullable=False),
        sa.Column("parquet_sha256", sa.String(64), nullable=False),
        sa.Column("report_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(27), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_dataset_versions_project_id", "dataset_versions", ["project_id"])


def downgrade() -> None:
    op.drop_table("dataset_versions")
