import pytest
from pydantic import ValidationError
from app.models.findings import Finding
from app.services.analysis_service import compute_health


def test_valid_finding_parses():
    f = Finding(
        title="Missing otp param",
        type="missing_parameter",
        severity="High",
        confidence=0.9,
        explanation="Docs omit otp.",
        documentation_evidence={"file": "README.md", "start_line": 1, "end_line": 2},
        code_evidence={"file": "login.py", "start_line": 1, "end_line": 2},
        suggested_update="Add otp to docs.",
    )
    assert f.severity == "High"
    assert 0 <= f.confidence <= 1


def test_invalid_severity_rejected():
    with pytest.raises(ValidationError):
        Finding(
            title="x", type="missing_parameter", severity="Critical",
            confidence=0.5, explanation="x",
        )


def test_confidence_out_of_range_rejected():
    with pytest.raises(ValidationError):
        Finding(
            title="x", type="missing_parameter", severity="Low",
            confidence=1.5, explanation="x",
        )


def test_compute_health_no_findings_is_perfect_score():
    health = compute_health([], total_files=10, doc_files=2)
    assert health["health_score"] == 100
    assert health["total_findings"] == 0


def test_compute_health_penalizes_high_severity_more():
    high_finding = Finding(title="a", type="missing_parameter", severity="High", confidence=0.9, explanation="x")
    low_finding = Finding(title="b", type="missing_parameter", severity="Low", confidence=0.9, explanation="x")
    high_health = compute_health([high_finding], total_files=10, doc_files=2)
    low_health = compute_health([low_finding], total_files=10, doc_files=2)
    assert high_health["health_score"] < low_health["health_score"]
