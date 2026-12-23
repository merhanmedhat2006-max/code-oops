"""Gemini response -> JSON parsing -> Findings -> Health score, with mock Gemini replies.
Rules under test: structured schema sent; max 2 calls (1 request + 1 retry ONLY on unusable JSON);
no retry on 429/quota; fenced / truncated replies handled; Pydantic + evidence verification; never invent."""
import json

import pytest

from app import config
from app.analyzers import consistency
from app.llm import gemini_client as g
from tests.fakes import FakeGemini, api_error

DOC = {"id": "d1", "text": "## Auth\n\nPOST /login\n\nRequired:\nemail\npassword\n", "similarity": .6,
       "metadata": {"type": "documentation", "file": "README.md", "start_line": 10, "end_line": 16, "section": "Auth", "symbol": ""}}
CODE = {"id": "c1", "text": "import x\n\n@app.post('/login')\ndef login(email, password, otp):\n    pass\n", "similarity": .6,
        "metadata": {"type": "source_code", "file": "login.py", "start_line": 1, "end_line": 5, "section": "", "symbol": "login"}}
RETRIEVED = {"documentation": [DOC], "code": [CODE]}

GOOD = {"title": "OTP missing in README", "type": "missing_parameter", "severity": "High", "confidence": 0.92,
        "explanation": "README lists only email and password but login() also requires otp.",
        "documentation_evidence": {"chunk_id": "K1", "snippet": "Required:\nemail\npassword"},
        "code_evidence": {"chunk_id": "K2", "snippet": "def login(email, password, otp):"}, "suggested_update": "add otp"}


def run(responder, calls=2):
    fake = FakeGemini(responder)
    g.set_client(fake)
    budget = g.CallBudget(calls)
    res = consistency.analyze_consistency(RETRIEVED, budget)
    return res, fake, budget


def test_valid_reply_one_request_structured_schema_and_verified_finding():
    res, fake, budget = run(lambda p, s: json.dumps({"findings": [GOOD]}))
    assert len(fake.calls) == 1 and budget.used == 1
    c = fake.calls[0]
    assert c["schema"] is not None and c["mime"] == "application/json"        # structured output enforced
    assert c["max_tokens"] == config.GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS
    f = res.findings[0]
    assert f.code_evidence.file == "login.py" and f.code_evidence.start_line == 4 and f.evidence_verified


def test_json_fenced_reply_is_parsed_without_a_retry():
    res, fake, _ = run(lambda p, s: "```json\n" + json.dumps({"findings": [GOOD]}, indent=2) + "\n```")
    assert len(fake.calls) == 1 and len(res.findings) == 1


def test_empty_findings_is_success_with_no_findings_and_no_retry():
    res, fake, _ = run(lambda p, s: '{"findings": []}')
    assert len(fake.calls) == 1 and res.findings == [] and "No documentation/code mismatches" in res.message


def test_garbage_then_valid_uses_exactly_one_retry_with_compact_instruction():
    replies = ["Sorry, I cannot produce that.", json.dumps({"findings": [GOOD]})]
    res, fake, budget = run(lambda p, s: replies.pop(0))
    assert len(fake.calls) == 2 and budget.used == 2 and len(res.findings) == 1
    assert "AT MOST 3 findings" in fake.calls[1]["prompt"] and "AT MOST 3" not in fake.calls[0]["prompt"]


def test_two_unusable_replies_raise_after_exactly_two_calls_and_never_a_third():
    res_calls = []
    fake = FakeGemini(lambda p, s: "{not json")
    g.set_client(fake)
    with pytest.raises(g.GeminiResponseError) as e:
        consistency.analyze_consistency(RETRIEVED, g.CallBudget(5))      # even with a bigger budget: only 2 attempts
    assert len(fake.calls) == 2 and "malformed or truncated JSON twice" in str(e.value)


