"""Add persisted target media pins table for curated review photos (S3-EXT-01).

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "target_media_pins",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("review_id", sa.BigInteger(), nullable=False),
        sa.Column("image_url", sa.String(length=700), nullable=False),
        sa.Column("analyst_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["target_id"],
            ["analysis_targets.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["review_id"],
            ["reviews.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "target_id",
            "review_id",
            "image_url",
            name="uq_target_media_pins_target_review_url",
        ),
    )
    op.create_index(
        "ix_target_media_pins_target_id_id",
        "target_media_pins",
        ["target_id", "id"],
        unique=False,
    )


def downgrade() -> None:
    # Dropping the table drops its indexes and unique constraints too.
    op.drop_table("target_media_pins")
