import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.identity import VerifiedIdentity
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import (
    PLATFORM_GOOGLE_MAPS,
    Review,
    TargetMediaPin,
)


class FakeVerifier:
    def verify(self, token: str) -> VerifiedIdentity:
        if token == "token-a":
            return VerifiedIdentity(firebase_uid="uid-a", email="a@example.com")
        if token == "token-b":
            return VerifiedIdentity(firebase_uid="uid-b", email="b@example.com")
        raise ValueError("Invalid token")


@pytest.fixture
def client(db: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://test:test@localhost/test")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "test-project")
    monkeypatch.setenv("FIREBASE_CREDENTIALS_PATH", "secrets/test.json")
    monkeypatch.setenv("REVIEW_PROVIDER_API_KEY", "test-key")

    def override_session():
        yield db

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_token_verifier] = FakeVerifier
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_target(client: TestClient, token: str, name: str = "Sample Cafe") -> dict:
    response = client.post(
        "/api/targets",
        json={
            "name": name,
            "platform": PLATFORM_GOOGLE_MAPS,
            "source_url": "https://www.google.com/maps/place/Sample+Cafe",
        },
        headers=bearer(token),
    )
    assert response.status_code == 201
    return response.json()


def seed_reviews_with_photos(db: Session, target_id: int) -> list[Review]:
    reviews = [
        Review(
            target_id=target_id,
            source_review_id="rev-photo-1",
            source_platform=PLATFORM_GOOGLE_MAPS,
            reviewer_name="Alice",
            rating=5.0,
            text="Loved the latte art!",
            review_date="2026-03-01",
            image_urls=[
                "https://lh3.googleusercontent.com/p/latte-1=w800",
                "https://lh3.googleusercontent.com/p/pastry-2=w800",
            ],
        ),
        Review(
            target_id=target_id,
            source_review_id="rev-no-photo",
            source_platform=PLATFORM_GOOGLE_MAPS,
            reviewer_name="Bob",
            rating=4.0,
            text="Solid service, no photos attached.",
            review_date="2026-03-02",
            image_urls=None,
        ),
    ]
    db.add_all(reviews)
    db.commit()
    for review in reviews:
        db.refresh(review)
    return reviews


