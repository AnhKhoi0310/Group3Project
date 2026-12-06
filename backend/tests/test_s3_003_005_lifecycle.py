# Sprint 3: S3-003 Save As, S3-004 reopen, S3-005 delete an owned analysis.
# Demo: test_save_as_creates_a_separate_analysis,
#       test_deleting_removes_the_analysis_and_its_data
# Search a story ID (for example S3-005) to find its tests.
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from test_s1_022_s1_023 import FakeVerifier
from test_targets_api import bearer, make_target

from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import AnalysisTarget, IngestionAttempt, QAExchange, Review
from app.repositories import targets as targets_repository
from app.routers import targets as targets_router

PHOTO = "https://lh3.googleusercontent.com/p1"


def add_dataset(db, target_id, texts=("Great crust.", "Long wait.")):
    for index, text in enumerate(texts):
        db.add(
            Review(
                target_id=target_id,
                source_platform="google_maps",
                source_review_id=f"r{index}",
                reviewer_name=f"Reviewer {index}",
                text=text,
                rating=5 - index,
                review_date="2 weeks ago",
                image_urls=[PHOTO] if index == 0 else None,
            )
        )
    db.add(
        IngestionAttempt(
            target_id=target_id,
            status="succeeded",
            reviews_found=len(texts),
            reviews_skipped=1,
        )
    )
    db.commit()


def count(db, model, target_id):
    db.rollback()
    return db.scalar(
        select(func.count()).select_from(model).where(model.target_id == target_id)
    )


def save_as(client, target_id, name, token="token-a"):
    return client.post(
        f"/api/targets/{target_id}/copy", json={"name": name}, headers=bearer(token)
    )


def get(client, path, token="token-a"):
    return client.get(path, headers=bearer(token))


# --- S3-005 Delete ---


# S3-005 (demo): deleting removes the analysis, its reviews and ingestion runs
def test_deleting_removes_the_analysis_and_its_data(client, db):
    target = make_target(client, "token-a", "Disposable")
    keep = make_target(client, "token-a", "Keep me")
    add_dataset(db, target["id"])
    add_dataset(db, keep["id"])

    response = client.delete(f"/api/targets/{target['id']}", headers=bearer("token-a"))

    assert response.status_code == 204
    assert get(client, f"/api/targets/{target['id']}").status_code == 404
    listed = [t["id"] for t in get(client, "/api/targets").json()]
    assert listed == [keep["id"]]
    assert count(db, Review, target["id"]) == 0
    assert count(db, IngestionAttempt, target["id"]) == 0
    assert count(db, Review, keep["id"]) == 2


# S3-005: another user can't delete the analysis, and nothing is removed
def test_another_user_cannot_delete(client, db):
    target = make_target(client, "token-a", "Mine")
    add_dataset(db, target["id"])

    foreign = client.delete(f"/api/targets/{target['id']}", headers=bearer("token-b"))
    missing = client.delete("/api/targets/987654321", headers=bearer("token-b"))

    assert foreign.status_code == 404
    assert foreign.json() == missing.json()
    assert get(client, f"/api/targets/{target['id']}").status_code == 200
    assert count(db, Review, target["id"]) == 2


# S3-005: deleting twice returns 404 the second time
def test_deleting_twice_is_not_found(client, db):
    target = make_target(client, "token-a", "Once")
    path = f"/api/targets/{target['id']}"

    assert client.delete(path, headers=bearer("token-a")).status_code == 204
    assert client.delete(path, headers=bearer("token-a")).status_code == 404


# S3-005: deleting requires login
def test_delete_requires_authentication(client, db):
    target = make_target(client, "token-a", "Mine")

    assert client.delete(f"/api/targets/{target['id']}").status_code == 401
    assert get(client, f"/api/targets/{target['id']}").status_code == 200


