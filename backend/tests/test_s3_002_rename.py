# Sprint 3: S3-002 rename a saved analysis (PATCH /api/targets/{id}/name).
# Demo: test_rename_changes_only_the_name
# Search a story ID (for example S3-002) to find its tests.
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from test_targets_api import GOOD_URL, bearer, make_target, saved_targets

from app.models import IngestionAttempt, Review
from app.routers import targets as targets_router


def rename(client, target_id, name, token="token-a"):
    return client.patch(
        f"/api/targets/{target_id}/name",
        json={"name": name},
        headers=bearer(token),
    )


def add_dataset(db, target_id):
    db.add_all(
        [
            Review(
                target_id=target_id,
                source_platform="google_maps",
                source_review_id="r1",
                text="Great crust.",
                rating=5,
            ),
            IngestionAttempt(
                target_id=target_id,
                status="succeeded",
                reviews_found=1,
                reviews_skipped=0,
            ),
        ]
    )
    db.commit()


def counts(db, target_id):
    db.rollback()
    reviews = db.scalar(
        select(func.count()).select_from(Review).where(Review.target_id == target_id)
    )
    attempts = db.scalar(
        select(func.count())
        .select_from(IngestionAttempt)
        .where(IngestionAttempt.target_id == target_id)
    )
    return reviews, attempts


# S3-002 (demo): renaming changes the name and nothing else
def test_rename_changes_only_the_name(client, db):
    target = make_target(client, "token-a", "Joe's Pizza Carmine St")
    add_dataset(db, target["id"])

    response = rename(client, target["id"], "  Joe's - weekend study  ")

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["name"]) == (target["id"], "Joe's - weekend study")
    assert body["source_url"] == GOOD_URL
    stored = saved_targets(db)[0]
    assert (stored.name, stored.source_url) == ("Joe's - weekend study", GOOD_URL)
    assert counts(db, target["id"]) == (1, 1)


# S3-002: a source_url or owner sent with a rename is ignored
def test_rename_ignores_other_fields(client, db):
    target = make_target(client, "token-a", "A cafe")

    response = client.patch(
        f"/api/targets/{target['id']}/name",
        json={
            "name": "Renamed",
            "source_url": "https://www.google.com/maps/place/Other/data=!1s0x9:0x9",
            "owner_id": 999,
        },
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    assert saved_targets(db)[0].source_url == GOOD_URL


# S3-002: blank, missing or too-long names are rejected and nothing changes
@pytest.mark.parametrize(
    "payload", [{"name": ""}, {"name": "   "}, {}, {"name": "x" * 256}]
)
def test_unusable_names_are_rejected(client, db, payload):
    target = make_target(client, "token-a", "A cafe")

    response = client.patch(
        f"/api/targets/{target['id']}/name", json=payload, headers=bearer("token-a")
    )

    assert response.status_code == 422
    assert "name" in response.json()["fieldErrors"]
    assert saved_targets(db)[0].name == "A cafe"


# S3-002: another user can't rename the analysis, and it stays unchanged
def test_another_user_cannot_rename(client, db):
    target = make_target(client, "token-a", "A cafe")

    foreign = rename(client, target["id"], "Hijacked", token="token-b")
    missing = rename(client, 987654321, "Hijacked", token="token-b")

    assert foreign.status_code == 404
    assert foreign.json() == missing.json()
    assert saved_targets(db)[0].name == "A cafe"


# S3-002: renaming requires login
def test_rename_requires_authentication(client, db):
    target = make_target(client, "token-a", "A cafe")

    response = client.patch(f"/api/targets/{target['id']}/name", json={"name": "X"})

    assert response.status_code == 401
    assert saved_targets(db)[0].name == "A cafe"


# S3-002: a database failure returns a safe error and keeps the old name
def test_rename_database_failure_is_safe(client, db, monkeypatch):
    target = make_target(client, "token-a", "A cafe")

    def fail(*_args, **_kwargs):
        raise OperationalError("UPDATE secret-sql", {}, Exception("db down"))

    monkeypatch.setattr(targets_router, "rename_target_for_owner", fail)

    response = rename(client, target["id"], "New name")

    assert response.status_code == 500
    assert response.json()["code"] == "unexpected"
    assert "secret-sql" not in response.text
    assert saved_targets(db)[0].name == "A cafe"
