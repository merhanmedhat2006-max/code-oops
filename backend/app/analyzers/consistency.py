"""Documentation-vs-code consistency analysis: ONE Gemini call over a bounded, retrieved context.

Gemini returns chunk labels + verbatim snippets. The backend then (1) validates each item with Pydantic,
(2) checks the snippet really occurs in that chunk, (3) fills file / lines / symbol from chunk metadata.
Anything that cannot be verified is dropped -- the model cannot invent a location or a quote.
"""
import json
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from pydantic import ValidationError

from app import config
from app.llm import gemini_client, json_utils
from app.llm.schema import gemini_schema
from app.models.findings import Evidence, Finding, RawFinding, RawFindingsOutput
from app.rag import grounding
from app.services import result_cache

log = logging.getLogger("codeoops.consistency")
PROMPT_VERSION = "consistency-v4"

# The output structure is enforced by Gemini's response schema (derived from RawFindingsOutput), so the prompt
# stays short: rules only, no JSON format description.
SYSTEM = grounding.DATA_RULES + """

TASK: find documentation-vs-code mismatches using ONLY the blocks below.
- Report a mismatch only if the blocks prove it. If unsure, or nothing is proven, return {"findings": []}.
- Cite block ids and copy a SHORT snippet (under 160 chars) VERBATIM from each cited block; a finding whose snippet
  is not found verbatim is discarded.
- documentation_evidence: a documentation (or .env/config) block; null only for "missing in docs" types.
  code_evidence: a source_code or configuration block; always required.
- At most 5 findings. Explanation: 1-2 sentences. suggested_update: under 200 characters."""

RETRY_SUFFIX = ("\n\nIMPORTANT: your previous reply was cut off or was not valid JSON. Reply again with AT MOST 3 findings, "
                "one-sentence explanations, snippets under 100 characters, suggested_update under 100 characters.")

_SCHEMA = None


def _schema():
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = gemini_schema(RawFindingsOutput)   # derived from the existing Pydantic model
    return _SCHEMA


@dataclass
class ConsistencyResult:
    findings: List[Finding] = field(default_factory=list)
    status: str = "ok"            # ok | skipped
    message: str = ""
    chunks_sent: int = 0
    chars_sent: int = 0
    dropped: int = 0              # model items rejected by validation / evidence checks
    gemini_calls: int = 0
    cached: bool = False
    finish_reason: Optional[str] = None
    warning: str = ""             # e.g. output was truncated and only complete findings were recovered


def _to_evidence(raw, labels: Dict[str, Dict], allowed_types: set) -> Optional[Evidence]:
    hit = labels.get(raw.chunk_id)
    if not hit:
        return None
    meta = hit["metadata"]
    if meta.get("type") not in allowed_types:
        return None
    if not grounding.snippet_in_text(raw.snippet, hit["text"]):
        return None
    start, end = grounding.locate_lines(raw.snippet, hit)
    return Evidence(
        file=meta.get("file"), start_line=start, end_line=end, snippet=grounding.excerpt(raw.snippet),
        section=meta.get("section") or None, symbol=meta.get("symbol") or None)


def resolve_findings(items: list, labels: Dict[str, Dict]) -> tuple:
    """Validate + verify raw model items. Returns (findings, dropped_count)."""
    findings: List[Finding] = []
    seen = set()
    dropped = 0
    for item in items:
        try:
            raw = RawFinding.model_validate(item)
        except (ValidationError, TypeError):
            dropped += 1
            continue
        if raw.confidence < config.MIN_FINDING_CONFIDENCE or not raw.code_evidence:
            dropped += 1
            continue
        code_ev = _to_evidence(raw.code_evidence, labels, {"source_code", "configuration"})
        doc_ev = None
        if raw.documentation_evidence:
            doc_ev = _to_evidence(raw.documentation_evidence, labels, {"documentation", "configuration"})
            if doc_ev is None:       # cited evidence that does not verify -> reject the whole finding
                dropped += 1
                continue
            if raw.documentation_evidence.chunk_id == raw.code_evidence.chunk_id:
                dropped += 1
                continue
        if code_ev is None:
            dropped += 1
            continue
        key = (raw.type.value, code_ev.file, code_ev.start_line, doc_ev.file if doc_ev else None)
        if key in seen or raw.title.strip().lower() in {f.title.strip().lower() for f in findings}:
            continue
        seen.add(key)
        findings.append(Finding(
            title=raw.title.strip(), type=raw.type, severity=raw.severity, confidence=raw.confidence,
            explanation=raw.explanation.strip(), documentation_evidence=doc_ev, code_evidence=code_ev,
            suggested_update=raw.suggested_update, evidence_verified=True))
    return findings, dropped


