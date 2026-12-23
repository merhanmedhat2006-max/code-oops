from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_endpoint_ok():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "github_configured" in body
    assert "gemini_configured" in body


def test_demo_repositories_available_without_auth():
    resp = client.get("/api/demo/repositories")
    assert resp.status_code == 200
    assert resp.json()["repositories"][0]["full_name"] == "demo/payment-api"


def test_protected_endpoint_requires_auth():
    resp = client.get("/api/repositories")
    assert resp.status_code == 401


def test_demo_analyze_does_not_require_auth():
    # Regression test: analyzing the bundled demo repo must work with no session cookie.
    resp = client.post("/api/demo/payment-api/analyze")
    assert resp.status_code == 200
    assert resp.json()["status"] == "complete"


def test_demo_findings_readable_without_auth():
    client.post("/api/demo/payment-api/analyze")
    resp = client.get("/api/demo/payment-api/findings")
    assert resp.status_code == 200
    assert resp.json()["is_demo"] is True


def test_real_repo_analyze_requires_auth():
    resp = client.post("/api/repositories/some-owner/some-repo/analyze")
    assert resp.status_code == 401


def test_real_repo_findings_require_auth():
    resp = client.get("/api/repositories/some-owner/some-repo/findings")
    assert resp.status_code == 401


def test_real_repo_health_requires_auth():
    resp = client.get("/api/repositories/some-owner/some-repo/health")
    assert resp.status_code == 401


def test_real_repo_history_requires_auth():
    resp = client.get("/api/repositories/some-owner/some-repo/history")
    assert resp.status_code == 401


def test_real_repo_map_requires_auth():
    resp = client.get("/api/repositories/some-owner/some-repo/map")
    assert resp.status_code == 401


def test_real_repo_ask_requires_auth():
    resp = client.post("/api/repositories/some-owner/some-repo/ask", json={"question": "hi"})
    assert resp.status_code == 401