def test_owner_can_list_pin_annotate_and_unpin_media(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-01: Owner can list review photos and manage persistent media pins."""
    target = make_target(client, "token-a", name="Blue Bottle Cafe")
    reviews = seed_reviews_with_photos(db, target["id"])
    photo_url = "https://lh3.googleusercontent.com/p/latte-1=w800"

    # Initial listing shows unpinned photos with verified source_url
    initial = client.get(
        f"/api/targets/{target['id']}/media",
        headers=bearer("token-a"),
    )
    assert initial.status_code == 200
    items = initial.json()
    assert len(items) == 2
    assert items[0]["image_url"] == photo_url
    assert items[0]["reviewer_name"] == "Alice"
    assert items[0]["source_url"] == target["source_url"]
    assert items[0]["is_pinned"] is False
    assert items[0]["pin_id"] is None

    # Pin the photo with an analyst note
    pinned = client.post(
        f"/api/targets/{target['id']}/media/pins",
        json={
            "review_id": reviews[0].id,
            "image_url": photo_url,
            "analyst_note": "Highlights signature espresso presentation",
        },
        headers=bearer("token-a"),
    )
    assert pinned.status_code == 201
    pin_body = pinned.json()
    assert pin_body["analyst_note"] == "Highlights signature espresso presentation"

    # Listing reflects pinned status and note
    after_pin = client.get(
        f"/api/targets/{target['id']}/media",
        headers=bearer("token-a"),
    )
    assert after_pin.status_code == 200
    pinned_item = after_pin.json()[0]
    assert pinned_item["is_pinned"] is True
    assert pinned_item["pin_id"] == pin_body["id"]
    assert pinned_item["analyst_note"] == "Highlights signature espresso presentation"

    # Update analyst note via PATCH
    patched = client.patch(
        f"/api/targets/{target['id']}/media/pins/{pin_body['id']}",
        json={"analyst_note": "Updated note for client report"},
        headers=bearer("token-a"),
    )
    assert patched.status_code == 200
    assert patched.json()["analyst_note"] == "Updated note for client report"

    # Unpin via DELETE
    deleted = client.delete(
        f"/api/targets/{target['id']}/media/pins/{pin_body['id']}",
        headers=bearer("token-a"),
    )
    assert deleted.status_code == 204

    db.rollback()
    remaining = db.scalars(
        select(TargetMediaPin).where(TargetMediaPin.target_id == target["id"])
    ).all()
    assert remaining == []


def test_save_as_clones_pinned_media_independently(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-01 + S3-BR-005/006: Save As copies pins without mutating the original."""
    original = make_target(client, "token-a", name="Original Roastery")
    reviews = seed_reviews_with_photos(db, original["id"])
    photo_url = "https://lh3.googleusercontent.com/p/latte-1=w800"

    pin_resp = client.post(
        f"/api/targets/{original['id']}/media/pins",
        json={
            "review_id": reviews[0].id,
            "image_url": photo_url,
            "analyst_note": "Original note",
        },
        headers=bearer("token-a"),
    )
    assert pin_resp.status_code == 201

    copy_resp = client.post(
        f"/api/targets/{original['id']}/save-as",
        json={"name": "Cloned Roastery"},
        headers=bearer("token-a"),
    )
    assert copy_resp.status_code == 201
    copy_id = copy_resp.json()["id"]

    copy_media = client.get(
        f"/api/targets/{copy_id}/media",
        headers=bearer("token-a"),
    ).json()
    assert copy_media[0]["is_pinned"] is True
    assert copy_media[0]["analyst_note"] == "Original note"

    # Mutating the copy's pin does not mutate the original's pin
    client.patch(
        f"/api/targets/{copy_id}/media/pins/{copy_media[0]['pin_id']}",
        json={"analyst_note": "Modified on copy only"},
        headers=bearer("token-a"),
    )

    orig_media = client.get(
        f"/api/targets/{original['id']}/media",
        headers=bearer("token-a"),
    ).json()
    assert orig_media[0]["analyst_note"] == "Original note"


def test_media_non_happy_paths_enforce_ownership_and_validation(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-01 non-happy-path: rejects cross-user access,
    cross-target reviews, and unsafe URLs."""
    target_a = make_target(client, "token-a", name="User A Cafe")
    target_b = make_target(client, "token-b", name="User B Cafe")
    reviews_a = seed_reviews_with_photos(db, target_a["id"])
    photo_url = "https://lh3.googleusercontent.com/p/latte-1=w800"

    pin_resp = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={"review_id": reviews_a[0].id, "image_url": photo_url},
        headers=bearer("token-a"),
    )
    assert pin_resp.status_code == 201
    pin_id = pin_resp.json()["id"]

    # 1. Unauthenticated access returns 401
    assert client.get(f"/api/targets/{target_a['id']}/media").status_code == 401

    # 2. Cross-user GET, POST, PATCH, DELETE return 404
    assert (
        client.get(
            f"/api/targets/{target_a['id']}/media",
            headers=bearer("token-b"),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/targets/{target_a['id']}/media/pins",
            json={"review_id": reviews_a[0].id, "image_url": photo_url},
            headers=bearer("token-b"),
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/targets/{target_a['id']}/media/pins/{pin_id}",
            json={"analyst_note": "Hijack"},
            headers=bearer("token-b"),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/targets/{target_a['id']}/media/pins/{pin_id}",
            headers=bearer("token-b"),
        ).status_code
        == 404
    )

    # 3. Pinning a review_id belonging to another target is rejected (422)
    cross_target_pin = client.post(
        f"/api/targets/{target_b['id']}/media/pins",
        json={"review_id": reviews_a[0].id, "image_url": photo_url},
        headers=bearer("token-b"),
    )
    assert cross_target_pin.status_code == 422

    # 4. Unsafe URL scheme (javascript:) is rejected (422)
    unsafe_url_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={
            "review_id": reviews_a[0].id,
            "image_url": "javascript:alert(1)",
        },
        headers=bearer("token-a"),
    )
    assert unsafe_url_pin.status_code == 422

    # 5. Unverified URL not present on that review is rejected (422)
    unverified_url_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={
            "review_id": reviews_a[0].id,
            "image_url": "https://evil.example.com/injected.jpg",
        },
        headers=bearer("token-a"),
    )
    assert unverified_url_pin.status_code == 422

    # 6. Duplicate pin on the same target/review/URL is rejected (422)
    dup_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={"review_id": reviews_a[0].id, "image_url": photo_url},
        headers=bearer("token-a"),
    )
    assert dup_pin.status_code == 422
