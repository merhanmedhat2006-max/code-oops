"""Parser tested against MOCK Gemini replies (no network): fences, prose, truncation, shapes, garbage."""
import json

import pytest

from app.llm import json_utils as ju
from app.llm.schema import gemini_schema
from app.models.findings import RawFinding, RawFindingsOutput

F1 = {"title": "OTP missing in README", "type": "missing_parameter", "severity": "High", "confidence": 0.9,
      "explanation": "Docs omit the otp parameter that the code requires.",
      "documentation_evidence": {"chunk_id": "K1", "snippet": "email\npassword"},
      "code_evidence": {"chunk_id": "K2", "snippet": "def login(email, password, otp):"}, "suggested_update": "add otp"}
F2 = {**F1, "title": "Stripe version mismatch", "type": "dependency_mismatch"}
PAYLOAD = {"findings": [F1, F2]}


def parse(text):
    return ju.parse_findings_payload(text)


def test_plain_json():
    r = parse(json.dumps(PAYLOAD))
    assert r.status == "ok" and len(r.items) == 2


def test_json_in_json_fence():
    r = parse("```json\n" + json.dumps(PAYLOAD, indent=2) + "\n```")
    assert r.status == "ok" and r.items[0]["title"] == F1["title"]


def test_fence_without_language_and_with_prose_around_it():
    r = parse("Here are the findings:\n\n```\n" + json.dumps(PAYLOAD) + "\n```\n\nLet me know if you need more.")
    assert r.status == "ok" and len(r.items) == 2


def test_unterminated_fence():
    r = parse("```json\n" + json.dumps(PAYLOAD))
    assert r.status == "ok" and len(r.items) == 2


def test_json_embedded_in_prose_without_fence():
    r = parse("Sure! " + json.dumps(PAYLOAD) + " Hope that helps.")
    assert r.status == "ok" and len(r.items) == 2


def test_trailing_commas_and_bom():
    txt = '\ufeff{"findings": [' + json.dumps(F1) + ',],}'
    assert parse(txt).status == "ok"


def test_braces_inside_strings_do_not_confuse_the_extractor():
    f = {**F1, "explanation": 'Docs show {"a": [1,2]} and a } brace inside text.'}
    r = parse("Result: " + json.dumps({"findings": [f]}) + " done")
    assert r.status == "ok" and "brace" in r.items[0]["explanation"]


@pytest.mark.parametrize("payload", [[F1], F1, {"findings": [F1]}])
def test_accepts_bare_list_single_object_and_wrapped(payload):
    r = parse(json.dumps(payload))
    assert r.status == "ok" and len(r.items) == 1


def test_empty_findings_is_a_valid_answer_not_an_error():
    for t in ('{"findings": []}', '{"findings": null}', "```json\n{\"findings\": []}\n```"):
        r = parse(t)
        assert r.status == "ok" and r.items == []


def test_truncated_output_recovers_only_complete_findings():
    full = json.dumps(PAYLOAD)
    cut = full[: full.index('"Stripe version mismatch"') + 30]          # cut inside the 2nd finding
    r = parse(cut)
    assert r.status == "salvaged" and len(r.items) == 1 and r.items[0]["title"] == F1["title"]


def test_truncated_inside_fence_and_inside_a_string():
    full = "```json\n" + json.dumps(PAYLOAD, indent=2)
    r = parse(full[: len(full) - 40])
    assert r.status == "salvaged" and r.items[0]["title"] == F1["title"]


def test_truncated_before_first_finding_completes_is_unusable():
    r = parse('{"findings": [{"title": "OTP missing", "type": "missing_par')
    assert r.status == "unusable"


@pytest.mark.parametrize("bad", ["", "   ", "I could not find any issues.", "{not json", '{"foo": "bar"}', "null", "42"])
def test_garbage_is_unusable_never_invented(bad):
    r = parse(bad)
    assert r.status in ("unusable",) or (r.status == "ok" and r.items == [] and bad == "null")


def test_recovered_items_are_exactly_what_the_model_wrote():
    full = json.dumps(PAYLOAD)
    r = parse(full[: full.rindex(',"title"')] if ',"title"' in full else full[:-50])
    for item in r.items:
        assert item in PAYLOAD["findings"]


def test_items_validate_with_the_existing_pydantic_schema():
    for item in parse(json.dumps(PAYLOAD)).items:
        RawFinding.model_validate(item)
    assert RawFindingsOutput.model_validate(PAYLOAD).findings[0].confidence == 0.9


def test_derived_gemini_schema_comes_from_the_pydantic_model():
    s = gemini_schema(RawFindingsOutput).model_dump(exclude_none=True)
    item = s["properties"]["findings"]["items"]
    assert set(item["required"]) == {"title", "type", "severity", "confidence", "explanation"}
    assert "default" not in json.dumps(s) and "$ref" not in json.dumps(s)
    assert item["properties"]["code_evidence"]["nullable"] is True
    assert set(item["properties"]["severity"]["enum"]) == {"High", "Medium", "Low"}