# S3-005: a database failure returns a safe error and deletes nothing
def test_delete_database_failure_is_safe(client, db, monkeypatch):
    target = make_target(client, "token-a", "Mine")

    def fail(*_args, **_kwargs):
        raise OperationalError("DELETE secret-sql", {}, Exception("db down"))

    monkeypatch.setattr(targets_router, "delete_target_for_owner", fail)
    response = client.delete(f"/api/targets/{target['id']}", headers=bearer("token-a"))

    assert response.status_code == 500
    assert "secret-sql" not in response.text
    assert get(client, f"/api/targets/{target['id']}").status_code == 200


# --- S3-003 Save As ---


# S3-003 (demo): Save As creates a separate analysis with the same dataset
def test_save_as_creates_a_separate_analysis(client, db):
    original = make_target(client, "token-a", "Joe's Pizza")
    add_dataset(db, original["id"])

    response = save_as(client, original["id"], "  Joe's Pizza - copy  ")

    assert response.status_code == 201
    copy = response.json()
    assert copy["id"] != original["id"]
    assert copy["name"] == "Joe's Pizza - copy"
    assert copy["source_url"] == original["source_url"]
    assert copy["platform"] == original["platform"]

    def reviews(target_id):
        rows = get(client, f"/api/targets/{target_id}/reviews").json()
        return sorted(
            (r["source_review_id"], r["text"], r["rating"], r["image_urls"])
            for r in rows
        )

    assert reviews(copy["id"]) == reviews(original["id"])
    summary = get(client, f"/api/targets/{copy['id']}/summary").json()
    assert summary["review_count"] == 2
    latest = get(client, f"/api/targets/{copy['id']}/ingestions/latest").json()
    assert (latest["status"], latest["reviews_skipped"]) == ("succeeded", 1)


# S3-003: renaming the copy doesn't rename the original
def test_renaming_the_copy_leaves_the_original(client, db):
    original = make_target(client, "token-a", "Original")
    copy = save_as(client, original["id"], "Copy").json()

    client.patch(
        f"/api/targets/{copy['id']}/name",
        json={"name": "Copy renamed"},
        headers=bearer("token-a"),
    )

    assert get(client, f"/api/targets/{original['id']}").json()["name"] == "Original"


# S3-003: deleting the copy doesn't delete the original or its reviews
def test_deleting_the_copy_leaves_the_original(client, db):
    original = make_target(client, "token-a", "Original")
    add_dataset(db, original["id"])
    copy = save_as(client, original["id"], "Copy").json()

    client.delete(f"/api/targets/{copy['id']}", headers=bearer("token-a"))

    assert get(client, f"/api/targets/{original['id']}").status_code == 200
    assert count(db, Review, original["id"]) == 2


# S3-003: new reviews collected for the copy don't appear in the original
def test_refreshing_the_copy_leaves_the_original(client, db, session_factory):
    original = make_target(client, "token-a", "Original")
    add_dataset(db, original["id"])
    copy = save_as(client, original["id"], "Copy").json()

    with session_factory() as session:
        session.add(
            Review(
                target_id=copy["id"],
                source_platform="google_maps",
                source_review_id="new-one",
                text="Only in the copy.",
                rating=3,
            )
        )
        session.commit()

    assert count(db, Review, copy["id"]) == 3
    assert count(db, Review, original["id"]) == 2
    texts = [
        r["text"] for r in get(client, f"/api/targets/{original['id']}/reviews").json()
    ]
    assert "Only in the copy." not in texts


# S3-003: another user can't copy the analysis, and no copy is made
def test_another_user_cannot_save_as(client, db):
    original = make_target(client, "token-a", "Mine")
    add_dataset(db, original["id"])

    response = save_as(client, original["id"], "Stolen", token="token-b")

    assert response.status_code == 404
    assert get(client, "/api/targets", token="token-b").json() == []
    db.rollback()
    assert db.scalar(select(func.count()).select_from(AnalysisTarget)) == 1


