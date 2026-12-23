"""Fakes for the three NETWORK boundaries only (embedding weights, Gemini, GitHub). Everything between
them -- FastAPI, ChromaDB, chunking, retries, validation, caching -- is the real code."""
import base64
import hashlib
import json
import math
import re
from typing import Callable, Dict, List, Optional

import httpx


class FakeEmbedder:
    """Deterministic hashed bag-of-words embedder (384-d, L2-normalised) standing in for MiniLM, whose
    weights cannot be downloaded in the sandbox. Counts every text it embeds."""
    DIM = 384

    def __init__(self):
        self.texts_embedded = 0
        self.calls = 0

    @staticmethod
    def _tokens(text: str) -> List[str]:
        text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
        return [t for t in re.split(r"[^A-Za-z0-9]+", text.lower()) if len(t) > 1]

    def encode(self, texts: List[str]) -> List[List[float]]:
        self.calls += 1
        self.texts_embedded += len(texts)
        out = []
        for t in texts:
            v = [0.0] * self.DIM
            for tok in self._tokens(t):
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.DIM] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class _Resp:
    def __init__(self, text, finish=None):
        self.text = text
        fr = type("FR", (), {"name": finish})() if finish else None
        self.candidates = [type("Cand", (), {"finish_reason": fr})()] if finish else []


class FakeGemini:
    """Stands in for google.genai.Client. `responder(prompt, system) -> str | raises`."""

    def __init__(self, responder: Optional[Callable[[str, str], str]] = None):
        self.responder = responder or (lambda p, s: "{}")
        self.calls: List[Dict] = []
        self.embed_calls = 0
        outer = self

        class _Models:
            def generate_content(self, model, contents, config=None):
                outer.calls.append({"model": model, "prompt": contents,
                                    "system": getattr(config, "system_instruction", None),
                                    "schema": getattr(config, "response_schema", None),
                                    "mime": getattr(config, "response_mime_type", None),
                                    "thinking": getattr(config, "thinking_config", None),
                                    "max_tokens": getattr(config, "max_output_tokens", None)})
                out = outer.responder(contents, getattr(config, "system_instruction", None))
                if isinstance(out, tuple):          # (text, finish_reason) e.g. ("{...", "MAX_TOKENS")
                    return _Resp(out[0], out[1])
                return _Resp(out, "STOP")

            def embed_content(self, *a, **k):          # Gemini must NEVER be used for embeddings
                outer.embed_calls += 1
                raise AssertionError("Gemini embed_content was called -- embeddings must be local only")

        self.models = _Models()


def api_error(code: int, msg: str = "boom"):
    """A real google.genai APIError subclass with the given HTTP status."""
    import requests
    from google.genai import errors
    r = requests.Response()
    r.status_code = code
    r._content = json.dumps({"error": {"code": code, "message": msg, "status": "X"}}).encode()
    cls = errors.ClientError if code < 500 else errors.ServerError
    return cls(code, r)


BLOCK_RE = re.compile(r'<repo_chunk id="(\w+)" type="(\w+)" file="([^"]*)" lines="(\d+)-(\d+)" symbol="[^"]*">\n(.*?)\n</repo_chunk>', re.S)


def parse_blocks(prompt: str) -> List[Dict]:
    return [{"id": m[0], "type": m[1], "file": m[2], "start": int(m[3]), "end": int(m[4]), "text": m[5]}
            for m in BLOCK_RE.findall(prompt)]


# ----------------------------------------------------------------------------- fake GitHub repository
README = """# Shop API

A small shop backend.

## Authentication

POST /login

Required:
email
password

## Setup

Copy `.env.example` to `.env` and run `pip install -r requirements.txt`.
"""
API_MD = """# API

## Dependencies

stripe==5.4.0
"""
LOGIN_PY = '''import os
from fastapi import FastAPI

app = FastAPI()
SECRET = os.environ["JWT_SECRET"]


@app.post("/login")
def login(email: str, password: str, otp: str):
    """Authenticate a user; the OTP code is mandatory."""
    return {"token": "jwt"}


def logout(token: str):
    return True
'''
PAYMENT_PY = '''@app.post("/payments/refund")
def refund(payment_id: str, amount: float | None = None):
    return {"ok": True}
'''
REQS = "fastapi==0.115.0\nstripe==7.9.0\n"
ENV_EX = "JWT_SECRET=\n"

