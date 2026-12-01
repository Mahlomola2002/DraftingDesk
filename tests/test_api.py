"""API smoke tests (no LLM calls): health, validation errors and 404 handling."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_and_errors():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.post("/api/proposals/draft", data={}).status_code == 422
        assert client.get("/api/proposals/missing").status_code == 404
        assert client.post("/api/proposals/missing/answers", json={"reply": "x"}).status_code == 404
