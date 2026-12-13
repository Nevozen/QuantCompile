"""Index same-project reimports and mark workspaces using split result artifacts.

Older versions must fail on the unknown revision before their startup reconciliation
can mistake the new index and data files for unreferenced blobs.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_dataset_versions_source",
        "dataset_versions",
        ["project_id", "csv_sha256", "created_at"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Restore a pre-upgrade backup; older versions cannot retain indexed results."
    )
