# Sprint 3: S3-009, S3-010, S3-012 refreshing an existing analysis.
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
"""Tests for S3-009: re-ingesting an existing analysis target."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.adapters.identity import InvalidTokenError, VerifiedIdentity
from app.adapters.review_source import ReviewSourceError
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import AnalysisTarget, IngestionAttempt, Review, User
from app.repositories.reviews import save_reviews
from app.routers.ingestions import get_review_fetcher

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


def make_target(client: TestClient, token: str, name: str = "Example Cafe") -> dict:
    response = client.post(
        "/api/targets",
        json={"name": name, "source_url": GOOD_URL},
        headers=bearer(token),
    )
    assert response.status_code == 201
    return response.json()


def raw_review(
    review_id: str,
    *,
    author: str = "Reviewer",
    rating: float = 5.0,
    snippet: str = "Great spot.",
    date: str = "2 days ago",
) -> dict:
    return {
        "review_id": review_id,
        "user": {"name": author},
        "rating": rating,
        "snippet": snippet,
        "date": date,
    }


# S3-009: a partial refresh adds new reviews and keeps the old ones
def test_reingest_merges_partial_batch_and_keeps_existing_reviews_current(client, db):
    """S3-009 / S3-BR-014: Re-ingesting merges new reviews
    without dropping absent ones."""
    target = make_target(client, "token-a")

    # Initial ingestion collects rev-1 and rev-2
    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [
            raw_review("rev-1", author="Alice", rating=5.0, snippet="Original text 1"),
            raw_review("rev-2", author="Bob", rating=4.0, snippet="Original text 2"),
        ]
    )
    first = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["reviews_found"] == 2

    # Second (throttled/partial) re-ingestion returns rev-2 and new rev-3,
    # omitting rev-1
    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [
            raw_review("rev-2", author="Bob", rating=4.0, snippet="Original text 2"),
            raw_review("rev-3", author="Cara", rating=3.0, snippet="New review 3"),
        ]
    )
    second = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert second.status_code == 200
    second_body = second.json()

    # Distinguishes the new attempt from the initial ingestion
    assert second_body["attempt_id"] != first_body["attempt_id"]
    assert second_body["status"] == "succeeded"
    assert second_body["reviews_found"] == 2

    # Only one AnalysisTarget exists, and all 3 reviews are present and intact
    db.rollback()
    targets = db.scalars(select(AnalysisTarget)).all()
    assert len(targets) == 1

    reviews_resp = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-a"),
    )
    assert reviews_resp.status_code == 200
    by_source_id = {r["source_review_id"]: r for r in reviews_resp.json()}
    assert set(by_source_id.keys()) == {"rev-1", "rev-2", "rev-3"}
    assert by_source_id["rev-1"]["text"] == "Original text 1"
    assert by_source_id["rev-2"]["text"] == "Original text 2"
    assert by_source_id["rev-3"]["text"] == "New review 3"

    attempts = db.scalars(
        select(IngestionAttempt).where(IngestionAttempt.target_id == target["id"])
    ).all()
    assert len(attempts) == 2


# S3-012: a failed refresh leaves the last good dataset unchanged
def test_failed_reingest_preserves_previously_collected_dataset(client, db):
    """S3-009 / S3-BR-014: A failed re-ingestion leaves existing reviews intact."""
    target = make_target(client, "token-a")

    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [raw_review("rev-1", snippet="Saved before outage")]
    )
    first = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert first.status_code == 200

    def failing_fetch(_url: str) -> list[dict]:
        raise ReviewSourceError("provider_quota", "Quota exceeded")

    app.dependency_overrides[get_review_fetcher] = lambda: failing_fetch
    failed = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert failed.status_code == 429

    reviews_resp = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-a"),
    )
    assert reviews_resp.status_code == 200
    assert len(reviews_resp.json()) == 1
    assert reviews_resp.json()[0]["text"] == "Saved before outage"


# S3-009: missing reviews are removed only for a confirmed full dataset
def test_complete_dataset_confirmation_removes_absent_reviews_only_when_confirmed(db):
    """S3-009 / S3-BR-015: Absent reviews are
    removed only when is_complete_dataset=True."""
    user = User(firebase_uid="uid-complete", email="complete@example.com")
    db.add(user)
    db.commit()
    db.refresh(user)

    target = AnalysisTarget(
        owner_id=user.id,
        name="Complete Dataset Cafe",
        platform="google_maps",
        source_url=GOOD_URL,
    )
    db.add(target)
    db.commit()
    db.refresh(target)

    save_reviews(
        db,
        target.id,
        "google_maps",
        [
            {"review_id": "rev-1", "rating": 5.0, "text": "First"},
            {"review_id": "rev-2", "rating": 4.0, "text": "Second"},
        ],
    )
    db.commit()

    # Partial update (is_complete_dataset=False): rev-1 remains
    save_reviews(
        db,
        target.id,
        "google_maps",
        [{"review_id": "rev-2", "rating": 4.0, "text": "Second"}],
        is_complete_dataset=False,
    )
    db.commit()
    partial_rows = db.scalars(select(Review).where(Review.target_id == target.id)).all()
    assert {r.source_review_id for r in partial_rows} == {"rev-1", "rev-2"}

    # Confirmed complete dataset (is_complete_dataset=True): absent rev-1 is removed
    save_reviews(
        db,
        target.id,
        "google_maps",
        [{"review_id": "rev-2", "rating": 4.0, "text": "Second"}],
        is_complete_dataset=True,
    )
    db.commit()
    complete_rows = db.scalars(
        select(Review).where(Review.target_id == target.id)
    ).all()
    assert {r.source_review_id for r in complete_rows} == {"rev-2"}


# S3-009: User B can't refresh User A's analysis
def test_reingest_denies_cross_user_access(client):
    """S3-009: User B cannot trigger re-ingestion on User A's target."""
    target_a = make_target(client, "token-a", name="User A Cafe")
    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [raw_review("rev-1")]
    )

    resp = client.post(
        f"/api/targets/{target_a['id']}/ingestions",
        headers=bearer("token-b"),
    )
    assert resp.status_code == 404
    assert resp.json()["code"] == "target_not_found"