# S3-003: Save As needs a usable name
@pytest.mark.parametrize("payload", [{"name": "   "}, {}, {"name": "x" * 256}])
def test_save_as_rejects_unusable_names(client, db, payload):
    original = make_target(client, "token-a", "Mine")

    response = client.post(
        f"/api/targets/{original['id']}/copy", json=payload, headers=bearer("token-a")
    )

    assert response.status_code == 422
    assert "name" in response.json()["fieldErrors"]
    assert len(get(client, "/api/targets").json()) == 1


# S3-003: a failure part-way through leaves no partial copy
def test_save_as_failure_leaves_no_partial_copy(client, db, monkeypatch):
    original = make_target(client, "token-a", "Mine")
    add_dataset(db, original["id"])

    class FailsMidCopy:
        """Raises while ingestion history is copied, after reviews were added."""

        def __iter__(self):
            raise OperationalError("INSERT secret-sql", {}, Exception("db down"))

    monkeypatch.setattr(targets_repository, "ATTEMPT_COPY_FIELDS", FailsMidCopy())

    response = save_as(client, original["id"], "Copy")

    assert response.status_code == 500
    assert "secret-sql" not in response.text
    assert [t["name"] for t in get(client, "/api/targets").json()] == ["Mine"]
    db.rollback()
    assert db.scalar(select(func.count()).select_from(Review)) == 2


# --- S3-004 Reopen ---


# S3-004: a later session reopens the saved analysis with its state intact
def test_reopening_in_a_new_session_restores_the_analysis(client, db, session_factory):
    target = make_target(client, "token-a", "Joe's Pizza")
    add_dataset(db, target["id"])
    client.patch(
        f"/api/targets/{target['id']}/name",
        json={"name": "Joe's - weekend"},
        headers=bearer("token-a"),
    )

    def session_override():
        with session_factory() as session:
            yield session

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_token_verifier] = lambda: FakeVerifier()
    app.dependency_overrides[get_session] = session_override
    later = TestClient(app)
    try:
        listed = get(later, "/api/targets").json()
        reopened = get(later, f"/api/targets/{target['id']}").json()
        summary = get(later, f"/api/targets/{target['id']}/summary").json()
        reviews = get(later, f"/api/targets/{target['id']}/reviews").json()
        latest = get(later, f"/api/targets/{target['id']}/ingestions/latest").json()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)

    assert [t["name"] for t in listed] == ["Joe's - weekend"]
    assert reopened["name"] == "Joe's - weekend"
    assert reopened["source_url"] == target["source_url"]
    assert summary["review_count"] == 2
    assert {r["text"] for r in reviews} == {"Great crust.", "Long wait."}
    assert latest["status"] == "succeeded"


# --- Interaction with Q&A history (S3-006) ---


def add_exchange(db, target_id, question):
    db.add(
        QAExchange(
            target_id=target_id,
            question_text=question,
            status="answered",
            answer_text="From the reviews.",
            evidence_review_ids=[],
        )
    )
    db.commit()


# S3-005: deleting an analysis also deletes its Q&A history
def test_deleting_removes_the_analysis_qa_history(client, db):
    target = make_target(client, "token-a", "With history")
    keep = make_target(client, "token-a", "Keep me")
    add_exchange(db, target["id"], "What do people like?")
    add_exchange(db, keep["id"], "Is it busy?")

    client.delete(f"/api/targets/{target['id']}", headers=bearer("token-a"))

    assert count(db, QAExchange, target["id"]) == 0
    assert count(db, QAExchange, keep["id"]) == 1


# S3-003: Save As does not copy Q&A history; the copy starts empty
def test_save_as_does_not_copy_qa_history(client, db):
    original = make_target(client, "token-a", "Original")
    add_dataset(db, original["id"])
    add_exchange(db, original["id"], "What do people like?")

    copy = save_as(client, original["id"], "Copy").json()

    assert count(db, QAExchange, copy["id"]) == 0
    assert count(db, QAExchange, original["id"]) == 1
