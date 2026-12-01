import json

from fastapi.testclient import TestClient

from app.ai.fake import FakeProvider
from app.api import create_app
from app.dispatch import InlineDispatcher
from app.jobs import InMemoryJobStore

LEASE = "RESIDENTIAL LEASE AGREEMENT\nThe monthly rent is $1,200.\n"
AI_PASS = json.dumps(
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


class RecordingDispatcher:
    """Records what it was asked to start, and runs nothing."""

    def __init__(self) -> None:
        self.started: list[tuple[str, str, str]] = []

    def start(self, job_id: str, text: str, ruleset: str) -> None:
        self.started.append((job_id, text, ruleset))


def inline_client(response_text: str = AI_PASS) -> TestClient:
    store, provider = InMemoryJobStore(), FakeProvider(response_text)
    return TestClient(
        create_app(job_store=store, dispatcher=InlineDispatcher(store, provider), provider=provider)
    )


def test_post_jobs_returns_202_with_a_queued_job_and_does_not_wait_for_the_check() -> None:
    dispatcher = RecordingDispatcher()
    client = TestClient(
        create_app(
            job_store=InMemoryJobStore(), dispatcher=dispatcher, provider=FakeProvider(AI_PASS)
        )
    )

    response = client.post("/jobs", json={"text": LEASE, "ruleset": "lease_basic"})

    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert dispatcher.started == [(job_id, LEASE, "lease_basic")]
    assert client.get(f"/jobs/{job_id}").json()["status"] == "queued"


def test_job_can_be_polled_to_done_with_its_result() -> None:
    client = inline_client()

    job_id = client.post("/jobs", json={"text": LEASE, "ruleset": "lease_basic"}).json()["job_id"]
    response = client.get(f"/jobs/{job_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert [(r["rule_id"], r["verdict"]) for r in body["result"]["results"]] == [
        ("rent_amount_stated", "PASS"),
        ("term_dates_stated", "FLAG"),
        ("security_deposit_stated", "FLAG"),
        ("tenant_signature", "FLAG"),
    ]


def test_unknown_job_id_returns_404() -> None:
    response = inline_client().get("/jobs/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found."}


def test_post_jobs_with_unknown_ruleset_returns_400_and_dispatches_nothing() -> None:
    dispatcher = RecordingDispatcher()
    client = TestClient(
        create_app(
            job_store=InMemoryJobStore(), dispatcher=dispatcher, provider=FakeProvider(AI_PASS)
        )
    )

    response = client.post("/jobs", json={"text": LEASE, "ruleset": "does_not_exist"})

    assert response.status_code == 400
    assert dispatcher.started == []
