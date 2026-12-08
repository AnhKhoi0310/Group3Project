"""Persist optional business website context on analysis targets.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analysis_targets",
        sa.Column("website_url", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "analysis_targets",
        sa.Column("website_content", sa.Text(), nullable=True),
    )
    op.add_column(
        "analysis_targets",
        sa.Column(
            "website_status",
            sa.String(length=20),
            server_default="not_found",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("analysis_targets", "website_status")
    op.drop_column("analysis_targets", "website_content")
    op.drop_column("analysis_targets", "website_url")
