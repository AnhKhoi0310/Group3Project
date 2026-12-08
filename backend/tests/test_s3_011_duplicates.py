# Sprint 3: S3-011 no duplicate reviews when refreshing (source ID or fingerprint).
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
"""Focused tests for S3-011 duplicate review reconciliation."""

from sqlalchemy import select

from app.models import AnalysisTarget, Review, User
from app.repositories.reviews import save_reviews

GOOD_URL = "https://www.google.com/maps/place/Example+Cafe/data=!1s0x1:0x2"
SOURCE_PLATFORM = "google_maps"


def create_target(db, uid: str) -> AnalysisTarget:
    user = User(firebase_uid=uid, email=f"{uid}@example.com")
    db.add(user)
    db.commit()
    db.refresh(user)

    target = AnalysisTarget(
        owner_id=user.id,
        name="Duplicate Test Cafe",
        platform=SOURCE_PLATFORM,
        source_url=GOOD_URL,
    )
    db.add(target)
    db.commit()
    db.refresh(target)
    return target


def review(
    *,
    review_id=None,
    author="Reviewer",
    rating=5.0,
    text="Great spot.",
    date="2026-01-15",
):
    return {
        "review_id": review_id,
        "author": author,
        "rating": rating,
        "text": text,
        "date": date,
    }


def target_reviews(db, target_id: int) -> list[Review]:
    return list(
        db.scalars(
            select(Review).where(
                Review.target_id == target_id,
                Review.source_platform == SOURCE_PLATFORM,
            )
        ).all()
    )


# S3-011: a review that later gains a source ID isn't saved twice
def test_source_id_is_attached_to_existing_fingerprint_review(db):
    """A newly available stable ID should identify the existing review."""
    target = create_target(db, "s3-011-fingerprint-to-id")

    assert save_reviews(db, target.id, SOURCE_PLATFORM, [review()]) == 1
    db.commit()

    assert (
        save_reviews(
            db,
            target.id,
            SOURCE_PLATFORM,
            [review(review_id="stable-1")],
        )
        == 0
    )
    db.commit()

    rows = target_reviews(db, target.id)
    assert len(rows) == 1
    assert rows[0].source_review_id == "stable-1"


# S3-011: a review with no source ID matches its earlier copy by fingerprint
def test_source_less_review_matches_existing_fingerprint_review(db):
    """A review without a source ID should reuse a fingerprint-only row."""
    target = create_target(db, "s3-011-fingerprint-match")

    assert save_reviews(db, target.id, SOURCE_PLATFORM, [review()]) == 1
    db.commit()

    assert save_reviews(db, target.id, SOURCE_PLATFORM, [review()]) == 0
    db.commit()

    rows = target_reviews(db, target.id)
    assert len(rows) == 1
    assert rows[0].source_review_id is None


# S3-011: a review with no source ID matches one saved with an ID
def test_source_less_review_matches_existing_source_id_review(db):
    """A missing incoming source ID must not duplicate an identified review."""
    target = create_target(db, "s3-011-source-id-match")

    assert (
        save_reviews(
            db,
            target.id,
            SOURCE_PLATFORM,
            [review(review_id="stable-2")],
        )
        == 1
    )
    db.commit()

    assert save_reviews(db, target.id, SOURCE_PLATFORM, [review()]) == 0
    db.commit()

    rows = target_reviews(db, target.id)
    assert len(rows) == 1
    assert rows[0].source_review_id == "stable-2"


# S3-011: the same review twice in one batch is saved once
def test_new_source_less_review_is_indexed_for_batch_deduplication(db):
    """New fingerprint-only rows should prevent duplicates later in the batch."""
    target = create_target(db, "s3-011-new-fingerprint")

    assert (
        save_reviews(
            db,
            target.id,
            SOURCE_PLATFORM,
            [review(), review()],
        )
        == 1
    )
    db.commit()

    rows = target_reviews(db, target.id)
    assert len(rows) == 1
    assert rows[0].source_review_id is None
