"""OAuth -> repository list -> ingest -> LOCAL embeddings -> ChromaDB -> Gemini analysis -> findings/health/history/map."""
import json

from app.llm import gemini_client
from app.services import analysis_store
from tests.conftest import login_cookie
from tests.fakes import api_error


def _analyze(client):
    assert client.post("/api/repositories/acme/shop/analyze").status_code == 200
    return client.get("/api/repositories/acme/shop/analysis").json()


def test_oauth_flow_end_to_end(anon_client, github):
    r = anon_client.get("/api/auth/github", follow_redirects=False)
    assert r.status_code == 307 and "state=" in r.headers["location"] and "oauth_state" in r.headers["set-cookie"]
    state = r.headers["location"].split("state=")[1].split("&")[0]
    cb = anon_client.get(f"/api/auth/github/callback?code=good-code&state={state}", follow_redirects=False)
    assert cb.headers["location"].endswith("/repositories") and "session_id" in cb.headers["set-cookie"]
    assert anon_client.get("/api/auth/me").json()["login"] == "alice"
    repos = anon_client.get("/api/repositories").json()["repositories"]
    assert repos[0]["full_name"] == "acme/shop" and repos[0]["private"] is True


def test_oauth_rejects_bad_state_bad_code_and_denial(anon_client, github):
    anon_client.get("/api/auth/github", follow_redirects=False)
    assert "error=invalid_state" in anon_client.get("/api/auth/github/callback?code=good-code&state=forged", follow_redirects=False).headers["location"]
    assert "error=invalid_state" in anon_client.get("/api/auth/github/callback?code=good-code", follow_redirects=False).headers["location"]
    assert "error=access_denied" in anon_client.get("/api/auth/github/callback?error=access_denied", follow_redirects=False).headers["location"]
    r = anon_client.get("/api/auth/github", follow_redirects=False)
    state = r.headers["location"].split("state=")[1].split("&")[0]
    assert "error=bad_verification_code" in anon_client.get(f"/api/auth/github/callback?code=nope&state={state}", follow_redirects=False).headers["location"]


def test_forged_and_missing_sessions_rejected(anon_client, github):
    assert anon_client.get("/api/repositories").status_code == 401
    anon_client.cookies.set("session_id", "forged-value.deadbeef")
    assert anon_client.get("/api/auth/me").status_code == 401


def test_full_analysis_produces_verified_findings_and_history(analyzed, embedder, smart_gemini):
    c = analyzed
    st = c.get("/api/repositories/acme/shop/analysis").json()
    assert all(st["steps"].values()) and st["error"] is None
    # ignored noise never reaches the index
    assert st["index"]["chunks"]["source_code"] >= 1 and st["index"]["embedding_model"].endswith("all-MiniLM-L6-v2")

    findings = c.get("/api/repositories/acme/shop/findings").json()["findings"]
    titles = {f["title"] for f in findings}
    assert "Login requires OTP not mentioned in README" in titles
    otp = next(f for f in findings if "OTP" in f["title"])
    assert otp["code_evidence"]["file"] == "src/auth/login.py" and otp["code_evidence"]["start_line"] >= 1
    assert otp["code_evidence"]["symbol"] and otp["documentation_evidence"]["file"] == "README.md"
    assert otp["evidence_verified"] and 0 < otp["confidence"] <= 1

    health = c.get("/api/repositories/acme/shop/health").json()
    assert health["analysis_complete"] and health["health_score"] < 100 and health["is_demo"] is False

    events = c.get("/api/repositories/acme/shop/history").json()["events"]
    auth = next(e for e in events if e["title"] == "Authentication")
    assert (auth["related_pr"], auth["related_issue"], auth["commit_sha"]) == ("#42", "#38", "aaa1111")
    assert auth["why_evidence"] == "because of the security audit finding"
    pay = next(e for e in events if e["title"] == "Payments")
    assert pay["why"] == "Reason could not be determined from the available repository history."

    m = c.get("/api/repositories/acme/shop/map").json()["map"]
    assert "src/" in m and "node_modules/" not in m and "assets/" not in m


def test_ingestion_ignores_noise_and_uses_blob_api(analyzed, github):
    fetched = [r for r in github.requests if "/git/blobs/" in r]
    assert len(fetched) == 6                                  # README, docs/api, login, payment, requirements, .env.example
    assert not any("contents/" in r for r in github.requests)


def test_gemini_is_used_at_most_twice_and_never_for_embeddings(analyzed, smart_gemini):
    assert smart_gemini.embed_calls == 0
    assert len(smart_gemini.calls) == 2                       # 1 consistency + 1 history, NOT per chunk / per file
    assert all(len(c["prompt"]) < 20000 for c in smart_gemini.calls)     # bounded context, never the whole repo
    assert any("REPOSITORY HISTORY" in c["prompt"] for c in smart_gemini.calls)


def test_reanalysis_of_unchanged_repo_reuses_embeddings_and_makes_zero_gemini_calls(analyzed, embedder, smart_gemini):
    texts, calls = embedder.texts_embedded, len(smart_gemini.calls)
    st = _analyze(analyzed)
    assert st["status"] == "complete"
    assert st["index"]["embedded"] == 0 and st["index"]["reused"] == st["index"]["total"] > 0
    assert st["index"]["history_embedded"] == 0
    # only the 7 tiny local topic-query embeddings + nothing else were embedded
    assert embedder.texts_embedded - texts <= 7
    assert len(smart_gemini.calls) == calls                   # identical context -> cached, no Gemini quota used
    assert st["consistency"]["cached"] is True and st["history"]["cached"] is True


