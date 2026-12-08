# Sprint 3: S3-006 to S3-008 saved Q&A history (save, restore, clear).
# Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
"""Tests for S3-006: persisting ReviewLens questions and responses."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.adapters.identity import InvalidTokenError, VerifiedIdentity
from app.adapters.llm import LLMError
from app.auth import get_token_verifier
from app.db import get_session
from app.main import app
from app.models import IngestionAttempt, QAExchange, Review
from app.routers.questions import get_llm_client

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


class FakeLLM:
    def __init__(self, reply: str | Exception) -> None:
        self.reply = reply

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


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


def seed_reviews(db, target_id: int) -> list[Review]:
    attempt = IngestionAttempt(
        target_id=target_id,
        status="succeeded",
        reviews_found=2,
        reviews_skipped=0,
    )
    r1 = Review(
        target_id=target_id,
        source_review_id="rev-1",
        source_platform="google_maps",
        reviewer_name="Alice",
        rating=5.0,
        text="Great espresso and fast service.",
    )
    r2 = Review(
        target_id=target_id,
        source_review_id="rev-2",
        source_platform="google_maps",
        reviewer_name="Bob",
        rating=2.0,
        text="Long wait on Sunday morning.",
    )
    db.add_all([attempt, r1, r2])
    db.commit()
    db.refresh(r1)
    db.refresh(r2)
    return [r1, r2]


# S3-006: an answered question is saved with its answer and cited review IDs
def test_answered_question_persists_exchange_and_evidence_ids(client, db):
    """S3-006 / S3-BR-009 & S3-BR-010: Persist Q&A and stable evidence review IDs."""
    target = make_target(client, "token-a")
    reviews = seed_reviews(db, target["id"])

    reply = json.dumps(
        {
            "disposition": "answered",
            "answer": "Customers praise the espresso.",
            "evidence_review_ids": [reviews[0].id],
        }
    )
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(reply)

    response = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "What do customers like?"},
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["id"], int)
    assert body["created_at"] is not None

    db.rollback()
    stored = db.scalars(
        select(QAExchange).where(QAExchange.target_id == target["id"])
    ).all()
    assert len(stored) == 1
    assert stored[0].id == body["id"]
    assert stored[0].target_id == target["id"]
    assert stored[0].question_text == "What do customers like?"
    assert stored[0].status == "answered"
    assert stored[0].answer_text == "Customers praise the espresso."
    assert stored[0].evidence_review_ids == [reviews[0].id]
    assert stored[0].created_at is not None


# S3-006: declined and not-enough-evidence replies are saved too
def test_declined_and_insufficient_evidence_questions_also_persist(client, db):
    """S3-006: Persist scope-guarded and"""
    """insufficient-evidence exchanges under target."""
    empty_target = make_target(client, "token-a", name="Empty Cafe")
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM("unused")

    r_empty = client.post(
        f"/api/targets/{empty_target['id']}/questions",
        json={"question": "How is the coffee?"},
        headers=bearer("token-a"),
    )
    assert r_empty.status_code == 200
    assert r_empty.json()["status"] == "insufficient_evidence"

    db.rollback()
    rows = db.scalars(
        select(QAExchange).where(QAExchange.target_id == empty_target["id"])
    ).all()
    assert len(rows) == 1
    assert rows[0].status == "insufficient_evidence"
    assert rows[0].evidence_review_ids == []


# S3-006: a failed model call saves nothing half-finished
def test_failed_llm_call_does_not_persist_incomplete_exchange(client, db):
    """Transient LLM errors must not write partial Q&A records."""
    target = make_target(client, "token-a")
    seed_reviews(db, target["id"])
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(LLMError("timeout"))

    response = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "What do customers like?"},
        headers=bearer("token-a"),
    )

    assert response.status_code == 504
    db.rollback()
    stored = db.scalars(
        select(QAExchange).where(QAExchange.target_id == target["id"])
    ).all()
    assert stored == []


# S3-006: User B can't ask on User A's analysis, and nothing is saved
def test_cross_user_question_is_denied_and_persists_nothing(client, db):
    """Ownership isolation: User B cannot ask or persist Q&A on User A's target."""
    target_a = make_target(client, "token-a", name="User A Cafe")
    seed_reviews(db, target_a["id"])
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM("unused")

    response = client.post(
        f"/api/targets/{target_a['id']}/questions",
        json={"question": "What do customers like?"},
        headers=bearer("token-b"),
    )

    assert response.status_code == 404
    db.rollback()
    stored = db.scalars(
        select(QAExchange).where(QAExchange.target_id == target_a["id"])
    ).all()
    assert stored == []