def test_truncated_reply_recovers_complete_findings_and_is_not_cached():
    full = json.dumps({"findings": [GOOD, {**GOOD, "title": "Second finding here"}]})
    cut = full[: len(full) - 60]
    fake = FakeGemini(lambda p, s: (cut, "MAX_TOKENS"))
    g.set_client(fake)
    res = consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    assert len(fake.calls) == 1 and len(res.findings) == 1 and res.finish_reason == "MAX_TOKENS"
    assert "cut off" in res.warning and not res.cached
    again = consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    assert len(fake.calls) == 2 and not again.cached          # partial data was NOT cached -> asked Gemini again


def test_truncated_before_anything_complete_retries_once_then_reports_actionable_hint():
    fake = FakeGemini(lambda p, s: ('{"findings": [{"title": "OTP mi', "MAX_TOKENS"))
    g.set_client(fake)
    with pytest.raises(g.GeminiResponseError) as e:
        consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    assert len(fake.calls) == 2 and "GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS" in str(e.value) and "MAX_TOKENS" in str(e.value)


def test_empty_reply_counts_as_unusable_and_retries_once():
    replies = [("", "MAX_TOKENS"), json.dumps({"findings": [GOOD]})]
    res, fake, _ = run(lambda p, s: replies.pop(0))
    assert len(fake.calls) == 2 and len(res.findings) == 1


def test_429_is_not_retried_at_all():
    def quota(p, s):
        raise api_error(429)
    fake = FakeGemini(quota)
    g.set_client(fake)
    with pytest.raises(g.GeminiQuotaError):
        consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    assert len(fake.calls) == 1


def test_5xx_and_404_are_not_retried_during_analysis():
    for code, exc in ((503, g.GeminiUnavailableError), (404, g.GeminiModelError)):
        fake = FakeGemini(lambda p, s, c=code: (_ for _ in ()).throw(api_error(c)))
        g.set_client(fake)
        with pytest.raises(exc):
            consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
        assert len(fake.calls) == 1


def test_never_invents_findings_unverifiable_evidence_is_dropped():
    fake_item = {**GOOD, "code_evidence": {"chunk_id": "K2", "snippet": "def totally_made_up(x):"}}
    unknown = {**GOOD, "title": "Unknown chunk finding", "code_evidence": {"chunk_id": "K99", "snippet": "def login"}}
    low = {**GOOD, "title": "Low confidence thing", "confidence": 0.2}
    bad_shape = {"title": "x"}
    res, _, _ = run(lambda p, s: json.dumps({"findings": [fake_item, unknown, low, bad_shape, GOOD]}))
    assert [f.title for f in res.findings] == ["OTP missing in README"] and res.dropped == 4


def test_insufficient_evidence_returns_no_finding_without_calling_gemini():
    fake = FakeGemini(lambda p, s: pytest.fail("Gemini must not be called"))
    g.set_client(fake)
    r1 = consistency.analyze_consistency({"documentation": [], "code": [CODE]}, g.CallBudget(2))
    r2 = consistency.analyze_consistency({"documentation": [DOC], "code": []}, g.CallBudget(2))
    assert r1.status == r2.status == "skipped" and "Insufficient repository evidence" in r1.message and not fake.calls


def test_successful_reply_is_cached_so_rerun_makes_zero_calls():
    fake = FakeGemini(lambda p, s: json.dumps({"findings": [GOOD]}))
    g.set_client(fake)
    consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    again = consistency.analyze_consistency(RETRIEVED, g.CallBudget(2))
    assert len(fake.calls) == 1 and again.cached and len(again.findings) == 1


