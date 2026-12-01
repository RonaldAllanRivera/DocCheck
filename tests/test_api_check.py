import json

import pytest
from fastapi.testclient import TestClient

from app.ai.fake import FakeProvider
from app.api import MAX_TEXT_CHARS, create_app
from app.dispatch import InlineDispatcher
from app.jobs import InMemoryJobStore

LEASE = "RESIDENTIAL LEASE AGREEMENT\nThe monthly rent is $1,200.\n"
NO_ANSWERS = json.dumps({"answers": []})


def client_answering(response_text: str) -> TestClient:
    store, provider = InMemoryJobStore(), FakeProvider(response_text)
    return TestClient(
        create_app(job_store=store, dispatcher=InlineDispatcher(store, provider), provider=provider)
    )


def test_check_returns_one_verdict_per_rule_in_the_ruleset() -> None:
    ai = json.dumps(
        {
            "answers": [
                {
                    "rule_id": "rent_amount_stated",
                    "verdict": "PASS",
                    "quote": "The monthly rent is $1,200.",
                    "reason": "Rent is stated.",
                }
            ]
        }
    )

    response = client_answering(ai).post("/check", json={"text": LEASE, "ruleset": "lease_basic"})

    assert response.status_code == 200
    body = response.json()
    assert [(r["rule_id"], r["verdict"]) for r in body["results"]] == [
        ("rent_amount_stated", "PASS"),
        ("term_dates_stated", "FLAG"),
        ("security_deposit_stated", "FLAG"),
        ("tenant_signature", "FLAG"),
    ]
    assert body["model"] == "fake-model"
    assert isinstance(body["latency_ms"], int)


@pytest.mark.parametrize("ruleset", ["does_not_exist", "../rules/lease_basic"])
def test_unknown_ruleset_returns_400_with_a_generic_message(ruleset: str) -> None:
    response = client_answering(NO_ANSWERS).post("/check", json={"text": LEASE, "ruleset": ruleset})

    assert response.status_code == 400
    assert response.json() == {"detail": "Unknown ruleset."}


@pytest.mark.parametrize("text", ["", "x" * (MAX_TEXT_CHARS + 1)], ids=["empty", "too_long"])
def test_empty_or_oversized_text_is_rejected(text: str) -> None:
    response = client_answering(NO_ANSWERS).post(
        "/check", json={"text": text, "ruleset": "lease_basic"}
    )

    assert response.status_code == 422