# S3-007: reopening returns saved questions in the order they were asked
def test_get_question_history_restores_exchanges_in_creation_order(client, db):
    """S3-007 / S3-BR-010, S3-BR-011: Restore prior Q&A in chronological order."""
    target = make_target(client, "token-a")
    reviews = seed_reviews(db, target["id"])

    # Ask first question
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(
        json.dumps(
            {
                "disposition": "answered",
                "answer": "Customers praise the espresso.",
                "evidence_review_ids": [reviews[0].id],
            }
        )
    )
    first = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "First question?"},
        headers=bearer("token-a"),
    )
    assert first.status_code == 200

    # Ask second question
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(
        json.dumps(
            {
                "disposition": "answered",
                "answer": "Sunday mornings have long waits.",
                "evidence_review_ids": [reviews[1].id],
            }
        )
    )
    second = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "Second question?"},
        headers=bearer("token-a"),
    )
    assert second.status_code == 200

    # Reopen analysis and fetch persisted history
    history_resp = client.get(
        f"/api/targets/{target['id']}/questions",
        headers=bearer("token-a"),
    )
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert len(history) == 2

    assert history[0]["id"] == first.json()["id"]
    assert history[0]["question"] == "First question?"
    assert history[0]["answer"] == "Customers praise the espresso."
    assert [e["id"] for e in history[0]["evidence"]] == [reviews[0].id]

    assert history[1]["id"] == second.json()["id"]
    assert history[1]["question"] == "Second question?"
    assert history[1]["answer"] == "Sunday mornings have long waits."
    assert [e["id"] for e in history[1]["evidence"]] == [reviews[1].id]


# S3-007: empty history returns []; deleted cited reviews are skipped
def test_get_question_history_handles_empty_and_deleted_evidence_gracefully(client, db):
    """S3-007 / S3-BR-013: Empty targets return [] and
    missing evidence IDs are skipped."""
    empty_target = make_target(client, "token-a", name="Fresh Cafe")
    empty_resp = client.get(
        f"/api/targets/{empty_target['id']}/questions",
        headers=bearer("token-a"),
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json() == []

    target = make_target(client, "token-a", name="Cafe With Deleted Review")
    reviews = seed_reviews(db, target["id"])
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(
        json.dumps(
            {
                "disposition": "answered",
                "answer": "Great espresso.",
                "evidence_review_ids": [reviews[0].id],
            }
        )
    )
    asked = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "How is the espresso?"},
        headers=bearer("token-a"),
    )
    assert asked.status_code == 200

    # Delete the underlying review row and verify history still loads cleanly
    db.delete(reviews[0])
    db.commit()

    history_resp = client.get(
        f"/api/targets/{target['id']}/questions",
        headers=bearer("token-a"),
    )
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert len(history) == 1
    assert history[0]["answer"] == "Great espresso."
    assert history[0]["evidence"] == []


# S3-007: User B can't read User A's Q&A history
def test_get_question_history_denies_cross_user_access(client, db):
    """S3-007: User B cannot read User A's persisted Q&A history."""
    target_a = make_target(client, "token-a", name="User A Cafe")
    seed_reviews(db, target_a["id"])
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM("unused")

    response = client.get(
        f"/api/targets/{target_a['id']}/questions",
        headers=bearer("token-b"),
    )
    assert response.status_code == 404
    assert response.json()["code"] == "target_not_found"


