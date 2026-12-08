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


def save_reviews(
    session: Session,
    target_id: int,
    source_platform: str,
    reviews: list[dict],
    *,
    is_complete_dataset: bool = False,
) -> int:
    """Save or merge usable reviews for an already-authorized target.

    Satisfies S3-009 and S3-010:
    - Merge newly fetched reviews into the existing dataset.
    - Refresh source text, rating, and metadata for known reviews.
    - Fill in missing reviewer media without replacing existing photos.
    - Preserve reviews absent from partial or throttled responses.
    - Remove absent reviews only when the dataset is confirmed complete.

    Ownership is inherited from target_id. Callers must verify that the
    authenticated user owns the target before calling this repository.
    """
    existing_query = select(Review).where(
        Review.target_id == target_id,
        Review.source_review_id.is_not(None),
    )

    existing: dict[str, Review] = {
        row.source_review_id: row
        for row in session.scalars(existing_query)
        if row.source_review_id is not None
    }

    returned_source_ids: set[str] = set()
    saved = 0

    for item in reviews:
        source_id = item.get("review_id")

        if source_id is not None:
            returned_source_ids.add(source_id)

            if source_id in existing:
                _refresh_existing_review(existing[source_id], item)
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

        saved += 1

    if is_complete_dataset:
        stale_ids = [
            row.id
            for source_id, row in existing.items()
            if source_id not in returned_source_ids
        ]

        if stale_ids:
            session.execute(delete(Review).where(Review.id.in_(stale_ids)))

    return saved


def _refresh_existing_review(review: Review, item: dict) -> None:
    """Refresh source fields while preserving existing customer photos."""
    if item.get("author") is not None:
        review.reviewer_name = item["author"]

    if item.get("date") is not None:
        review.review_date = item["date"]

    if item.get("text") is not None:
        review.text = item["text"]

    if item.get("rating") is not None:
        review.rating = item["rating"]

    if not review.reviewer_avatar_url and item.get("avatar_url"):
        review.reviewer_avatar_url = item["avatar_url"]

    if not review.image_urls and item.get("image_urls"):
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
    """Return the active persisted review dataset for an owned target.

    Shared data boundary used by review listing, summary derivation, and Q&A.
    """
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
        round(sum(ratings) / review_count, 1) if review_count > 0 else None
    )

    return {
        "review_count": review_count,
        "average_rating": average_rating,
        "rating_distribution": distribution,
    }