# S3-010: after a refresh, the merged and updated reviews become current
def test_refresh_promotes_accumulated_dataset(client, db):
    """S3-010: Successful refresh updates the current dataset."""
    target = make_target(client, "token-a")

    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [
            raw_review("rev-1", rating=3.0, snippet="Original review"),
            raw_review("rev-2", rating=4.0, snippet="Retained review"),
        ]
    )

    first = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert first.status_code == 200

    app.dependency_overrides[get_review_fetcher] = lambda: (
        lambda _url: [
            raw_review("rev-1", rating=5.0, snippet="Updated review"),
            raw_review("rev-3", rating=3.0, snippet="New review"),
        ]
    )

    second = client.post(
        f"/api/targets/{target['id']}/ingestions",
        headers=bearer("token-a"),
    )
    assert second.status_code == 200
    assert second.json()["status"] == "succeeded"

    response = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-a"),
    )
    assert response.status_code == 200

    reviews = {r["source_review_id"]: r for r in response.json()}

    assert len(reviews) == 3
    assert reviews["rev-1"]["text"] == "Updated review"
    assert reviews["rev-1"]["rating"] == 5.0
    assert reviews["rev-2"]["text"] == "Retained review"
    assert reviews["rev-3"]["text"] == "New review"

    from app.repositories.reviews import summarize_reviews_for_target

    db.rollback()
    summary = summarize_reviews_for_target(db, target["id"])

    assert summary["review_count"] == 3
    assert summary["average_rating"] == 4.0
    assert summary["rating_distribution"][3] == 1
    assert summary["rating_distribution"][4] == 1
    assert summary["rating_distribution"][5] == 1