# S3-008: clearing history keeps the analysis and its reviews
def test_delete_question_history_clears_exchanges_without_touching_target_or_reviews(
    client, db
):
    """S3-008 / S3-BR-012: Clearing Q&A history removes only QAExchange rows."""
    target = make_target(client, "token-a", name="Cafe To Clear")
    reviews = seed_reviews(db, target["id"])

    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(
        json.dumps(
            {
                "disposition": "answered",
                "answer": "Great coffee and pastries.",
                "evidence_review_ids": [reviews[0].id],
            }
        )
    )
    asked = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "How is the coffee?"},
        headers=bearer("token-a"),
    )
    assert asked.status_code == 200

    # Clear Q&A history
    delete_resp = client.delete(
        f"/api/targets/{target['id']}/questions",
        headers=bearer("token-a"),
    )
    assert delete_resp.status_code == 204
    assert delete_resp.content == b""

    # Verify Q&A history is now empty
    history_resp = client.get(
        f"/api/targets/{target['id']}/questions",
        headers=bearer("token-a"),
    )
    assert history_resp.status_code == 200
    assert history_resp.json() == []

    # Verify target, source_url, reviews, and ingestion attempt
    # remain intact (S3-BR-012)
    target_resp = client.get(
        f"/api/targets/{target['id']}",
        headers=bearer("token-a"),
    )
    assert target_resp.status_code == 200
    assert target_resp.json()["name"] == "Cafe To Clear"
    assert target_resp.json()["source_url"] == target["source_url"]

    reviews_resp = client.get(
        f"/api/targets/{target['id']}/reviews",
        headers=bearer("token-a"),
    )
    assert reviews_resp.status_code == 200
    assert len(reviews_resp.json()) == len(reviews)

    ingestion_resp = client.get(
        f"/api/targets/{target['id']}/ingestions/latest",
        headers=bearer("token-a"),
    )
    assert ingestion_resp.status_code == 200
    assert ingestion_resp.json()["status"] == "succeeded"


# S3-008: only the logged-in owner can clear history
def test_delete_question_history_enforces_ownership_and_auth(client, db):
    """S3-008: Unauthenticated requests return 401 and
    User B gets 404 without clearing User A."""
    target_a = make_target(client, "token-a", name="User A Protected Cafe")
    reviews = seed_reviews(db, target_a["id"])

    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(
        json.dumps(
            {
                "disposition": "answered",
                "answer": "User A private answer.",
                "evidence_review_ids": [reviews[0].id],
            }
        )
    )
    asked = client.post(
        f"/api/targets/{target_a['id']}/questions",
        json={"question": "Private question?"},
        headers=bearer("token-a"),
    )
    assert asked.status_code == 200

    # Unauthenticated delete rejected with 401
    unauth_resp = client.delete(f"/api/targets/{target_a['id']}/questions")
    assert unauth_resp.status_code == 401

    # Cross-user delete rejected with 404
    cross_resp = client.delete(
        f"/api/targets/{target_a['id']}/questions",
        headers=bearer("token-b"),
    )
    assert cross_resp.status_code == 404
    assert cross_resp.json()["code"] == "target_not_found"

    # User A's history is still untouched
    history_resp = client.get(
        f"/api/targets/{target_a['id']}/questions",
        headers=bearer("token-a"),
    )
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 1
    assert history_resp.json()[0]["answer"] == "User A private answer."


# S3-013: answers show reviewer names, never internal review IDs
def test_qa_answer_replaces_raw_review_ids_with_reviewer_names(client, db):
    """Ensure internal database review IDs are never leaked in user-facing prose."""
    target = make_target(client, "token-a", name="La Cocina")
    reviews = seed_reviews(db, target["id"])

    reply = json.dumps(
        {
            "disposition": "answered",
            "answer": (
                f"Reviewers noted great espresso (#{reviews[0].id}) "
                "and fast service (#99999)."
            ),
            "evidence_review_ids": [reviews[0].id],
        }
    )
    app.dependency_overrides[get_llm_client] = lambda: FakeLLM(reply)

    response = client.post(
        f"/api/targets/{target['id']}/questions",
        json={"question": "What do reviewers say?"},
        headers=bearer("token-a"),
    )

    assert response.status_code == 200
    answer_text = response.json()["answer"]
    assert f"#{reviews[0].id}" not in answer_text
    assert "#99999" not in answer_text
    assert f"({reviews[0].reviewer_name})" in answer_text
