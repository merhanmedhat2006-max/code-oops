import json
import re

import pytest
from fastapi.testclient import TestClient

from app import config
from app.llm import gemini_client
from app.rag import embeddings, vector_store
from app.services import analysis_store, github_service, session_store
from tests.fakes import FakeEmbedder, FakeGemini, FakeGitHub, parse_blocks


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma"))
    monkeypatch.setattr(config, "CACHE_DIRECTORY", str(tmp_path / "cache"))
    monkeypatch.setattr(config, "RETRIEVAL_MIN_SIMILARITY", 0.05)   # fake embedder is not calibrated like MiniLM
    monkeypatch.setattr(config, "HAS_GEMINI_CREDS", True)
    monkeypatch.setattr(config, "HAS_GITHUB_CREDS", True)
    monkeypatch.setattr(config, "GITHUB_CLIENT_ID", "cid")
    monkeypatch.setattr(config, "GITHUB_CLIENT_SECRET", "csecret")
    vector_store.reset_client()
    analysis_store.clear()
    session_store._sessions.clear()
    sleeps = []
    monkeypatch.setattr(gemini_client, "_sleep", lambda s: sleeps.append(s))
    emb = FakeEmbedder()
    embeddings.set_embedder(emb)
    gem = FakeGemini()
    gemini_client.set_client(gem)
    yield {"embedder": emb, "gemini": gem, "sleeps": sleeps}
    embeddings.set_embedder(None)
    gemini_client.set_client(None)
    github_service.DEFAULT_TRANSPORT = None
    vector_store.reset_client()


@pytest.fixture
def embedder(isolated_env):
    return isolated_env["embedder"]


@pytest.fixture
def gemini(isolated_env):
    return isolated_env["gemini"]


@pytest.fixture
def sleeps(isolated_env):
    return isolated_env["sleeps"]


@pytest.fixture
def github():
    gh = FakeGitHub()
    github_service.DEFAULT_TRANSPORT = gh.transport
    return gh


def smart_responder(prompt: str, system: str) -> str:
    """Behaves like a well-grounded model: only references blocks that are really in the prompt and quotes verbatim."""
    # ---- history ---------------------------------------------------------------------------------
    if "REPOSITORY HISTORY" in prompt:
        items = re.findall(r'<history_item id="(H\d+)" kind="(\w+)" ref="([^"]+)" date="[^"]*">\n(.*?)\n</history_item>', prompt, re.S)
        by_ref = {ref: (i, text) for i, _, ref, text in items}
        otp_c = next((i for i, _, r, t in items if "OTP" in t and r.startswith("commit")), None)
        stripe_c = next((i for i, _, r, t in items if "Bump stripe" in t), None)
        events = []
        if otp_c:
            srcs = [otp_c] + [by_ref[r][0] for r in ("PR #42", "Issue #38") if r in by_ref]
            events.append({"title": "Authentication", "what_changed": "OTP became required for login.", "source_ids": srcs,
                           "why": "It was added following a security audit finding.", "why_quote": "because of the security audit finding",
                           "why_source_id": by_ref["PR #42"][0] if "PR #42" in by_ref else otp_c})
        if stripe_c:
            events.append({"title": "Payments", "what_changed": "The stripe SDK was bumped.", "source_ids": [stripe_c, by_ref["PR #51"][0]] if "PR #51" in by_ref else [stripe_c],
                           "why": None, "why_quote": None, "why_source_id": None})
        return json.dumps({"events": events})

    # ---- chat ------------------------------------------------------------------------------------
    if "<question>" in prompt:
        q = re.search(r"<question>\n(.*?)\n</question>", prompt, re.S).group(1).lower()
        blocks = parse_blocks(prompt)
        if "why" in q and "otp" in q:
            pr = next((b for b in blocks if b["type"] == "pull_request" and "OTP" in b["text"]), None)
            if pr:
                return json.dumps({"sufficient_evidence": True, "answer": "PR #42 added it because of a security audit finding.",
                                   "citations": [{"chunk_id": pr["id"], "quote": "because of the security audit finding"}]})
            return json.dumps({"sufficient_evidence": False, "answer": "", "citations": []})
        if any(w in q for w in ("login", "authentication", "which file")):
            b = next((b for b in blocks if "def login" in b["text"]), None)
            if b:
                return json.dumps({"sufficient_evidence": True, "answer": "Login is handled by the `login` function in src/auth/login.py.",
                                   "citations": [{"chunk_id": b["id"], "quote": "def login(email: str, password: str, otp: str):"}]})
        return json.dumps({"sufficient_evidence": False, "answer": "", "citations": []})

    # ---- consistency -----------------------------------------------------------------------------
    blocks = parse_blocks(prompt)
    findings = []
    readme = next((b for b in blocks if b["file"] == "README.md" and "password" in b["text"]), None)
    login = next((b for b in blocks if "def login" in b["text"]), None)
    if readme and login:
        findings.append({"title": "Login requires OTP not mentioned in README", "type": "missing_parameter", "severity": "High",
                         "confidence": 0.93, "explanation": "README lists only email and password for POST /login but the code also requires otp.",
                         "documentation_evidence": {"chunk_id": readme["id"], "snippet": "Required:\nemail\npassword"},
                         "code_evidence": {"chunk_id": login["id"], "snippet": "def login(email: str, password: str, otp: str):"},
                         "suggested_update": "Required:\nemail\npassword\notp"})
    api_doc = next((b for b in blocks if b["file"] == "docs/api.md"), None)
    reqs = next((b for b in blocks if b["file"] == "requirements.txt"), None)
    if api_doc and reqs:
        findings.append({"title": "Stripe version mismatch", "type": "dependency_mismatch", "severity": "Medium", "confidence": 0.8,
                         "explanation": "docs/api.md mentions stripe==5.4.0 while requirements.txt pins stripe==7.9.0.",
                         "documentation_evidence": {"chunk_id": api_doc["id"], "snippet": "stripe==5.4.0"},
                         "code_evidence": {"chunk_id": reqs["id"], "snippet": "stripe==7.9.0"}, "suggested_update": "stripe==7.9.0"})
    return json.dumps({"findings": findings})


@pytest.fixture
def smart_gemini(gemini):
    gemini.responder = smart_responder
    return gemini


def login_cookie(login="alice"):
    return session_store.create_session("gho_fake", {"login": login, "name": login})


@pytest.fixture
def client(github):
    from app.main import app
    c = TestClient(app)
    c.cookies.set("session_id", login_cookie("alice"))
    return c


@pytest.fixture
def anon_client():
    from app.main import app
    return TestClient(app)


@pytest.fixture
def analyzed(client, smart_gemini):
    """A fully analyzed acme/shop repository (real pipeline against the fake GitHub + fake Gemini)."""
    r = client.post("/api/repositories/acme/shop/analyze")
    assert r.status_code == 200
    st = client.get("/api/repositories/acme/shop/analysis").json()
    assert st["status"] == "complete", st
    return client