REPO_FILES = {
    "README.md": README, "docs/api.md": API_MD, "src/auth/login.py": LOGIN_PY, "src/payments/payment.py": PAYMENT_PY,
    "requirements.txt": REQS, ".env.example": ENV_EX,
    "node_modules/leftpad/index.js": "module.exports = 1;\n", "assets/logo.png": "PNGDATA", "package-lock.json": "{}",
    "dist/bundle.min.js": "var a=1;",
}


class FakeGitHub:
    """httpx.MockTransport serving a realistic miniature of the GitHub REST API (+ OAuth endpoints)."""

    def __init__(self, files: Optional[Dict[str, str]] = None):
        self.files = dict(files or REPO_FILES)
        self.requests: List[str] = []
        self.commits = [
            {"sha": "aaa1111" + "0" * 33, "commit": {"message": "Require OTP on login (#42)\n\nAdds a second factor because of the security audit finding.", "author": {"name": "Dev", "date": "2026-06-14T10:00:00Z"}}, "author": {"login": "dev"}},
            {"sha": "bbb2222" + "0" * 33, "commit": {"message": "Bump stripe", "author": {"name": "Dev", "date": "2026-07-02T10:00:00Z"}}, "author": {"login": "dev"}},
        ]
        self.pulls = [{"number": 42, "title": "Add OTP to login", "state": "closed", "body": "Adds a second factor. Fixes #38. We require it because of the security audit finding.", "merged_at": "2026-06-14T11:00:00Z", "created_at": "2026-06-13T11:00:00Z"},
                      {"number": 51, "title": "Upgrade stripe SDK", "state": "closed", "body": "", "merged_at": "2026-07-02T11:00:00Z", "created_at": "2026-07-02T09:00:00Z"}]
        self.issues = [{"number": 38, "title": "Logins need a second factor", "state": "closed", "body": "Please add 2FA.", "created_at": "2026-06-01T10:00:00Z"},
                       {"number": 42, "title": "Add OTP to login", "state": "closed", "body": "", "created_at": "2026-06-13T11:00:00Z", "pull_request": {}}]
        self.transport = httpx.MockTransport(self._handle)

    def _sha(self, path):
        return hashlib.sha1(path.encode() + self.files.get(path, "").encode()).hexdigest()

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        path = request.url.path
        self.requests.append(f"{request.method} {path}")
        if request.url.host == "github.com" and path == "/login/oauth/access_token":
            body = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            if body.get("code") == "good-code":
                return httpx.Response(200, json={"access_token": "gho_fake"})
            return httpx.Response(200, json={"error": "bad_verification_code"})
        if path == "/user":
            return httpx.Response(200, json={"login": "alice", "name": "Alice", "avatar_url": "x"})
        if path == "/user/repos":
            return httpx.Response(200, json=[{"name": "shop", "owner": {"login": "acme"}, "full_name": "acme/shop", "private": True, "default_branch": "main", "language": "Python", "updated_at": "2026-07-01T00:00:00Z", "description": "d"}])
        if path == "/repos/acme/shop":
            return httpx.Response(200, json={"default_branch": "main", "name": "shop"})
        if path.startswith("/repos/acme/private-nope") or path.startswith("/repos/acme/missing"):
            return httpx.Response(404, json={"message": "Not Found"})
        if path.startswith("/repos/acme/limited"):
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1999999999"}, json={"message": "API rate limit exceeded"})
        if path == "/repos/acme/shop/git/trees/main":
            tree = [{"path": p, "type": "blob", "sha": self._sha(p), "size": len(c)} for p, c in self.files.items()]
            return httpx.Response(200, json={"tree": tree, "truncated": False})
        m = re.match(r"/repos/acme/shop/git/blobs/(\w+)", path)
        if m:
            for p, c in self.files.items():
                if self._sha(p) == m.group(1):
                    return httpx.Response(200, json={"encoding": "base64", "content": base64.b64encode(c.encode()).decode()})
            return httpx.Response(404, json={"message": "Not Found"})
        if path == "/repos/acme/shop/commits":
            return httpx.Response(200, json=self.commits)
        m = re.match(r"/repos/acme/shop/commits/(\w+)", path)
        if m:
            return httpx.Response(200, json={"files": [{"filename": "src/auth/login.py"}]})
        if path == "/repos/acme/shop/issues":
            return httpx.Response(200, json=self.issues)
        if path == "/repos/acme/shop/pulls":
            return httpx.Response(200, json=self.pulls)
        return httpx.Response(404, json={"message": f"unhandled {url}"})
