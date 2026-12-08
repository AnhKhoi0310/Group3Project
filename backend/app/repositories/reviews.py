
import hashlib
import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Review


def create_review(
    session: Session,
    target_id: int,
    source_platform: str,
    text: str,
    rating: float,
) -> Review:
    """Create a review for a target that the caller has already authorized."""
    review = Review(
        target_id=target_id,
        source_platform=source_platform,
        text=text,
        rating=rating,
    )

    session.add(review)
    session.commit()
    session.refresh(review)

    return review


def _review_fingerprint(author, text, rating, date) -> str:
    """Generate a deterministic identity for reviews without source IDs."""

    def normalize(value):
        return " ".join(str(value or "").split())

    fields = [
        normalize(author),
        normalize(text),
        float(rating),
        normalize(date),
    ]

    payload = json.dumps(fields, ensure_ascii=False)

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def save_reviews(
    session: Session,
    target_id: int,
    source_platform: str,
    reviews: list[dict],
    *,
    is_complete_dataset: bool = False,
) -> int:
    """Merge reviews and prevent duplicates using source IDs or fingerprints.

    S3-009: Preserve existing reviews during partial re-ingestion.
    S3-010: Update existing reviews and maintain the current dataset.
    S3-011: Prevent duplicate reviews using stable identities or fingerprints.

    Callers must verify ownership of the target before calling this function.
    """

    existing_query = select(Review).where(
        Review.target_id == target_id,
        Review.source_platform == source_platform,
    )

    existing_rows = list(session.scalars(existing_query))

    existing = {
        row.source_review_id: row
        for row in existing_rows
        if row.source_review_id is not None
    }

    fingerprints = {
        _review_fingerprint(
            row.reviewer_name,
            row.text,
            row.rating,
            row.review_date,
        ): row
        for row in existing_rows
        if row.source_review_id is None
    }

    returned_source_ids: set[str] = set()
    saved = 0

    for item in reviews:
        source_id = item.get("review_id") or None

        fingerprint = _review_fingerprint(
            item.get("author"),
            item["text"],
            item["rating"],
            item.get("date"),
        )

        if source_id is not None:
            returned_source_ids.add(source_id)

            if source_id in existing:
                _refresh_existing_review(existing[source_id], item)
                continue

            if fingerprint in fingerprints:
                review = fingerprints.pop(fingerprint)
                review.source_review_id = source_id
                existing[source_id] = review
                _refresh_existing_review(review, item)
                continue

        elif fingerprint in fingerprints:
            _refresh_existing_review(fingerprints[fingerprint], item)
            continue

        else:
            matching_review = next(
                (
                    row
                    for row in existing.values()
                    if _review_fingerprint(
                        row.reviewer_name,
                        row.text,
                        row.rating,
                        row.review_date,
                    ) == fingerprint
                ),
                None,
            )

            if matching_review is not None:
                returned_source_ids.add(matching_review.source_review_id)
                _refresh_existing_review(matching_review, item)
                continue

        review = Review(
            target_id=target_id,
            source_review_id=source_id,
            source_platform=source_platform,
            reviewer_name=item.get("author"),
            rating=item["rating"],
            text=item["text"],
            review_date=item.get("date"),
            reviewer_avatar_url=item.get("avatar_url"),
            image_urls=item.get("image_urls") or None,
        )

        session.add(review)

        if source_id is not None:
            existing[source_id] = review
        else:
            fingerprints[fingerprint] = review

        saved += 1

    if is_complete_dataset:
        stale_ids = [
            row.id
            for source_id, row in existing.items()
            if source_id not in returned_source_ids
        ]

        if stale_ids:
            session.execute(
                delete(Review).where(Review.id.in_(stale_ids))
            )

    return saved


def _refresh_existing_review(review: Review, item: dict) -> None:
    """Update an existing review using refreshed source data."""

    review.text = item["text"]
    review.rating = item["rating"]

    if item.get("author") is not None:
        review.reviewer_name = item["author"]

    if item.get("date") is not None:
        review.review_date = item["date"]

    if item.get("avatar_url"):
        review.reviewer_avatar_url = item["avatar_url"]

    if item.get("image_urls"):
        review.image_urls = item["image_urls"]


def list_reviews_for_target(
    session: Session,
    target_id: int,
) -> list[Review]:
    """Return reviews belonging to one already-authorized target."""

    query = (
        select(Review)
        .where(Review.target_id == target_id)
        .order_by(Review.created_at.desc(), Review.id.desc())
    )

    return list(session.scalars(query).all())


def get_active_reviews_for_target(
    session: Session,
    target_id: int,
) -> list[Review]:
    """Return the active persisted review dataset for an owned target."""

    return list_reviews_for_target(session, target_id)


def summarize_reviews_for_target(
    session: Session,
    target_id: int,
) -> dict:
    """Compute review count and rating metrics from active persisted rows."""

    active_reviews = get_active_reviews_for_target(session, target_id)

    ratings = [review.rating for review in active_reviews]
    review_count = len(ratings)

    distribution = {star: 0 for star in range(1, 6)}

    for rating in ratings:
        bucket = max(1, min(5, round(rating)))
        distribution[bucket] += 1

    average_rating = (
        round(sum(ratings) / review_count, 1)
        if review_count > 0
        else None
    )

    return {
        "review_count": review_count,
        "average_rating": average_rating,
        "rating_distribution": distribution,
    }