def _request_findings(prompt: str, budget: gemini_client.CallBudget):
    """Ask Gemini for findings: 1 request, plus 1 retry ONLY if the reply is empty / truncated / not parseable.
    Quota (429), model and availability errors propagate immediately -- they are never retried.
    Returns (items, status, finish_reason)."""
    problem = "no response"
    finish: Optional[str] = None
    for attempt in range(2):
        if budget.remaining < 1:
            break
        try:
            text, finish = gemini_client.generate_structured(
                prompt + (RETRY_SUFFIX if attempt else ""), SYSTEM, _schema(), budget=budget,
                max_output_tokens=config.GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS, max_attempts=1,
                thinking_budget=config.GEMINI_THINKING_BUDGET)
        except gemini_client.GeminiResponseError as e:      # empty / blocked reply counts as an unusable reply
            problem = str(e)
            log.warning("Consistency attempt %d: %s", attempt + 1, e)
            continue
        parsed = json_utils.parse_findings_payload(text)
        if parsed.status in ("ok", "salvaged"):
            return parsed.items, parsed.status, finish
        problem = f"{parsed.detail}; finish_reason={finish}"
        log.warning("Consistency attempt %d unusable (%s). Reply started with: %r", attempt + 1, problem, text[:200])
    hint = gemini_client.max_tokens_hint() if finish == "MAX_TOKENS" else ""
    raise gemini_client.GeminiResponseError(f"Gemini returned malformed or truncated JSON twice ({problem}).{hint}")


def analyze_consistency(retrieved: Dict[str, List[Dict]], budget: gemini_client.CallBudget) -> ConsistencyResult:
    docs, code = retrieved.get("documentation", []), retrieved.get("code", [])
    if not docs:
        return ConsistencyResult(status="skipped", message="Insufficient repository evidence: no documentation relevant to the code was found, so there is nothing to compare.")
    if not code:
        return ConsistencyResult(status="skipped", message="Insufficient repository evidence: no source code or configuration was indexed to compare against the documentation.")

    context, labels = grounding.format_chunks(docs + code, prefix="K")
    prompt = f"RETRIEVED REPOSITORY CONTEXT:\n\n{context}\n\nReturn the findings."
    result = ConsistencyResult(chunks_sent=len(docs) + len(code), chars_sent=len(context))

    key = result_cache.make_key(PROMPT_VERSION, SYSTEM, prompt)
    items = result_cache.get(key)                           # only fully-parsed replies are ever cached
    if items is not None:
        result.cached = True
    else:
        before = budget.used
        try:
            items, status, result.finish_reason = _request_findings(prompt, budget)
        finally:
            result.gemini_calls = budget.used - before
        if status == "ok":
            result_cache.put(key, items)
        else:                                               # truncated: keep what is complete, never cache partial data
            result.warning = (f"Gemini's reply was cut off (finish_reason={result.finish_reason}); recovered {len(items)} "
                              "complete finding(s). Findings after the cut-off point may be missing.")

    if not isinstance(items, list):
        raise gemini_client.GeminiResponseError("Gemini returned JSON in an unexpected shape for consistency analysis.")
    result.findings, result.dropped = resolve_findings(items, labels)
    if not result.findings:
        result.message = "No documentation/code mismatches could be proven from the retrieved evidence."
    return result
