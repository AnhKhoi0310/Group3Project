"""Human-readable Markdown exports for saved ReviewLens analyses."""

import re
import unicodedata
from datetime import datetime

from app.models import AnalysisTarget, IngestionAttempt, Review

_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|>])")


def filename_slug(name: str, target_id: int) -> str:
    """Return a filesystem-safe, meaningful filename component."""
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    return slug or f"analysis-{target_id}"


def _escape_markdown(value: object | None) -> str:
    """Escape untrusted values so they cannot inject Markdown structure."""
    if value is None:
        return ""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", str(value))


def _quote(value: str) -> str:
    """Render untrusted multiline text as a Markdown blockquote."""
    lines = value.splitlines() or [""]
    return "\n".join(f"> {_escape_markdown(line)}" for line in lines)


def _timestamp(value: datetime | None) -> str:
    if value is None:
        return "Not available"
    return value.isoformat(sep=" ", timespec="seconds")


def render_analysis_markdown(
    *,
    target: AnalysisTarget,
    summary: dict,
    latest_attempt: IngestionAttempt | None,
    qa_history: list,
    exported_at: datetime,
    pinned_media: list | None = None,
) -> str:
    """Render an owned target and its persisted context as Markdown.

    ``qa_history`` must be resolved through ``list_qa_history`` so evidence
    contains only Review rows belonging to this target's current dataset.
    """
    platform = target.platform.replace("_", " ").title()
    lines = [
        f"# {_escape_markdown(target.name)}",
        "",
        "## Analysis",
        "",
        f"- **Analysis ID:** {target.id}",
        f"- **Platform:** {_escape_markdown(platform)}",
        f"- **Source URL:** {_escape_markdown(target.source_url)}",
        f"- **Created:** {_timestamp(target.created_at)}",
        f"- **Last updated:** {_timestamp(target.updated_at)}",
        "",
        "## Ingestion summary",
        "",
        f"- **Persisted reviews:** {summary['review_count']}",
    ]

    average = summary.get("average_rating")
    lines.append(
        f"- **Average rating:** {average:.1f} / 5"
        if average is not None
        else "- **Average rating:** No ratings yet"
    )

    distribution = summary.get("rating_distribution") or {}
    distribution_text = ", ".join(
        f"{star} star: {distribution.get(star, distribution.get(str(star), 0))}"
        for star in range(1, 6)
    )
    lines.append(f"- **Rating distribution:** {distribution_text}")

    if latest_attempt is None:
        lines.extend(["- **Latest ingestion:** No ingestion attempt recorded"])
    else:
        lines.extend(
            [
                "- **Latest ingestion status:** "
                f"{_escape_markdown(latest_attempt.status)}",
                "- **Reviews found in latest attempt:** "
                f"{latest_attempt.reviews_found}",
                "- **Reviews skipped in latest attempt:** "
                f"{latest_attempt.reviews_skipped}",
                f"- **Attempt started:** {_timestamp(latest_attempt.started_at)}",
                f"- **Attempt completed:** {_timestamp(latest_attempt.completed_at)}",
            ]
        )
        if latest_attempt.failure_category:
            lines.append(
                "- **Failure category:** "
                f"{_escape_markdown(latest_attempt.failure_category)}"
            )

    curated = list(pinned_media or [])
    lines.extend(["", "## Curated review media", ""])
    if not curated:
        lines.append("No review media has been pinned for this analysis.")
    else:
        lines.append(f"**{len(curated)} pinned photo(s)**")
        for index, item in enumerate(curated, start=1):
            reviewer = item.reviewer_name or "Anonymous"
            header = (
                f"{index}. Review #{item.review_id} · "
                f"{_escape_markdown(reviewer)} · {item.rating:g} / 5"
            )
            if item.review_date:
                header += f" · {_escape_markdown(item.review_date)}"
            lines.extend(
                [
                    "",
                    f"### {header}",
                    "",
                    f"- **Image URL:** {_escape_markdown(item.image_url)}",
                    f"- **Source listing:** {_escape_markdown(item.source_url)}",
                ]
            )
            if item.analyst_note:
                lines.extend(
                    [
                        "",
                        "**Analyst note**",
                        "",
                        _quote(item.analyst_note),
                    ]
                )
    lines.extend(["", "## Saved Q&A history", ""])
    if not qa_history:
        lines.append("No questions or answers have been saved for this analysis.")
    else:
        lines.append(f"**{len(qa_history)} saved exchange(s)**")
        for index, exchange in enumerate(qa_history, start=1):
            lines.extend(
                [
                    "",
                    f"### {index}. "
                    f"{_escape_markdown(exchange.status.replace('_', ' ').title())}",
                    "",
                    f"- **Asked:** {_timestamp(exchange.created_at)}",
                    "- **Reviews considered:** "
                    f"{exchange.reviews_used} of {exchange.reviews_total}",
                    "",
                    "**Question**",
                    "",
                    _quote(exchange.question),
                    "",
                    "**ReviewLens answer**",
                    "",
                    _quote(exchange.answer),
                    "",
                    "**Supporting review evidence**",
                    "",
                ]
            )

            evidence: list[Review] = list(exchange.evidence or [])
            if not evidence:
                lines.append("No supporting review evidence was saved for this answer.")
            else:
                for review in evidence:
                    reviewer = review.reviewer_name or "Anonymous"
                    metadata = (
                        f"Review #{review.id} · {_escape_markdown(reviewer)} · "
                        f"{review.rating:g} / 5"
                    )
                    if review.review_date:
                        metadata += f" · {_escape_markdown(review.review_date)}"
                    lines.extend(
                        [
                            f"**{metadata}**",
                            "",
                            _quote(review.text),
                            "",
                        ]
                    )

    lines.extend(
        [
            "",
            "---",
            "",
            f"*Exported from ReviewLens on {_timestamp(exported_at)} (UTC).*",
            "",
        ]
    )
    return "\n".join(lines)
