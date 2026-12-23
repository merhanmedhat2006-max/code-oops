from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    high = "High"
    medium = "Medium"
    low = "Low"


class FindingType(str, Enum):
    missing_parameter = "missing_parameter"
    wrong_parameter = "wrong_parameter"
    missing_endpoint = "missing_endpoint"
    outdated_endpoint = "outdated_endpoint"
    outdated_behavior = "outdated_behavior"
    wrong_return_value = "wrong_return_value"
    missing_configuration = "missing_configuration"
    outdated_example = "outdated_example"
    dependency_mismatch = "dependency_mismatch"
    documentation_code_mismatch = "documentation_code_mismatch"


# ---------------------------------------------------------------------------------------------
# What the API returns (evidence fields are filled by the BACKEND from retrieved chunks)
# ---------------------------------------------------------------------------------------------
class Evidence(BaseModel):
    file: str
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    snippet: Optional[str] = None
    section: Optional[str] = None
    symbol: Optional[str] = None


class Finding(BaseModel):
    title: str
    type: FindingType
    severity: Severity
    confidence: float = Field(ge=0, le=1)
    explanation: str
    documentation_evidence: Optional[Evidence] = None
    code_evidence: Optional[Evidence] = None
    suggested_update: Optional[str] = None
    evidence_verified: bool = True  # every snippet was found verbatim in the retrieved repository text


# ---------------------------------------------------------------------------------------------
# What Gemini must return (labels + verbatim snippets only; file/lines are resolved server-side)
# ---------------------------------------------------------------------------------------------
class RawEvidence(BaseModel):
    chunk_id: str
    snippet: str = Field(min_length=3)


class RawFinding(BaseModel):
    title: str = Field(min_length=3)
    type: FindingType
    severity: Severity
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(min_length=10)
    documentation_evidence: Optional[RawEvidence] = None
    code_evidence: Optional[RawEvidence] = None
    suggested_update: Optional[str] = None


class RawFindingsOutput(BaseModel):
    findings: List[RawFinding] = []


class HistoryEvent(BaseModel):
    title: str
    what_changed: str
    when: Optional[str] = None
    commit_sha: Optional[str] = None
    related_pr: Optional[str] = None
    related_issue: Optional[str] = None
    why: str
    why_evidence: Optional[str] = None      # verbatim quote from a real commit/PR/issue backing `why`
    sources: List[str] = []                 # e.g. ["commit abc1234", "PR #42"]
    files_changed: List[str] = []


class RawHistoryEvent(BaseModel):
    title: str = Field(min_length=2)
    what_changed: str = Field(min_length=5)
    source_ids: List[str] = Field(min_length=1)
    why: Optional[str] = None
    why_quote: Optional[str] = None
    why_source_id: Optional[str] = None


class RawHistoryOutput(BaseModel):
    events: List[RawHistoryEvent] = []


class ChatCitation(BaseModel):
    chunk_id: str
    quote: Optional[str] = None


class ChatModelOutput(BaseModel):
    sufficient_evidence: bool
    answer: str = ""
    citations: List[ChatCitation] = []


# ---------------------------------------------------------------------------------------------
class ChatSource(BaseModel):
    file: str                       # path, or "commit abc1234" / "PR #42" / "Issue #38" for history sources
    type: str
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    symbol: Optional[str] = None
    section: Optional[str] = None
    snippet: Optional[str] = None
    similarity: Optional[float] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[ChatSource] = []
    # answered | out_of_scope | insufficient_evidence | history_unavailable
    status: str = "answered"
    gemini_used: bool = False
    demo: bool = False


class ChatTurn(BaseModel):
    role: str
    content: str


class AnalysisStatus(BaseModel):
    repository: str
    status: str
    steps: Dict[str, bool]
    error: Optional[str] = None
    warnings: List[str] = []
    index: Optional[Dict[str, Any]] = None
