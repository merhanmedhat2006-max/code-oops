"""Distinguish an unavailable analysis from a clean report through the public API."""
import pytest

from app.analyzers.history import analyze_history
from app.llm.gemini_client import CallBudget, GeminiUnavailableError
from tests.fakes import api_error

ROOT = "/api/repositories/acme/shop"


def analyze(client):
    assert client.post(f"{ROOT}/analyze").status_code == 200
    result = client.get(f"{ROOT}/analysis").json()
    assert result["status"] == "complete"
    return result


def unavailable(prompt, system):
    raise api_error(503, "Service unavailable")


def test_unavailable_service_never_reports_a_clean_repo(client, gemini):
    gemini.responder = unavailable
    result = analyze(client)
    assert result["consistency"]["status"] == "failed"
    assert result["history"]["status"] == "skipped"
    assert client.get(f"{ROOT}/health").json()["health_score"] is None


def test_successful_empty_report_is_clean(client, gemini):
    gemini.responder = lambda prompt, system: '{"events":[]}' if "REPOSITORY HISTORY" in prompt else '{"findings":[]}'
    result = analyze(client)
    assert result["consistency"]["status"] == "ok"
    assert client.get(f"{ROOT}/findings").json()["findings"] == []
    assert client.get(f"{ROOT}/health").json()["health_score"] == 100


def test_failed_history_preserves_verified_findings_and_counts_call(client, smart_gemini):
    respond = smart_gemini.responder

    def partial(prompt, system):
        if "REPOSITORY HISTORY" in prompt:
            return unavailable(prompt, system)
        return respond(prompt, system)

    smart_gemini.responder = partial
    result = analyze(client)
    assert result["history"]["status"] == "failed"
    assert result["history"]["gemini_calls"] == 1
    assert result["consistency"]["status"] == "ok"
    findings = client.get(f"{ROOT}/findings").json()["findings"]
    assert any(f["evidence_verified"] and "OTP" in f["title"] for f in findings)
    assert client.get(f"{ROOT}/health").json()["health_score"] < 100


def test_history_reports_provider_failure(gemini):
    gemini.responder = unavailable
    with pytest.raises(GeminiUnavailableError):
        analyze_history([{"sha": "abc", "message": "change"}], [], [], CallBudget(1))


def test_empty_history_spends_no_budget(gemini):
    budget = CallBudget(1)
    assert analyze_history([], [], [], budget).events == []
    assert budget.used == 0
    assert gemini.calls == []
