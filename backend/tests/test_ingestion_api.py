"""Review and ingestion API tests against real MySQL. Needs TEST_DATABASE_URL."""

import csv
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.adapters.identity import InvalidTokenError, VerifiedIdentity
from app.adapters.review_source import ReviewSourceError
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import IngestionAttempt, Review
from app.routers import ingestions as ingestions_router
from app.routers.ingestions import get_review_fetcher

USER_A = VerifiedIdentity(uid="uid-a", email="a@example.com")
USER_B = VerifiedIdentity(uid="uid-b", email="b@example.com")
GOOD_URL = "https://www.google.com/maps/place/Example+Cafe/data=!1s0x1:0x2"
GOOD_REVIEW = {"review_id": "r1", "rating": 5, "snippet": "Great coffee"}


class FakeVerifier:
    tokens = {"token-a": USER_A, "token-b": USER_B}

    def verify(self, token):
        if token not in self.tokens:
            raise InvalidTokenError
        return self.tokens[token]

    def revoke(self, uid):
        pass


class FakeFetcher:
    """Stands in for the review provider. Records every call."""

    def __init__(self):
        self.calls = []
        self.result = []
        self.error = None

    def __call__(self, source_url):
        self.calls.append(source_url)
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture
def fetcher():
    return FakeFetcher()


@pytest.fixture
def client(db, session_factory, fetcher):
    def session_override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_token_verifier] = lambda: FakeVerifier()
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_review_fetcher] = lambda: fetcher
    yield TestClient(app)
    app.dependency_overrides.clear()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def make_target(client, token, name):
    response = client.post(
        "/api/targets",
        json={"name": name, "source_url": GOOD_URL},
        headers=bearer(token),
    )
    assert response.status_code == 201
    return response.json()


def ingest(client, target_id, token="token-a", **kwargs):
    return client.post(
        f"/api/targets/{target_id}/ingestions", headers=bearer(token), **kwargs
    )


def review_count(db):
    return db.scalar(select(func.count()).select_from(Review))


def ingestion_attempt_count(db):
    return db.scalar(select(func.count()).select_from(IngestionAttempt))