def test_thinking_budget_is_ignored_safely_on_an_sdk_that_cannot_control_it(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_THINKING_BUDGET", 0)
    assert g.thinking_supported() is False                      # pinned google-genai 1.2.0
    res, fake, _ = run(lambda p, s: '{"findings": []}')          # must not crash
    assert fake.calls[0]["thinking"] is None and res.status == "ok"


def test_thinking_budget_is_forwarded_when_the_sdk_supports_it(monkeypatch):
    from google.genai import types
    from pydantic import BaseModel

    class NewThinkingConfig(BaseModel):
        thinking_budget: int = 0
        include_thoughts: bool = False
    monkeypatch.setattr(types, "ThinkingConfig", NewThinkingConfig, raising=False)
    assert g.thinking_supported() is True
    seen = {}

    class Spy:
        def __init__(self, **kw):
            seen.update(kw)
    monkeypatch.setattr(types, "GenerateContentConfig", Spy)

    class C:
        class models:
            @staticmethod
            def generate_content(model, contents, config):
                return type("R", (), {"text": '{"findings": []}', "candidates": []})()
    g.set_client(C)
    g.generate_structured("p", "s", None, budget=None, thinking_budget=0)
    assert seen["thinking_config"].thinking_budget == 0


def test_prompt_is_short_and_contains_only_the_retrieved_chunks():
    _, fake, _ = run(lambda p, s: '{"findings": []}')
    prompt, system = fake.calls[0]["prompt"], fake.calls[0]["system"]
    assert prompt.count("<repo_chunk") == 2 and len(prompt) < 1500
    assert len(system) < 2200 and "JSON" not in system.split("TASK")[0]


def test_retrieval_budget_for_analysis_is_small():
    assert config.ANALYSIS_MAX_DOC_CHUNKS + config.ANALYSIS_MAX_CODE_CHUNKS <= 11
    assert config.ANALYSIS_MAX_CONTEXT_CHARS <= 9000 and config.GEMINI_MAX_CALLS_PER_ANALYSIS == 2


# ---------------------------------------------------------------------------- findings -> health score (full pipeline)
def test_pipeline_fenced_reply_gives_findings_and_a_real_health_score(client, gemini):
    from tests.conftest import smart_responder
    gemini.responder = lambda p, s: ("```json\n" + smart_responder(p, s) + "\n```") if "REPOSITORY HISTORY" not in p else smart_responder(p, s)
    client.post("/api/repositories/acme/shop/analyze")
    st = client.get("/api/repositories/acme/shop/analysis").json()
    assert st["status"] == "complete" and st["consistency"]["status"] == "ok"
    h = client.get("/api/repositories/acme/shop/health").json()
    assert h["analysis_complete"] is True and h["health_score"] is not None and h["health_score"] < 100
    assert h["total_findings"] == len(client.get("/api/repositories/acme/shop/findings").json()["findings"]) >= 1
    assert len(gemini.calls) == 2


def test_pipeline_retry_uses_budget_so_history_is_skipped_never_exceeding_two_calls(client, gemini):
    from tests.conftest import smart_responder
    state = {"n": 0}

    def flaky(p, s):
        state["n"] += 1
        return "oops not json" if state["n"] == 1 else smart_responder(p, s)
    gemini.responder = flaky
    client.post("/api/repositories/acme/shop/analyze")
    st = client.get("/api/repositories/acme/shop/analysis").json()
    assert len(gemini.calls) == 2                                            # 1 request + 1 retry, hard cap
    assert st["consistency"]["status"] == "ok" and st["history"]["status"] == "skipped"
    assert "limit of 2 Gemini calls" in st["history"]["message"]
    assert client.get("/api/repositories/acme/shop/health").json()["health_score"] < 100


def test_pipeline_failure_after_two_bad_replies_shows_message_and_no_fake_score(client, gemini):
    gemini.responder = lambda p, s: "still not json"
    client.post("/api/repositories/acme/shop/analyze")
    st = client.get("/api/repositories/acme/shop/analysis").json()
    assert st["status"] == "complete" and st["consistency"]["status"] == "failed" and len(gemini.calls) == 2
    h = client.get("/api/repositories/acme/shop/health").json()
    assert h["health_score"] is None and "malformed" in h["analysis_message"].lower()
