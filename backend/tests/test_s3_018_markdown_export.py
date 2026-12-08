# Sprint 3: S3-018 Markdown export of an analysis.
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
"""S3-018: Markdown analysis export content and ownership boundaries."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.identity import InvalidTokenError, VerifiedIdentity
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import IngestionAttempt, QAExchange, Review

USER_A = VerifiedIdentity(uid="uid-a", email="a@example.com")
USER_B = VerifiedIdentity(uid="uid-b", email="b@example.com")
GOOD_URL = "https://www.google.com/maps/place/Example+Cafe/data=!1s0x1:0x2"


class FakeVerifier:
    tokens = {"token-a": USER_A, "token-b": USER_B}

    def verify(self, token: str) -> VerifiedIdentity:
        if token not in self.tokens:
            raise InvalidTokenError
        return self.tokens[token]

    def revoke(self, uid: str) -> None:
        pass


@pytest.fixture
def client(db, session_factory):
    def session_override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_token_verifier] = lambda: FakeVerifier()
    app.dependency_overrides[get_session] = session_override
    yield TestClient(app)
    app.dependency_overrides.clear()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_target(client: TestClient, token: str, name: str = "Blue Bottle Mint Plaza"):
    response = client.post(
        "/api/targets",
        json={"name": name, "source_url": GOOD_URL},
        headers=bearer(token),
    )
    assert response.status_code == 201
    return response.json()


def seed_analysis_context(db, target_id: int) -> Review:
    review = Review(
        target_id=target_id,
        source_review_id="source-review-1",
        source_platform="google_maps",
        reviewer_name="Taylor",
        rating=5.0,
        text="Excellent espresso and friendly staff.",
        review_date="2026-11-30",
    )
    attempt = IngestionAttempt(
        target_id=target_id,
        status="succeeded",
        reviews_found=1,
        reviews_skipped=0,
        started_at=datetime(2026, 11, 30, 10, 0, 0),
        completed_at=datetime(2026, 11, 30, 10, 0, 5),
    )
    db.add_all([review, attempt])
    db.commit()
    db.refresh(review)
    exchange = QAExchange(
        target_id=target_id,
        question_text="What do customers like?",
        status="answered",
        answer_text="Customers praise the espresso and friendly staff.",
        reviews_used=1,
        reviews_total=1,
        evidence_review_ids=[review.id],
    )
    db.add(exchange)
    db.commit()
    return review


# S3-018: the export has the name, source, summary, Q&A and evidence
def test_owner_downloads_markdown_with_analysis_ingestion_qa_and_evidence(client, db):
    target = make_target(client, "token-a")
    review = seed_analysis_context(db, target["id"])

    response = client.get(
        f"/api/targets/{target['id']}/analysis/export",
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert (
        'filename="blue-bottle-mint-plaza-analysis.md"'
        in response.headers["content-disposition"]
    )

    markdown = response.text
    assert "# Blue Bottle Mint Plaza" in markdown
    assert f"**Analysis ID:** {target['id']}" in markdown
    assert "**Platform:** Google Maps" in markdown
    assert r"www\.google\.com/maps/place/Example\+Cafe/data=\!1s0x1:0x2" in markdown
    assert "**Persisted reviews:** 1" in markdown
    assert "**Average rating:** 5.0 / 5" in markdown
    assert "**Latest ingestion status:** succeeded" in markdown
    assert "What do customers like?" in markdown
    assert "Customers praise the espresso and friendly staff\\." in markdown
    assert f"Review #{review.id}" in markdown
    assert "Excellent espresso and friendly staff\\." in markdown
    assert "Exported from ReviewLens" in markdown


# S3-018: User B can't export User A's analysis, and nothing leaks
def test_markdown_export_is_denied_to_another_user_without_leaking_data(client, db):
    target = make_target(client, "token-a", "Private User A Analysis")
    seed_analysis_context(db, target["id"])

    response = client.get(
        f"/api/targets/{target['id']}/analysis/export",
        headers=bearer("token-b"),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "target_not_found"
    assert "Private User A Analysis" not in response.text
    assert "Excellent espresso" not in response.text


# S3-018: exporting requires login
def test_markdown_export_requires_authentication(client, db):
    target = make_target(client, "token-a")

    response = client.get(f"/api/targets/{target['id']}/analysis/export")

    assert response.status_code == 401


# S3-018: an analysis with no Q&A history still exports
def test_markdown_export_handles_analysis_without_qa_history(client):
    target = make_target(client, "token-a", "Fresh Cafe")

    response = client.get(
        f"/api/targets/{target['id']}/analysis/export",
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    assert "# Fresh Cafe" in response.text
    assert "No questions or answers have been saved" in response.text
    assert "No ingestion attempt recorded" in response.text