def test_owner_can_start_ingestion_from_the_stored_source_url(client, fetcher):
    target = make_target(client, "token-a", "A cafe")
    fetcher.result = [GOOD_REVIEW]

    response = ingest(client, target["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["attempt_id"] == 1
    assert body["target_id"] == target["id"]
    assert body["status"] == "succeeded"
    assert body["reviews_found"] == 1
    assert body["reviews_skipped"] == 0
    assert body["started_at"] is not None
    assert body["completed_at"] is not None
    assert body["failure_category"] is None

    assert fetcher.calls == [GOOD_URL]


def test_client_supplied_source_and_owner_are_ignored(client, fetcher):
    target = make_target(client, "token-a", "A cafe")

    response = ingest(
        client,
        target["id"],
        json={"source_url": "https://evil.example/", "owner_id": 999},
    )

    assert response.status_code == 200
    assert fetcher.calls == [GOOD_URL]


def test_another_users_target_is_denied_before_any_processing(client, fetcher, db):
    target = make_target(client, "token-a", "A cafe")

    response = ingest(client, target["id"], token="token-b")

    assert response.status_code == 404
    assert response.json()["code"] == "target_not_found"
    assert "A cafe" not in response.text
    assert GOOD_URL not in response.text
    assert fetcher.calls == []

    # Unauthorized ingestion must not create an attempt or a review.
    assert ingestion_attempt_count(db) == 0
    assert review_count(db) == 0


def test_missing_and_foreign_targets_get_identical_responses(client, fetcher):
    target = make_target(client, "token-a", "A cafe")

    foreign = ingest(client, target["id"], token="token-b")
    missing = ingest(client, 999999, token="token-b")

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert fetcher.calls == []


@pytest.mark.parametrize(
    "headers", [{}, bearer("forged-token"), {"Authorization": "Basic abc"}]
)
def test_unauthenticated_ingestion_is_rejected_without_processing(
    client, fetcher, headers
):
    target = make_target(client, "token-a", "A cafe")

    response = client.post(f"/api/targets/{target['id']}/ingestions", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"
    assert "A cafe" not in response.text
    assert fetcher.calls == []


def test_reviews_without_text_or_rating_are_skipped_not_counted(client, fetcher):
    target = make_target(client, "token-a", "A cafe")
    fetcher.result = [
        GOOD_REVIEW,
        {"review_id": "r2", "rating": 4},
        {"review_id": "r3", "snippet": "No rating"},
    ]

    body = ingest(client, target["id"]).json()

    assert body["reviews_found"] == 1
    assert body["reviews_skipped"] == 2


def test_an_empty_provider_result_reports_zero_and_invents_nothing(client, fetcher):
    target = make_target(client, "token-a", "A cafe")
    fetcher.result = []

    body = ingest(client, target["id"]).json()

    assert body["reviews_found"] == 0
    assert body["reviews_skipped"] == 0


@pytest.mark.parametrize(
    ("category", "status_code"),
    [
        ("invalid_source", 422),
        ("provider_timeout", 504),
        ("provider_quota", 429),
        ("provider_unavailable", 502),
        ("unexpected", 502),
    ],
)
def test_provider_failures_are_distinct_and_never_leak_details(
    client, fetcher, category, status_code
):
    target = make_target(client, "token-a", "A cafe")
    fetcher.error = ReviewSourceError(category, "secret-provider-details")

    response = ingest(client, target["id"])

    assert response.status_code == status_code
    assert response.json()["code"] == f"ingestion_{category}"
    assert "secret-provider-details" not in response.text
    assert "Traceback" not in response.text


def test_malformed_provider_data_fails_cleanly(client, fetcher):
    target = make_target(client, "token-a", "A cafe")
    fetcher.result = [{"rating": 9, "snippet": "Impossible rating"}]

    response = ingest(client, target["id"])

    assert response.status_code == 502
    assert response.json()["code"] == "ingestion_unexpected"


def test_database_failure_returns_a_safe_error_and_skips_the_provider(
    client, fetcher, monkeypatch
):
    def fail(*args, **kwargs):
        raise OperationalError("SELECT secret-sql", {}, Exception("db host down"))

    monkeypatch.setattr(ingestions_router, "get_target_for_owner", fail)

    response = ingest(client, 1)

    assert response.status_code == 500
    assert response.json()["code"] == "unexpected"
    assert "secret-sql" not in response.text
    assert "db host down" not in response.text
    assert fetcher.calls == []


def test_owner_can_create_and_retrieve_a_review(client, db):
    target = make_target(client, "token-a", "A cafe")

    create_response = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={
            "text": "Excellent coffee and friendly staff",
            "rating": 4.5,
        },
        headers=bearer("token-a"),
    )

    assert create_response.status_code == 201

    created = create_response.json()
    assert created["target_id"] == target["id"]
    assert created["source_platform"] == target["platform"]
    assert created["text"] == "Excellent coffee and friendly staff"
    assert created["rating"] == 4.5
    assert created["source_review_id"] is None
    assert created["reviewer_name"] is None
    assert created["review_date"] is None

    # The review must be persisted and associated with the correct target.
    stored_reviews = db.scalars(
        select(Review).where(Review.target_id == target["id"])
    ).all()

    assert len(stored_reviews) == 1
    assert stored_reviews[0].text == "Excellent coffee and friendly staff"
    assert stored_reviews[0].rating == 4.5
    assert stored_reviews[0].source_platform == target["platform"]

    get_response = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-a"),
    )

    assert get_response.status_code == 200
    assert len(get_response.json()) == 1
    assert get_response.json()[0]["id"] == created["id"]


def test_client_cannot_choose_review_target_or_platform(client, db):
    target_a = make_target(client, "token-a", "A cafe")
    target_b = make_target(client, "token-a", "B cafe")

    response = client.post(
        f"/api/targets/{target_a['id']}/reviews",
        json={
            "text": "Review for target A",
            "rating": 5,
            "target_id": target_b["id"],
            "source_platform": "attacker_platform",
            "owner_id": 999,
        },
        headers=bearer("token-a"),
    )

    assert response.status_code == 201
    body = response.json()

    assert body["target_id"] == target_a["id"]
    assert body["source_platform"] == target_a["platform"]
    assert body["target_id"] != target_b["id"]
    assert body["source_platform"] != "attacker_platform"

    assert review_count(db) == 1


def test_another_user_cannot_create_a_review_under_a_foreign_target(client, db):
    target = make_target(client, "token-a", "A cafe")

    response = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={"text": "Forged review", "rating": 1},
        headers=bearer("token-b"),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "target_not_found"

    # No review or ingestion attempt may be created for the foreign target.
    assert review_count(db) == 0
    assert ingestion_attempt_count(db) == 0


def test_foreign_and_missing_review_targets_get_identical_responses(client):
    target = make_target(client, "token-a", "A cafe")

    foreign = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={"text": "Forged review", "rating": 1},
        headers=bearer("token-b"),
    )

    missing = client.post(
        "/api/targets/999999/reviews",
        json={"text": "Forged review", "rating": 1},
        headers=bearer("token-b"),
    )

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_another_user_cannot_retrieve_a_foreign_targets_reviews(client, db):
    target = make_target(client, "token-a", "A cafe")

    create_response = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={"text": "Private review text", "rating": 5},
        headers=bearer("token-a"),
    )

    assert create_response.status_code == 201
    assert review_count(db) == 1

    response = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-b"),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "target_not_found"
    assert "Private review text" not in response.text


