"""Download endpoints for saved-analysis exports."""

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_session
from app.errors import ApiError
from app.models import User
from app.repositories.ingestions import get_latest_attempt_for_target
from app.repositories.media import list_pinned_media_for_target
from app.repositories.reviews import summarize_reviews_for_target
from app.repositories.targets import get_target_for_owner
from app.services.markdown_export import filename_slug, render_analysis_markdown
from app.services.qa import TargetNotFoundError, list_qa_history

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/targets")


def _target_not_found() -> ApiError:
    return ApiError(
        status.HTTP_404_NOT_FOUND,
        "target_not_found",
        "We couldn't find that target. It may not exist or you may not have access.",
    )


@router.get("/{target_id}/analysis/export")
def export_analysis_markdown(
    target_id: int,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Export a saved analysis and its associated persisted context.

    Ownership is verified before summaries, ingestion state, or Q&A are read.
    Q&A evidence is resolved by ``list_qa_history`` against this target's
    persisted review dataset; no client-supplied IDs or content are accepted.
    """
    try:
        target = get_target_for_owner(session, target_id, owner_id=user.id)
        if target is None:
            raise _target_not_found()

        summary = summarize_reviews_for_target(session, target.id)
        latest_attempt = get_latest_attempt_for_target(session, target.id)
        qa_history = list_qa_history(
            session,
            owner_id=user.id,
            target_id=target.id,
        )
        pinned_media = list_pinned_media_for_target(session, target)
        content = render_analysis_markdown(
            target=target,
            summary=summary,
            latest_attempt=latest_attempt,
            qa_history=qa_history,
            exported_at=datetime.now(UTC),
            pinned_media=pinned_media,
        )
        filename = f"{filename_slug(target.name, target.id)}-analysis.md"

        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except ApiError:
        raise
    except TargetNotFoundError:
        raise _target_not_found() from None
    except SQLAlchemyError:
        logger.exception(
            "Could not export Markdown analysis %s for user %s",
            target_id,
            user.id,
        )
        raise ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "unexpected",
            "Something went wrong on our side. Please try again.",
        ) from None
