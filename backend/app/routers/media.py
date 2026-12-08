import logging
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_session
from app.errors import ApiError
from app.models import User
from app.repositories.media import (
    MediaPinNotFoundError,
    MediaValidationError,
    create_media_pin,
    delete_media_pin,
    list_media_for_target,
    update_media_pin_note,
)
from app.repositories.targets import get_target_for_owner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/targets")

MAX_NOTE_LENGTH = 500


class MediaPinCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    review_id: int
    image_url: str
    analyst_note: str | None = None

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("An image URL is required.")
        return cleaned

    @field_validator("analyst_note")
    @classmethod
    def check_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) > MAX_NOTE_LENGTH:
            raise ValueError(f"Use {MAX_NOTE_LENGTH} characters or fewer.")
        return cleaned or None


class MediaPinUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    analyst_note: str | None = None

    @field_validator("analyst_note")
    @classmethod
    def check_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) > MAX_NOTE_LENGTH:
            raise ValueError(f"Use {MAX_NOTE_LENGTH} characters or fewer.")
        return cleaned or None


class MediaPinRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_id: int
    review_id: int
    image_url: str
    analyst_note: str | None
    created_at: datetime


class MediaGalleryItemRead(BaseModel):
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


def _target_not_found() -> ApiError:
    return ApiError(
        status.HTTP_404_NOT_FOUND,
        "target_not_found",
        "We couldn't find that target. It may not exist or you may not have access.",
    )


@router.get("/{target_id}/media", response_model=list[MediaGalleryItemRead])
def get_target_media(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[MediaGalleryItemRead]:
    """List all persisted review photos and pin metadata for an owned target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        items = list_media_for_target(session, target)
        return [
            MediaGalleryItemRead(
                review_id=item.review_id,
                image_url=item.image_url,
                reviewer_name=item.reviewer_name,
                rating=item.rating,
                review_date=item.review_date,
                review_text=item.review_text,
                source_url=item.source_url,
                is_pinned=item.is_pinned,
                pin_id=item.pin_id,
                analyst_note=item.analyst_note,
            )
            for item in items
        ]
    except ApiError:
        raise
    except MediaValidationError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "invalid_media_url",
            str(exc),
        ) from None
    except SQLAlchemyError:
        logger.exception("Could not load media for target %s", target_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.post(
    "/{target_id}/media/pins",
    response_model=MediaPinRead,
    status_code=status.HTTP_201_CREATED,
)
def pin_target_media(
    target_id: int,
    payload: MediaPinCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> MediaPinRead:
    """Pin an ingested review photo under an owned target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        pin = create_media_pin(
            session,
            target_id=target.id,
            review_id=payload.review_id,
            image_url=payload.image_url,
            analyst_note=payload.analyst_note,
        )
        return MediaPinRead.model_validate(pin)
    except ApiError:
        raise
    except MediaValidationError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "invalid_media_pin",
            str(exc),
        ) from None
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not pin media for target %s", target_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.patch("/{target_id}/media/pins/{pin_id}", response_model=MediaPinRead)
def patch_target_media_pin(
    target_id: int,
    pin_id: int,
    payload: MediaPinUpdate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> MediaPinRead:
    """Update the analyst note on a pinned review photo."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        pin = update_media_pin_note(
            session,
            target_id=target.id,
            pin_id=pin_id,
            analyst_note=payload.analyst_note,
        )
        return MediaPinRead.model_validate(pin)
    except ApiError:
        raise
    except MediaPinNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "media_pin_not_found",
            "We couldn't find that pinned photo.",
        ) from None
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not update media pin %s", pin_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.delete(
    "/{target_id}/media/pins/{pin_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unpin_target_media(
    target_id: int,
    pin_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Remove a pinned review photo from an owned target."""
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        delete_media_pin(
            session,
            target_id=target.id,
            pin_id=pin_id,
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ApiError:
        raise
    except MediaPinNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "media_pin_not_found",
            "We couldn't find that pinned photo.",
        ) from None
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not delete media pin %s", pin_id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None
