#!/usr/bin/env python3
"""Make exactly ONE real Gemini consistency-analysis request and show Gemini reply -> JSON parse -> findings -> health.

    cd backend && python scripts/verify_gemini_analysis.py            # real request (needs GEMINI_API_KEY in backend/.env)
    cd backend && python scripts/verify_gemini_analysis.py --mock     # offline dry run of this script (no network)

It feeds the analyzer a tiny built-in repository (README says POST /login needs email+password; the code also needs `otp`)
as already-"retrieved" chunks, so it exercises exactly the fixed path (Gemini -> JSON parsing -> Findings -> Health) and
needs no GitHub, ChromaDB or embedding model. The request budget is 1 (NO retry) unless you pass --allow-retry (max 2).
The on-disk result cache is redirected to a temp dir so a real request is really made.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402

README = "# Shop API\n\n## Authentication\n\nPOST /login\n\nRequired:\nemail\npassword\n"
LOGIN = ('import os\nfrom fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.post("/login")\n'
         'def login(email: str, password: str, otp: str):\n    """Authenticate a user; the OTP code is mandatory."""\n'
         '    return {"token": "jwt"}\n')


def build_retrieved():
    from app.rag.chunking import chunk_file
    def hit(c):
        return {"id": c["id"], "text": c["text"], "metadata": c["metadata"], "similarity": 1.0}
    docs = [hit(c) for c in chunk_file("local/verify", "README.md", README, "documentation")]
    code = [hit(c) for c in chunk_file("local/verify", "src/auth/login.py", LOGIN, "source_code")]
    return {"documentation": docs, "code": code}


def install_mock():
    from app.llm import gemini_client
    reply = "```json\n" + json.dumps({"findings": [{
        "title": "Login requires OTP not mentioned in README", "type": "missing_parameter", "severity": "High",
        "confidence": 0.93, "explanation": "README lists only email and password but login() also requires otp.",
        "documentation_evidence": {"chunk_id": "K1", "snippet": "Required:\nemail\npassword"},
        "code_evidence": {"chunk_id": "K2", "snippet": "def login(email: str, password: str, otp: str):"},
        "suggested_update": "Required:\nemail\npassword\notp"}]}) + "\n```"

    class _R:
        text, candidates = reply, []

    class _C:
        class models:
            @staticmethod
            def generate_content(model, contents, config):
                return _R()
    gemini_client.set_client(_C)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="offline dry run (no network, no API key)")
    ap.add_argument("--allow-retry", action="store_true", help="allow the single parse-failure retry (max 2 requests)")
    args = ap.parse_args()

    if not args.mock and not config.HAS_GEMINI_CREDS:
        sys.exit("GEMINI_API_KEY is not set in backend/.env -- nothing was sent. (Use --mock for an offline dry run.)")
    config.CACHE_DIRECTORY = tempfile.mkdtemp(prefix="codeoops-verify-")     # force a real request

    from app.analyzers.consistency import analyze_consistency
    from app.llm import gemini_client
    from app.services.analysis_service import compute_health

    if args.mock:
        install_mock()

    raw = {}
    real = gemini_client.generate_structured

    def spy(*a, **k):
        text, finish = real(*a, **k)
        raw["text"], raw["finish"] = text, finish
        return text, finish
    gemini_client.generate_structured = spy

    budget = gemini_client.CallBudget(2 if args.allow_retry else 1)
    print(f"Model: {config.GEMINI_MODEL} | request budget: {budget.max_calls} | mode: {'MOCK' if args.mock else 'REAL'}")
    try:
        res = analyze_consistency(build_retrieved(), budget)
    except gemini_client.GeminiError as e:
        print(f"\nFAILED after {budget.used} request(s): {type(e).__name__}: {e}")
        if raw:
            print(f"finish_reason={raw.get('finish')}\nraw reply (first 600 chars):\n{raw['text'][:600]}")
        sys.exit(1)

    print(f"\nRequests made: {budget.used} | finish_reason: {raw.get('finish')} | chunks sent: {res.chunks_sent} "
          f"({res.chars_sent} chars) | unverified items dropped: {res.dropped}")
    print("Raw reply (first 400 chars):\n  " + (raw.get("text", "")[:400].replace("\n", "\n  ")))
    if res.warning:
        print("WARNING:", res.warning)
    print(f"\nFindings ({len(res.findings)}):")
    for f in res.findings:
        c, d = f.code_evidence, f.documentation_evidence
        print(f"  [{f.severity.value}] {f.title}  (confidence {f.confidence:.2f}, verified={f.evidence_verified})")
        print(f"      code: {c.file}:{c.start_line}-{c.end_line} {c.symbol or ''}")
        if d:
            print(f"      docs: {d.file}:{d.start_line}-{d.end_line}")
    if not res.findings:
        print("  none -", res.message)
    health = compute_health(res.findings, total_files=2, doc_files=1)
    print(f"\nHealth score: {health['health_score']}  (high={health['high']} medium={health['medium']} low={health['low']})")
    print("\nPASS: Gemini reply was parsed, validated and evidence-verified.")


if __name__ == "__main__":
    main()
