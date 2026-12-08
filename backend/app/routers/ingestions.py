import csv
import io
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.adapters.review_source import fetch_reviews_from_url
from app.auth import get_current_user
from app.config import get_settings
from app.db import get_session
from app.errors import ApiError
from app.models import IngestionAttempt, User
from app.repositories.ingestions import (
    complete_attempt,
    create_attempt,
    fail_attempt,
    get_latest_attempt_for_target,
)
from app.repositories.reviews import (
    create_review,
    list_reviews_for_target,
    save_reviews,
    summarize_reviews_for_target,
)
from app.repositories.targets import get_target_for_owner
from app.schemas import ReviewCreate
from app.services.ingestion import IngestionError, collect_reviews
from app.services.website_context import discover_website_context
from app.services.markdown_export import filename_slug

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/targets")
PROVIDER_MAX_REVIEWS = 50

INGESTION_ERRORS: dict[str, tuple[int, str]] = {
    "invalid_source": (
        422,
        "That Google Maps link can't be used to collect reviews. "
        "Check the link and try again.",
    ),
    "provider_timeout": (
        504,
        "The review source took too long to respond. Try again in a few minutes.",
    ),
    "provider_quota": (
        429,
        "We've reached our review collection limit for now. Please try again later.",
    ),
    "provider_unavailable": (
        502,
        "We couldn't reach the review source. Try again in a few minutes.",
    ),
    "persistence_error": (
        500,
        "We collected reviews but couldn't save them. Please try again.",
    ),
    "unexpected": (
        502,
        "We couldn't collect reviews this time. Please try again later.",
    ),
}


class IngestionRead(BaseModel):
    attempt_id: int
    target_id: int
    status: str
    reviews_found: int
    reviews_skipped: int
    skipped_reasons: dict[str, int] = Field(default_factory=dict)
    failure_category: str | None
    started_at: datetime
    completed_at: datetime | None


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_id: int
    source_review_id: str | None
    source_platform: str
    reviewer_name: str | None
    rating: float
    text: str
    review_date: str | None
    created_at: datetime
    reviewer_avatar_url: str | None = None
    image_urls: list[str] = []

    @field_validator("image_urls", mode="before")
    @classmethod
    def no_images_as_empty_list(cls, value: object) -> object:
        return [] if value is None else value


def get_review_fetcher() -> Callable[[str], list[dict]]:
    """The review source. Tests replace this so no live provider is called."""

    def fetch(source_url: str) -> list[dict]:
        limit = min(get_settings().ingestion_max_reviews, PROVIDER_MAX_REVIEWS)
        return fetch_reviews_from_url(source_url, limit=limit)

    setattr(fetch, "reviewlens_live_provider", True)
    return fetch


def _target_not_found() -> ApiError:
    return ApiError(
        status.HTTP_404_NOT_FOUND,
        "target_not_found",
        "We couldn't find that target. It may not exist or you may not have access.",
    )


def _record_failure(
    session: Session,
    attempt: IngestionAttempt,
    category: str,
) -> None:
    try:
        fail_attempt(session, attempt, category)
    except SQLAlchemyError:
        session.rollback()
        logger.exception(
            "Could not record failure for ingestion attempt %s",
            attempt.id,
        )


def _attempt_response(
    attempt: IngestionAttempt,
    skipped_reasons: dict[str, int] | None = None,
) -> IngestionRead:
    return IngestionRead(
        attempt_id=attempt.id,
        target_id=attempt.target_id,
        status=attempt.status,
        reviews_found=attempt.reviews_found,
        reviews_skipped=attempt.reviews_skipped,
        skipped_reasons=skipped_reasons or {},
        failure_category=attempt.failure_category,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
    )


