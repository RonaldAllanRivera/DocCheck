from fastapi.testclient import TestClient

from app.ai.fake import FakeProvider
from app.api import create_app


def test_health_returns_ok() -> None:
    client = TestClient(create_app(provider=FakeProvider('{"answers": []}')))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
