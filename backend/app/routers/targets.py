import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_session
from app.errors import ApiError
from app.models import PLATFORM_GOOGLE_MAPS, AnalysisTarget, User
from app.repositories.targets import (
    copy_target_for_owner,
    create_target,
    delete_target_for_owner,
    get_target_for_owner,
    list_targets_for_owner,
    rename_target_for_owner,
    update_target_for_owner,
)
from app.schemas import AnalysisRename, TargetCreate, TargetRead, TargetUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/targets")


@router.post("", status_code=status.HTTP_201_CREATED, response_model=TargetRead)
def create_analysis_target(
    payload: TargetCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnalysisTarget:
    try:
        return create_target(
            session,
            owner_id=user.id,  # only ever the verified user
            name=payload.name,
            platform=PLATFORM_GOOGLE_MAPS,
            source_url=payload.source_url,
        )
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not create a target for user %s", user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.get("", response_model=list[TargetRead])
def list_my_targets(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[AnalysisTarget]:
    try:
        return list_targets_for_owner(session, owner_id=user.id)
    except SQLAlchemyError:
        logger.exception("Could not list targets for user %s", user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None


@router.patch("/{target_id}", response_model=TargetRead)
def update_my_target(
    target_id: int,
    payload: TargetUpdate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnalysisTarget:
    try:
        target = update_target_for_owner(
            session,
            target_id,
            owner_id=user.id,
            **payload.model_dump(exclude_unset=True, exclude_none=True),
        )
    except SQLAlchemyError:
        session.rollback()
        logger.exception(
            "Could not update target %s for user %s",
            target_id,
            user.id,
        )
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    if target is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "target_not_found",
            "We couldn't find that target. It may not exist or you may not "
            "have access.",
        )

    return target


def _not_found() -> ApiError:
    return ApiError(
        status.HTTP_404_NOT_FOUND,
        "target_not_found",
        "We couldn't find that target. It may not exist or you may not have access.",
    )


@router.patch("/{target_id}/name", response_model=TargetRead)
def rename_my_analysis(
    target_id: int,
    payload: AnalysisRename,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnalysisTarget:
    """Rename an owned analysis (S3-002). Changes the display name only."""
    try:
        target = rename_target_for_owner(
            session, target_id, owner_id=user.id, name=payload.name
        )
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not rename target %s for user %s", target_id, user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    if target is None:
        raise _not_found()
    return target


@router.delete("/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_analysis(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    """Delete an owned analysis and its reviews and ingestion history (S3-005)."""
    try:
        deleted = delete_target_for_owner(session, target_id, owner_id=user.id)
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not delete target %s for user %s", target_id, user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    if not deleted:
        raise _not_found()


@router.post(
    "/{target_id}/copy",
    status_code=status.HTTP_201_CREATED,
    response_model=TargetRead,
)
def save_my_analysis_as(
    target_id: int,
    payload: AnalysisRename,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnalysisTarget:
    """Save As (S3-003): a separate copy of an owned analysis with a new name."""
    try:
        copy = copy_target_for_owner(
            session, target_id, owner_id=user.id, name=payload.name
        )
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Could not copy target %s for user %s", target_id, user.id)
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None

    if copy is None:
        raise _not_found()
    return copy


@router.get("/{target_id}", response_model=TargetRead)
def get_my_target(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnalysisTarget:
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
        # Same response whether it doesn't exist or belongs to someone else.
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "target_not_found",
            "We couldn't find that target. It may not exist or you may not "
            "have access.",
        )

    return target
