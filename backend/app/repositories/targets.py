from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AnalysisTarget, IngestionAttempt, Review, TargetMediaPin


def create_target(
    session: Session,
    owner_id: int,
    name: str,
    platform: str,
    source_url: str,
) -> AnalysisTarget:
    """Persist a target for the given owner. Callers pass the verified user's id."""
    target = AnalysisTarget(
        owner_id=owner_id, name=name, platform=platform, source_url=source_url
    )
    session.add(target)
    session.commit()
    return target


def get_target_for_owner(
    session: Session, target_id: int, owner_id: int
) -> AnalysisTarget | None:
    """Fetch by id AND owner together, so other users' targets are never returned."""
    query = select(AnalysisTarget).where(
        AnalysisTarget.id == target_id,
        AnalysisTarget.owner_id == owner_id,
    )
    return session.scalars(query).one_or_none()


def list_targets_for_owner(session: Session, owner_id: int) -> list[AnalysisTarget]:
    """Return only this owner's targets, newest first."""
    query = (
        select(AnalysisTarget)
        .where(AnalysisTarget.owner_id == owner_id)
        .order_by(AnalysisTarget.created_at.desc(), AnalysisTarget.id.desc())
    )
    return list(session.scalars(query).all())


def rename_target_for_owner(
    session: Session, target_id: int, owner_id: int, name: str
) -> AnalysisTarget | None:
    """Change only the display name of an owned analysis (S3-002).

    The source URL, reviews, ingestion history and Q&A are never touched.
    """
    target = get_target_for_owner(session, target_id, owner_id)
    if target is None:
        return None
    target.name = name
    session.commit()
    return target


def delete_target_for_owner(session: Session, target_id: int, owner_id: int) -> bool:
    """Delete an owned analysis (S3-005). Returns False if it isn't the owner's.

    The database cascades the delete to the analysis's reviews and ingestion
    attempts (ON DELETE CASCADE), so nothing is left behind.
    """
    target = get_target_for_owner(session, target_id, owner_id)
    if target is None:
        return False
    session.delete(target)
    session.commit()
    return True


REVIEW_COPY_FIELDS = (
    "source_review_id",
    "source_platform",
    "reviewer_name",
    "rating",
    "text",
    "review_date",
    "reviewer_avatar_url",
    "image_urls",
    "created_at",
)
ATTEMPT_COPY_FIELDS = (
    "status",
    "reviews_found",
    "reviews_skipped",
    "failure_category",
    "started_at",
    "completed_at",
)


def copy_target_for_owner(
    session: Session, target_id: int, owner_id: int, name: str
) -> AnalysisTarget | None:
    """Save As (S3-003): copy an owned analysis under a new name.

    The copy is a new analysis with its own id. It starts with copies of the
    source's current reviews, pinned media, and ingestion history, so its
    summary, review list, media gallery, and Q&A match the original. Q&A
    history is not copied. Everything is written in one transaction, so a
    failure leaves no partial copy.
    """
    source = get_target_for_owner(session, target_id, owner_id)
    if source is None:
        return None

    copy = AnalysisTarget(
        owner_id=owner_id,
        name=name,
        platform=source.platform,
        source_url=source.source_url,
        website_url=source.website_url,
        website_content=source.website_content,
        website_status=source.website_status,
    )
    session.add(copy)
    session.flush()

    review_id_map: dict[int, Review] = {}
    reviews = session.scalars(select(Review).where(Review.target_id == source.id))
    for review in reviews:
        fields = {field: getattr(review, field) for field in REVIEW_COPY_FIELDS}
        if fields["image_urls"] is not None:
            fields["image_urls"] = list(fields["image_urls"])
        cloned_review = Review(target_id=copy.id, **fields)
        session.add(cloned_review)
        review_id_map[review.id] = cloned_review

    session.flush()

    pins = session.scalars(
        select(TargetMediaPin)
        .where(TargetMediaPin.target_id == source.id)
        .order_by(TargetMediaPin.id)
    )
    for pin in pins:
        cloned_review = review_id_map.get(pin.review_id)
        if cloned_review is not None:
            session.add(
                TargetMediaPin(
                    target_id=copy.id,
                    review_id=cloned_review.id,
                    image_url=pin.image_url,
                    analyst_note=pin.analyst_note,
                    created_at=pin.created_at,
                )
            )

    attempts = session.scalars(
        select(IngestionAttempt)
        .where(IngestionAttempt.target_id == source.id)
        .order_by(IngestionAttempt.id)
    )
    for attempt in attempts:
        fields = {field: getattr(attempt, field) for field in ATTEMPT_COPY_FIELDS}
        session.add(IngestionAttempt(target_id=copy.id, **fields))

    session.commit()
    return copy


def update_target_for_owner(
    session: Session,
    target_id: int,
    owner_id: int,
    *,
    name: str | None = None,
    source_url: str | None = None,
) -> AnalysisTarget | None:
    """Update permitted fields only when the target belongs to this owner."""
    target = get_target_for_owner(session, target_id, owner_id)

    if target is None:
        return None

    if name is not None:
        target.name = name

    if source_url is not None:
        target.source_url = source_url

    session.commit()
    return target
