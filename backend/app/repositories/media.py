from dataclasses import dataclass
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AnalysisTarget, Review, TargetMediaPin
from app.repositories.reviews import get_active_reviews_for_target


class MediaValidationError(ValueError):
    """Raised when a media pin request fails URL or target-association checks."""


class MediaPinNotFoundError(LookupError):
    """Raised when a media pin does not exist under the active target."""


@dataclass(frozen=True)
class MediaGalleryItem:
    """One review photo belonging to an owned AnalysisTarget, with optional pin info."""

    review_id: int
    image_url: str
    reviewer_name: str | None
    rating: float
    review_date: str | None
    review_text: str
    source_url: str
    is_pinned: bool
    pin_id: int | None
    analyst_note: str | None


def validate_safe_http_url(url: str) -> str:
    """Allow only non-empty http:// or https:// URLs."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise MediaValidationError("Only valid http:// or https:// URLs are allowed.")
    return cleaned


def list_media_for_target(
    session: Session,
    target: AnalysisTarget,
) -> list[MediaGalleryItem]:
    """Return all persisted review photos for an owned target alongside pin status."""
    safe_source_url = validate_safe_http_url(target.source_url)
    reviews = get_active_reviews_for_target(session, target.id)
    pins = list(
        session.scalars(
            select(TargetMediaPin)
            .where(TargetMediaPin.target_id == target.id)
            .order_by(TargetMediaPin.id.asc())
        ).all()
    )
    pins_by_key = {(pin.review_id, pin.image_url): pin for pin in pins}

    items: list[MediaGalleryItem] = []
    seen_keys: set[tuple[int, str]] = set()
    for review in reviews:
        for raw_url in review.image_urls or []:
            if not isinstance(raw_url, str) or not raw_url.strip():
                continue
            try:
                safe_img = validate_safe_http_url(raw_url)
            except MediaValidationError:
                continue
            key = (review.id, safe_img)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pin = pins_by_key.get(key)
            items.append(
                MediaGalleryItem(
                    review_id=review.id,
                    image_url=safe_img,
                    reviewer_name=review.reviewer_name,
                    rating=review.rating,
                    review_date=review.review_date,
                    review_text=review.text,
                    source_url=safe_source_url,
                    is_pinned=pin is not None,
                    pin_id=pin.id if pin is not None else None,
                    analyst_note=pin.analyst_note if pin is not None else None,
                )
            )
    return items


def create_media_pin(
    session: Session,
    *,
    target_id: int,
    review_id: int,
    image_url: str,
    analyst_note: str | None = None,
) -> TargetMediaPin:
    """Pin a review photo after verifying it belongs to the active target."""
    safe_img = validate_safe_http_url(image_url)

    review = session.scalar(
        select(Review).where(
            Review.id == review_id,
            Review.target_id == target_id,
        )
    )
    if review is None:
        raise MediaValidationError(
            "The selected review does not belong to this analysis target."
        )

    valid_urls = {
        u.strip() for u in (review.image_urls or []) if isinstance(u, str) and u.strip()
    }
    if safe_img not in valid_urls:
        raise MediaValidationError(
            "The selected image URL does not belong to that review."
        )

    cleaned_note = None
    if analyst_note and analyst_note.strip():
        cleaned_note = analyst_note.strip()

    pin = TargetMediaPin(
        target_id=target_id,
        review_id=review.id,
        image_url=safe_img,
        analyst_note=cleaned_note,
    )
    session.add(pin)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise MediaValidationError("That review photo is already pinned.") from None
    session.refresh(pin)
    return pin


def update_media_pin_note(
    session: Session,
    *,
    target_id: int,
    pin_id: int,
    analyst_note: str | None,
) -> TargetMediaPin:
    """Update the analyst note on an existing pin under the active target."""
    pin = session.scalar(
        select(TargetMediaPin).where(
            TargetMediaPin.id == pin_id,
            TargetMediaPin.target_id == target_id,
        )
    )
    if pin is None:
        raise MediaPinNotFoundError("Media pin not found.")

    pin.analyst_note = (
        analyst_note.strip() if analyst_note and analyst_note.strip() else None
    )
    session.commit()
    session.refresh(pin)
    return pin


def delete_media_pin(
    session: Session,
    *,
    target_id: int,
    pin_id: int,
) -> None:
    """Delete a pin belonging to the active target."""
    pin = session.scalar(
        select(TargetMediaPin).where(
            TargetMediaPin.id == pin_id,
            TargetMediaPin.target_id == target_id,
        )
    )
    if pin is None:
        raise MediaPinNotFoundError("Media pin not found.")

    session.delete(pin)
    session.commit()


def list_pinned_media_for_target(
    db: Session,
    target: AnalysisTarget,
) -> list[MediaGalleryItem]:
    """Return only curated (pinned) review media items for an owned target."""
    return [item for item in list_media_for_target(db, target) if item.is_pinned]