def test_changed_file_embeds_only_changed_chunk_and_deleted_file_is_removed(analyzed, github, embedder):
    github.files["src/payments/payment.py"] += "\n\ndef extra():\n    return 1\n"
    del github.files["docs/api.md"]
    st = _analyze(analyzed)
    assert st["index"]["embedded"] == 1 and st["index"]["deleted"] == 2   # old payment chunk + docs/api.md chunk
    assert st["index"]["reused"] == st["index"]["total"] - 1


def test_without_gemini_key_indexes_locally_and_never_reports_fake_100(client, monkeypatch, gemini):
    from app import config
    monkeypatch.setattr(config, "HAS_GEMINI_CREDS", False)
    st = _analyze(client)
    assert st["status"] == "complete" and st["index"]["embedded"] > 0
    assert any("GEMINI_API_KEY" in w for w in st["warnings"]) or "GEMINI_API_KEY" in st["consistency"]["message"]
    h = client.get("/api/repositories/acme/shop/health").json()
    assert h["health_score"] is None and h["analysis_complete"] is False
    assert gemini.calls == []


def test_gemini_quota_exhausted_does_not_crash_and_is_reported(client, gemini, sleeps):
    def quota(prompt, system):
        raise api_error(429, "quota")
    gemini.responder = quota
    st = _analyze(client)
    assert st["status"] == "complete" and st["index"]["embedded"] > 0       # indexing still succeeded
    assert st["consistency"]["status"] == "failed" and "quota" in st["consistency"]["message"].lower()
    assert st["history"]["status"] == "skipped"                              # did not hammer the API again
    assert any("quota" in w.lower() for w in st["warnings"])
    assert client.get("/api/repositories/acme/shop/health").json()["health_score"] is None
    assert len(gemini.calls) == 1                                           # 429 is NEVER retried during analysis


def test_malformed_gemini_json_is_handled(client, gemini):
    gemini.responder = lambda p, s: "this is not json"
    st = _analyze(client)
    assert st["status"] == "complete" and st["consistency"]["status"] == "failed"
    assert "malformed" in st["consistency"]["message"].lower()


def test_hallucinated_gemini_findings_are_filtered_out(client, gemini):
    from tests.fakes import parse_blocks
    def liar(prompt, system):
        if "REPOSITORY HISTORY" in prompt:
            return json.dumps({"events": [{"title": "X", "what_changed": "made up change", "source_ids": ["H500"], "why": "because", "why_quote": "q", "why_source_id": "H500"}]})
        b = parse_blocks(prompt)[0]
        return json.dumps({"findings": [{"title": "Invented", "type": "missing_endpoint", "severity": "High", "confidence": 0.99,
                                         "explanation": "an entirely invented problem here", "code_evidence": {"chunk_id": b["id"], "snippet": "def totally_fake_function():"}}]})
    gemini.responder = liar
    st = _analyze(client)
    assert st["status"] == "complete" and st["consistency"]["status"] == "ok"
    assert client.get("/api/repositories/acme/shop/findings").json()["findings"] == []
    assert client.get("/api/repositories/acme/shop/history").json()["events"] == []
    assert st["consistency"]["dropped_unverified"] == 1


def test_github_errors_become_useful_messages(client, smart_gemini):
    for repo, needle in (("missing", "not found"), ("limited", "rate limit")):
        client.post(f"/api/repositories/acme/{repo}/analyze")
        st = client.get(f"/api/repositories/acme/{repo}/analysis").json()
        assert st["status"] == "error" and needle in st["error"].lower()


def test_duplicate_analyze_while_running_does_not_start_second_run(client, smart_gemini):
    assert analysis_store.try_start("acme/shop", "alice")
    r = client.post("/api/repositories/acme/shop/analyze")
    assert r.json()["status"] == "in_progress"
    assert analysis_store.get("acme/shop")["steps"]["reading_files"] is False    # no second pipeline ran


def test_other_users_cannot_read_a_private_analysis(analyzed, github):
    from fastapi.testclient import TestClient
    from app.main import app
    mallory = TestClient(app)
    mallory.cookies.set("session_id", login_cookie("mallory"))
    for ep in ("analysis", "findings", "health", "history", "map"):
        assert mallory.get(f"/api/repositories/acme/shop/{ep}").status_code == 403
    assert mallory.post("/api/repositories/acme/shop/ask", json={"question": "login?"}).status_code == 403


def test_unauthenticated_real_endpoints_401(anon_client):
    for m, ep in (("get", "findings"), ("get", "health"), ("get", "history"), ("get", "map"), ("get", "analysis"), ("post", "analyze")):
        assert getattr(anon_client, m)(f"/api/repositories/o/r/{ep}").status_code == 401
    assert anon_client.post("/api/repositories/o/r/ask", json={"question": "hi"}).status_code == 401


def test_health_endpoint_reports_local_embedding_config(anon_client):
    b = anon_client.get("/api/health").json()
    assert b["embedding_model"] == "sentence-transformers/all-MiniLM-L6-v2" and "gemini_model" in b


def test_no_gemini_embedding_code_or_settings_remain_in_app():
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    src = "\n".join(p.read_text() for p in root.rglob("*.py"))
    assert "GEMINI_EMBED_MODEL" not in src and "embed_content" not in src and "text-embedding" not in src