@router.post("/{target_id}/ingestions", response_model=IngestionRead)
def start_ingestion(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    fetch: Annotated[Callable[[str], list[dict]], Depends(get_review_fetcher)],
) -> IngestionRead:
    """Collect, normalize, and persist reviews for an owned target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
    except SQLAlchemyError:
        logger.exception("Could not load target %s for user %s", target_id, user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    if target is None:
        raise _target_not_found()

    try:
        attempt = create_attempt(session, target.id)
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not create ingestion attempt for target %s", target.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    try:
        outcome = collect_reviews(target.source_url, fetch)
    except IngestionError as exc:
        logger.warning(
            "Ingestion failed for target %s (%s)",
            target.id,
            exc.category,
            exc_info=True,
        )
        _record_failure(session, attempt, exc.category)
        status_code, message = INGESTION_ERRORS.get(
            exc.category,
            INGESTION_ERRORS["unexpected"],
        )
        raise ApiError(
            status_code,
            f"ingestion_{exc.category}",
            message,
        ) from None

    if getattr(fetch, "reviewlens_live_provider", False):
        website_url, website_content = discover_website_context(target.source_url)
        target.website_url = website_url
        target.website_content = website_content
        target.website_status = (
            "found" if website_url and website_content else "not_found"
        )

    try:
        save_reviews(
            session,
            target_id=target.id,
            source_platform=target.platform,
            reviews=outcome.reviews,
            is_complete_dataset=outcome.is_complete_dataset,
        )
        completed = complete_attempt(
            session,
            attempt,
            reviews_found=outcome.reviews_found,
            reviews_skipped=outcome.reviews_skipped,
        )
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not persist ingestion for target %s", target.id)
        try:
            failed_attempt = session.get(IngestionAttempt, attempt.id)
            if failed_attempt is not None:
                fail_attempt(session, failed_attempt, "persistence_error")
        except SQLAlchemyError:
            session.rollback()
            logger.exception(
                "Could not record persistence failure for attempt %s",
                attempt.id,
            )
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "ingestion_persistence_error",
            INGESTION_ERRORS["persistence_error"][1],
        ) from None

    return _attempt_response(completed, outcome.skipped_reasons)


@router.get(
    "/{target_id}/ingestions/latest",
    response_model=IngestionRead | None,
)
def get_latest_ingestion(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> IngestionRead | None:
    """Return the latest persisted attempt after verifying target ownership."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()
        attempt = get_latest_attempt_for_target(session, target.id)
        return _attempt_response(attempt) if attempt is not None else None
    except ApiError:
        raise
    except SQLAlchemyError:
        logger.exception(
            "Could not load latest ingestion for target %s and user %s",
            target_id,
            user.id,
        )
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.post(
    "/{target_id}/reviews",
    response_model=ReviewRead,
    status_code=status.HTTP_201_CREATED,
)
def create_target_review(
    target_id: int,
    payload: ReviewCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ReviewRead:
    """Create a review only when the authenticated user owns its parent target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()
        return create_review(
            session,
            target_id=target.id,
            source_platform=target.platform,
            text=payload.text,
            rating=payload.rating,
        )
    except ApiError:
        raise
    except SQLAlchemyError:
        session.rollback()
        logger.exception(
            "Could not create review for target %s and user %s",
            target_id,
            user.id,
        )
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.get("/{target_id}/reviews", response_model=list[ReviewRead])
def get_target_reviews(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[ReviewRead]:
    """Return reviews only after verifying ownership of their parent target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()
        return list_reviews_for_target(session, target.id)
    except ApiError:
        raise
    except SQLAlchemyError:
        logger.exception("Could not load reviews for target %s", target_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


def _safe_csv_text(value: str | None) -> str:
    """Prevent untrusted text from being interpreted as a spreadsheet formula."""
    if value is None:
        return ""
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + value
    return value


@router.get("/{target_id}/reviews/export")
def export_target_reviews(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Export all persisted reviews for a target owned by the current user."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        reviews = list_reviews_for_target(session, target.id)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            [
                "review_id",
                "source_review_id",
                "source_platform",
                "reviewer_name",
                "rating",
                "text",
                "review_date",
                "created_at",
            ]
        )

        for review in reviews:
            writer.writerow(
                [
                    review.id,
                    _safe_csv_text(review.source_review_id),
                    _safe_csv_text(review.source_platform),
                    _safe_csv_text(review.reviewer_name),
                    review.rating,
                    _safe_csv_text(review.text),
                    _safe_csv_text(review.review_date),
                    review.created_at.isoformat() if review.created_at else "",
                ]
            )

        return Response(
            content=output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{filename_slug(target.name, target.id)}'
                    f'-reviews.csv"'
                ),
                "Cache-Control": "no-store",
            },
        )
    except ApiError:
        raise
    except SQLAlchemyError:
        logger.exception("Could not export reviews for target %s", target_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


class ReviewSummaryRead(BaseModel):
    target_id: int
    target_name: str
    review_count: int
    average_rating: float | None
    rating_distribution: dict[int, int]


@router.get("/{target_id}/summary", response_model=ReviewSummaryRead)
def get_target_review_summary(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ReviewSummaryRead:
    """Return deterministic review count and rating metrics for an owned target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()
        summary = summarize_reviews_for_target(session, target.id)
        return ReviewSummaryRead(
            target_id=target.id,
            target_name=target.name,
            review_count=summary["review_count"],
            average_rating=summary["average_rating"],
            rating_distribution=summary["rating_distribution"],
        )
    except ApiError:
        raise
    except SQLAlchemyError:
        logger.exception("Could not load summary for target %s", target_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None
