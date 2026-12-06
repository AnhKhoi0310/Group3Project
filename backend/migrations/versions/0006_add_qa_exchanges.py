"""Add persisted Q&A exchanges table for saved analyses (S3-006).

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "qa_exchanges",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("reviews_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reviews_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("evidence_review_ids", sa.JSON(), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_exchanges_target_id_id",
        "qa_exchanges",
        ["target_id", "id"],
        unique=False,
    )


def downgrade() -> None:
    # Dropping the table drops its indexes too. Dropping the index first fails
    # on MySQL (error 1553), because the target_id foreign key relies on it.
    op.drop_table("qa_exchanges")
