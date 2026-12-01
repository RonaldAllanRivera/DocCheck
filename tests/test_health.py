from fastapi.testclient import TestClient

from app.ai.fake import FakeProvider
from app.api import create_app
from app.dispatch import InlineDispatcher
from app.jobs import InMemoryJobStore


def test_health_returns_ok() -> None:
    store, provider = InMemoryJobStore(), FakeProvider('{"answers": []}')
    client = TestClient(
        create_app(job_store=store, dispatcher=InlineDispatcher(store, provider), provider=provider)
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