def test_missing_and_foreign_review_reads_get_identical_responses(client):
    target = make_target(client, "token-a", "A cafe")

    foreign = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-b"),
    )

    missing = client.get(
        "/api/targets/999999/reviews",
        headers=bearer("token-b"),
    )

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


@pytest.mark.parametrize(
    "headers", [{}, bearer("forged-token"), {"Authorization": "Basic abc"}]
)
def test_unauthenticated_review_creation_is_rejected(client, db, headers):
    target = make_target(client, "token-a", "A cafe")

    response = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={"text": "Unauthorized review", "rating": 5},
        headers=headers,
    )

    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"
    assert review_count(db) == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "", "rating": 5},
        {"text": "   ", "rating": 5},
        {"text": "Review with invalid rating", "rating": 0},
        {"text": "Review with invalid rating", "rating": 6},
    ],
)
def test_invalid_review_input_is_rejected_without_persistence(client, db, payload):
    target = make_target(client, "token-a", "A cafe")

    response = client.post(
        f"/api/targets/{target['id']}/reviews",
        json=payload,
        headers=bearer("token-a"),
    )

    assert response.status_code == 422
    assert review_count(db) == 0


# S3-017: Export the full persisted review dataset as CSV.
def test_owner_can_export_reviews_as_csv(client):
    target = make_target(client, "token-a", "Export cafe")

    texts = [
        'Great coffee, friendly staff and "excellent" service',
        "First line\nSecond line",
        "=1+1",
    ]

    for index, text in enumerate(texts):
        created = client.post(
            f"/api/targets/{target['id']}/reviews",
            json={"text": text, "rating": index + 3},
            headers=bearer("token-a"),
        )
        assert created.status_code == 201

    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"

    rows = list(csv.DictReader(io.StringIO(response.text)))

    assert len(rows) == 3
    assert set(rows[0]) == {
        "review_id",
        "source_review_id",
        "source_platform",
        "reviewer_name",
        "rating",
        "text",
        "review_date",
        "created_at",
    }

    exported_texts = {row["text"] for row in rows}

    # Commas, quotation marks, and multiline text are preserved.
    assert texts[0] in exported_texts
    assert texts[1] in exported_texts

    # Spreadsheet formula text is safely escaped.
    assert "'=1+1" in exported_texts


# S3-017: Exporting an empty dataset produces a valid header-only file.
def test_empty_target_exports_csv_headers(client):
    target = make_target(client, "token-a", "Empty cafe")

    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-a"),
    )

    assert response.status_code == 200

    reader = csv.DictReader(io.StringIO(response.text))

    assert reader.fieldnames is not None
    assert "review_id" in reader.fieldnames
    assert "text" in reader.fieldnames
    assert list(reader) == []


# S3-017: An owner can export more than 50 persisted reviews.
def test_export_includes_more_than_50_reviews(client):
    target = make_target(client, "token-a", "Large cafe")

    for index in range(75):
        response = client.post(
            f"/api/targets/{target['id']}/reviews",
            json={"text": f"Review number {index + 1}", "rating": 4},
            headers=bearer("token-a"),
        )
        assert response.status_code == 201

    response = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-a"),
    )

    assert response.status_code == 200

    rows = list(csv.DictReader(io.StringIO(response.text)))

    assert len(rows) == 75
    assert {row["text"] for row in rows} == {
        f"Review number {index + 1}" for index in range(75)
    }


# S3-017: Another user's reviews must never be exported.
def test_foreign_target_csv_export_is_denied(client):
    target = make_target(client, "token-a", "Private cafe")

    created = client.post(
        f"/api/targets/{target['id']}/reviews",
        json={"text": "Private customer feedback", "rating": 5},
        headers=bearer("token-a"),
    )
    assert created.status_code == 201

    foreign = client.get(
        f"/api/targets/{target['id']}/reviews/export",
        headers=bearer("token-b"),
    )

    missing = client.get(
        "/api/targets/999999/reviews/export",
        headers=bearer("token-b"),
    )

    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "target_not_found"
    assert "Private customer feedback" not in foreign.text
