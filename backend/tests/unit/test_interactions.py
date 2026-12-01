from fastapi.testclient import TestClient

from app.main import app


def test_only_current_voice_routes_are_registered():
    client = TestClient(app)
    prefix = "/api/v1/interactions"
    paths = client.get("/openapi.json").json()["paths"]
    assert "post" in paths[f"{prefix}/voice-drafts/{{draft_id}}/process"]
    assert "post" in paths[f"{prefix}/voice-drafts/{{draft_id}}/approve"]
    for method, path in (
        ("POST", "/voice-preview"),
        ("PUT", "/{record_id}/audio"),
        ("POST", "/{record_id}/transcription"),
    ):
        assert prefix + path not in paths
        response = client.request(method, prefix + path.replace("{record_id}", "1"))
        assert response.status_code in (404, 405)
