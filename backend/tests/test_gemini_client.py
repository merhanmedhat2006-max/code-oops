import pytest

from app.llm import gemini_client as g
from tests.fakes import FakeGemini, api_error


def _fake(*outcomes):
    """Responder that pops outcomes: an Exception is raised, a str is returned."""
    queue = list(outcomes)

    def responder(prompt, system):
        o = queue.pop(0)
        if isinstance(o, Exception):
            raise o
        return o
    return FakeGemini(responder)


def test_retries_429_with_exponential_backoff_then_succeeds(sleeps):
    fake = _fake(api_error(429), api_error(429), "hello")
    g.set_client(fake)
    assert g.generate("p") == "hello"
    assert len(fake.calls) == 3
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0] * 1.4          # 2s -> 4s (+jitter)


def test_retries_5xx_then_succeeds(sleeps):
    fake = _fake(api_error(503), "ok")
    g.set_client(fake)
    assert g.generate("p") == "ok" and len(sleeps) == 1


def test_persistent_429_raises_clear_quota_error_not_crash(sleeps):
    fake = _fake(*[api_error(429)] * 10)
    g.set_client(fake)
    with pytest.raises(g.GeminiQuotaError) as e:
        g.generate("p")
    assert "quota" in str(e.value).lower()
    assert len(fake.calls) == 4                                       # 1 + 3 retries, then give up


def test_persistent_5xx_raises_unavailable(sleeps):
    g.set_client(_fake(*[api_error(500)] * 10))
    with pytest.raises(g.GeminiUnavailableError):
        g.generate("p")


def test_404_means_model_not_found_and_is_not_retried(sleeps):
    fake = _fake(api_error(404, "models/gemini-1.5-flash is not found"))
    g.set_client(fake)
    with pytest.raises(g.GeminiModelError) as e:
        g.generate("p")
    assert "GEMINI_MODEL" in str(e.value) and len(fake.calls) == 1 and not sleeps


def test_auth_error_not_retried(sleeps):
    fake = _fake(api_error(403, "API key invalid"))
    g.set_client(fake)
    with pytest.raises(g.GeminiError):
        g.generate("p")
    assert len(fake.calls) == 1


def test_empty_response_is_an_error():
    g.set_client(_fake("   "))
    with pytest.raises(g.GeminiResponseError):
        g.generate("p")


def test_json_repair_is_attempted_once():
    fake = _fake("not json at all", '{"a": 1}')
    g.set_client(fake)
    assert g.generate_json("p") == {"a": 1} and len(fake.calls) == 2


def test_malformed_json_twice_raises():
    g.set_client(_fake("nope", "still nope"))
    with pytest.raises(g.GeminiResponseError):
        g.generate_json("p")


def test_json_in_markdown_fence_is_parsed():
    g.set_client(_fake('```json\n{"x": [1,2]}\n```'))
    assert g.generate_json("p") == {"x": [1, 2]}


def test_call_budget_is_enforced():
    fake = _fake("a", "b", "c")
    g.set_client(fake)
    b = g.CallBudget(2)
    g.generate("1", budget=b)
    g.generate("2", budget=b)
    with pytest.raises(g.GeminiBudgetExceeded):
        g.generate("3", budget=b)
    assert len(fake.calls) == 2


def test_no_repair_when_budget_is_exhausted():
    fake = _fake("garbage", '{"ok": 1}')
    g.set_client(fake)
    with pytest.raises(g.GeminiResponseError):
        g.generate_json("p", budget=g.CallBudget(1))
    assert len(fake.calls) == 1


def test_missing_key_gives_clear_error(monkeypatch):
    g.set_client(None)
    monkeypatch.setattr(g.config, "HAS_GEMINI_CREDS", False)
    with pytest.raises(g.GeminiNotConfiguredError):
        g.generate("p")


def test_module_has_no_embedding_api_usage():
    import inspect
    src = inspect.getsource(g)
    assert "embed_content" not in src and "embed" not in src.lower().replace("embedding", "")
