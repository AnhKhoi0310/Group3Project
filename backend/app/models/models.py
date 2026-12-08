from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

PLATFORM_GOOGLE_MAPS = "google_maps"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Firebase UIDs are case-sensitive, but MySQL's default collation is not.
    firebase_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_bin"), unique=True
    )
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AnalysisTarget(Base):
    __tablename__ = "analysis_targets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    website_url: Mapped[str | None] = mapped_column(String(2048))
    website_content: Mapped[str | None] = mapped_column(Text)
    website_status: Mapped[str] = mapped_column(String(20), default="not_found", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Review(Base):
    """A normalized review owned transitively through its analysis target."""

    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint(
            "target_id",
            "source_review_id",
            name="uq_reviews_target_source_review",
        ),
        Index("ix_reviews_target_id", "target_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("analysis_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_review_id: Mapped[str | None] = mapped_column(String(255))
    source_platform: Mapped[str] = mapped_column(String(50), nullable=False)
    reviewer_name: Mapped[str | None] = mapped_column(String(255))
    rating: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    review_date: Mapped[str | None] = mapped_column(String(255))
    reviewer_avatar_url: Mapped[str | None] = mapped_column(String(1024))
    image_urls: Mapped[list[str] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class IngestionAttempt(Base):
    """The recorded outcome of one attempt to collect reviews for a target."""

    __tablename__ = "ingestion_attempts"
    __table_args__ = (Index("ix_ingestion_attempts_target_id", "target_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("analysis_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reviews_found: Mapped[int] = mapped_column(default=0, nullable=False)
    reviews_skipped: Mapped[int] = mapped_column(default=0, nullable=False)
    failure_category: Mapped[str | None] = mapped_column(String(50))
    started_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class QAExchange(Base):
    """A persisted ReviewLens question and response owned through an AnalysisTarget.

    Satisfies S3-006 (S3-BR-009, S3-BR-010):
    - Associates every question/response pair with the active
        AnalysisTarget (`target_id`),which transitively enforces per-user
        ownership (`AnalysisTarget.owner_id`).
    - Stores stable `evidence_review_ids` references rather than duplicating review text
    - Indexed on `(target_id, id)` so S3-007 can restore
        Q&A history in exact creation order.
    """

    __tablename__ = "qa_exchanges"
    __table_args__ = (Index("ix_qa_exchanges_target_id_id", "target_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("analysis_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    reviews_used: Mapped[int] = mapped_column(default=0, nullable=False)
    reviews_total: Mapped[int] = mapped_column(default=0, nullable=False)
    # Stable references to Review.id rows in the
    # active target's dataset (S3-006 guidance).
    evidence_review_ids: Mapped[list[int]] = mapped_column(
        JSON, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


# --------------------------------------------------------------------------------------
class TargetMediaPin(Base):
    """A user-curated (pinned) review photo owned through an AnalysisTarget.

    Satisfies S3-EXT-01:
    - Links a persisted Review photo (`review_id`, `image_url`) to an owned
      `AnalysisTarget` (`target_id`) with cascading deletion.
    - Stores an optional `analyst_note` and prevents duplicate pins via a
      unique constraint on `(target_id, review_id, image_url)`.
    """

    __tablename__ = "target_media_pins"
    __table_args__ = (
        UniqueConstraint(
            "target_id",
            "review_id",
            "image_url",
            name="uq_target_media_pins_target_review_url",
        ),
        Index("ix_target_media_pins_target_id_id", "target_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("analysis_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    review_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    image_url: Mapped[str] = mapped_column(String(700), nullable=False)
    analyst_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
