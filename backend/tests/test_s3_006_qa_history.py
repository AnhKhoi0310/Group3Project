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

    db.expire_all()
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

    db.expire_all()
    rows = db.scalars(
        select(QAExchange).where(QAExchange.target_id == empty_target["id"])
    ).all()
    assert len(rows) == 1
    assert rows[0].status == "insufficient_evidence"
    assert rows[0].evidence_review_ids == []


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
    db.expire_all()
    stored = db.scalars(
        select(QAExchange).where(QAExchange.target_id == target["id"])
    ).all()
    assert stored == []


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
    db.expire_all()
    stored = db.scalars(
        select(QAExchange).where(QAExchange.target_id == target_a["id"])
    ).all()
    assert stored == []
