"""DEMO is isolated from REAL analysis: no keys, no GitHub, no Gemini, no ChromaDB, no shared state."""
from app.services import analysis_store

D = "/api/demo/payment-api"


def test_demo_full_flow_without_any_keys(anon_client, monkeypatch, gemini, embedder):
    from app import config
    monkeypatch.setattr(config, "HAS_GEMINI_CREDS", False)
    monkeypatch.setattr(config, "HAS_GITHUB_CREDS", False)
    assert anon_client.get("/api/demo/repositories").json()["repositories"][0]["full_name"] == "demo/payment-api"
    assert anon_client.post(f"{D}/analyze").json()["status"] == "complete"
    assert all(anon_client.get(f"{D}/analysis").json()["steps"].values())
    f = anon_client.get(f"{D}/findings").json()
    assert f["is_demo"] is True and len(f["findings"]) == 5
    h = anon_client.get(f"{D}/health").json()
    assert h["is_demo"] and h["health_score"] == 100 - (15 + 8 + 8 + 3 + 3)
    assert len(anon_client.get(f"{D}/history").json()["events"]) == 3
    assert "src/" in anon_client.get(f"{D}/map").json()["map"]
    assert gemini.calls == [] and embedder.texts_embedded == 0


def test_demo_chat_scope_and_answers(anon_client):
    ask = lambda q: anon_client.post(f"{D}/ask", json={"question": q}).json()
    assert ask("How does authentication work?")["status"] == "answered" and ask("How does authentication work?")["demo"] is True
    assert ask("Where is the payment logic?")["sources"]
    assert ask("Why was OTP added?")["answer"].startswith("PR #42")
    assert ask("Why was stripe upgraded?")["answer"] == "Reason could not be determined from the available repository history."
    assert ask("What database does this project use?")["status"] == "insufficient_evidence"
    for q in ("What's the weather?", "Write me a poem.", "Who is Elon Musk?", "Tell me a joke."):
        assert ask(q)["answer"] == "This chat is limited to questions about the connected repository."


def test_demo_never_touches_real_analysis_state(anon_client):
    anon_client.post(f"{D}/analyze")
    assert analysis_store.get("demo/payment-api") is None
    # a real GitHub account literally named "demo" is no longer shadowed, and real routes still need auth
    assert anon_client.get("/api/repositories/demo/payment-api/findings").status_code == 401


def test_unknown_demo_repo_404(anon_client):
    assert anon_client.post("/api/demo/nope/analyze").status_code == 404
