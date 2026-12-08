# Sprint 3 team feature: S3-EXT-01 to 03 curated review media (pins and notes).
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.identity import InvalidTokenError, VerifiedIdentity
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import (
    PLATFORM_GOOGLE_MAPS,
    Review,
    TargetMediaPin,
)

USER_A = VerifiedIdentity(uid="uid-a", email="a@example.com")
USER_B = VerifiedIdentity(uid="uid-b", email="b@example.com")
GOOD_URL = "https://www.google.com/maps/place/Sample+Cafe/data=!1s0x1:0x2"


class FakeVerifier:
    tokens = {"token-a": USER_A, "token-b": USER_B}

    def verify(self, token: str) -> VerifiedIdentity:
        if token not in self.tokens:
            raise InvalidTokenError
        return self.tokens[token]

    def revoke(self, uid: str) -> None:
        pass


@pytest.fixture
def client(db: Session, session_factory):
    def session_override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_token_verifier] = lambda: FakeVerifier()
    app.dependency_overrides[get_session] = session_override
    yield TestClient(app)
    app.dependency_overrides.clear()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_target(client: TestClient, token: str, name: str = "Sample Cafe") -> dict:
    response = client.post(
        "/api/targets",
        json={"name": name, "source_url": GOOD_URL},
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


# S3-EXT-01: the owner can list, pin, annotate and unpin review photos
def test_owner_can_list_pin_annotate_and_unpin_media(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-01: Owner can list review photos and manage persistent media pins."""
    target = make_target(client, "token-a", name="Blue Bottle Cafe")
    reviews = seed_reviews_with_photos(db, target["id"])
    photo_url = "https://lh3.googleusercontent.com/p/latte-1=w800"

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

    after_pin = client.get(
        f"/api/targets/{target['id']}/media",
        headers=bearer("token-a"),
    )
    assert after_pin.status_code == 200
    pinned_item = after_pin.json()[0]
    assert pinned_item["is_pinned"] is True
    assert pinned_item["pin_id"] == pin_body["id"]
    assert pinned_item["analyst_note"] == "Highlights signature espresso presentation"

    patched = client.patch(
        f"/api/targets/{target['id']}/media/pins/{pin_body['id']}",
        json={"analyst_note": "Updated note for client report"},
        headers=bearer("token-a"),
    )
    assert patched.status_code == 200
    assert patched.json()["analyst_note"] == "Updated note for client report"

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


# S3-EXT-01: Save As copies pins; editing the copy leaves the original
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
        f"/api/targets/{original['id']}/copy",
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


# S3-EXT-01: other users, other targets' reviews and unsafe URLs are refused
def test_media_non_happy_paths_enforce_ownership_and_validation(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-01 non-happy-path: rejects cross-user access, cross-target reviews,
    and unsafe URLs."""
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

    assert client.get(f"/api/targets/{target_a['id']}/media").status_code == 401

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

    cross_target_pin = client.post(
        f"/api/targets/{target_b['id']}/media/pins",
        json={"review_id": reviews_a[0].id, "image_url": photo_url},
        headers=bearer("token-b"),
    )
    assert cross_target_pin.status_code == 422

    unsafe_url_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={
            "review_id": reviews_a[0].id,
            "image_url": "javascript:alert(1)",
        },
        headers=bearer("token-a"),
    )
    assert unsafe_url_pin.status_code == 422

    unverified_url_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={
            "review_id": reviews_a[0].id,
            "image_url": "https://evil.example.com/injected.jpg",
        },
        headers=bearer("token-a"),
    )
    assert unverified_url_pin.status_code == 422

    dup_pin = client.post(
        f"/api/targets/{target_a['id']}/media/pins",
        json={"review_id": reviews_a[0].id, "image_url": photo_url},
        headers=bearer("token-a"),
    )
    assert dup_pin.status_code == 422


# S3-EXT-03: the Markdown export lists only pinned media
def test_markdown_export_includes_curated_review_media_only(
    client: TestClient, db: Session
) -> None:
    """S3-EXT-03: Markdown export includes pinned media and analyst notes."""
    target = make_target(client, "token-a", name="Export Media Cafe")
    reviews = seed_reviews_with_photos(db, target["id"])
    pinned_url = "https://lh3.googleusercontent.com/p/latte-1=w800"
    unpinned_url = "https://lh3.googleusercontent.com/p/pastry-2=w800"

    empty_export = client.get(
        f"/api/targets/{target['id']}/analysis/export",
        headers=bearer("token-a"),
    )
    assert empty_export.status_code == 200
    assert "## Curated review media" in empty_export.text
    assert "No review media has been pinned for this analysis." in empty_export.text

    pin_resp = client.post(
        f"/api/targets/{target['id']}/media/pins",
        json={
            "review_id": reviews[0].id,
            "image_url": pinned_url,
            "analyst_note": "Featured latte art #1",
        },
        headers=bearer("token-a"),
    )
    assert pin_resp.status_code == 201

    populated_export = client.get(
        f"/api/targets/{target['id']}/analysis/export",
        headers=bearer("token-a"),
    )
    assert populated_export.status_code == 200
    body = populated_export.text
    assert "## Curated review media" in body
    assert "**1 pinned photo(s)**" in body
    assert "Alice" in body
    assert "latte\\-1" in body
    assert "Featured latte art \\#1" in body
    assert unpinned_url not in body
