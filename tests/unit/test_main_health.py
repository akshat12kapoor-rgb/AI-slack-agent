from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_reports_integrations():
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in {"ok", "degraded"}
    assert "llm" in payload["checks"]
    assert "google" in payload["checks"]
    assert "slack" in payload["checks"]
