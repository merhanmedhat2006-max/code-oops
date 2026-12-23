"""Safe, lenient JSON extraction for Gemini replies. Never invents data: it only returns objects that are
complete, valid JSON exactly as the model wrote them.

Handles: plain JSON, ```json fences (also with prose around them, or an unterminated fence), a JSON value
embedded in prose, trailing commas, a bare list / single object instead of {"findings": [...]}, and
TRUNCATED output (recovers every complete finding object that precedes the cut).
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional

_FENCE = re.compile(r"```[a-zA-Z0-9_-]*\s*\n?(.*?)```", re.S)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")


def _loads(text: str) -> Optional[Any]:
    for candidate in (text, _TRAILING_COMMA.sub(r"\1", text)):
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    return None


def _balanced(text: str, start: int) -> Optional[str]:
    """Substring of the JSON value starting at text[start] ('{' or '['), string-aware; None if it never closes."""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def parse_json_lenient(text: str) -> Optional[Any]:
    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        return None
    value = _loads(text)
    if value is not None:
        return value
    for block in _FENCE.findall(text):                      # complete fenced blocks
        value = _loads(block.strip())
        if value is not None:
            return value
    unfenced = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)   # opening fence with no closing one
    unfenced = re.sub(r"\s*```\s*$", "", unfenced).strip()
    value = _loads(unfenced)
    if value is not None:
        return value
    m = re.search(r"[{\[]", unfenced)                       # a JSON value embedded in prose
    if m:
        chunk = _balanced(unfenced, m.start())
        if chunk:
            return _loads(chunk)
    return None


def recover_complete_objects(text: str, array_key: str = "findings") -> List[Any]:
    """From truncated output, return every COMPLETE object of the top-level array (`array_key`, or a bare array)."""
    text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", (text or "").lstrip("\ufeff").strip())
    m = re.search(r'"%s"\s*:\s*\[' % re.escape(array_key), text)
    if m:
        pos = m.end()
    elif text.startswith("["):
        pos = 1
    else:
        return []
    out: List[Any] = []
    while pos < len(text):
        nxt = text.find("{", pos)
        if nxt < 0:
            break
        if "]" in text[pos:nxt]:   # the array closed before the next object
            break
        chunk = _balanced(text, nxt)
        if not chunk:      # the object never closed: it was cut off -> discard it, keep earlier ones
            break
        obj = _loads(chunk)
        if isinstance(obj, dict):
            out.append(obj)
        pos = nxt + len(chunk)
    return out


@dataclass
class ParsedFindings:
    items: List[Any] = field(default_factory=list)
    status: str = "unusable"        # ok | salvaged | unusable
    detail: str = ""


def parse_findings_payload(text: str) -> ParsedFindings:
    """Turn raw model text into a list of raw finding dicts (or report why it cannot)."""
    value = parse_json_lenient(text)
    if isinstance(value, dict):
        if isinstance(value.get("findings"), list):
            return ParsedFindings(value["findings"], "ok")
        if "findings" in value and value["findings"] is None:
            return ParsedFindings([], "ok")
        if "title" in value and "type" in value:           # a single finding object
            return ParsedFindings([value], "ok")
        return ParsedFindings([], "unusable", "JSON object without a 'findings' list")
    if isinstance(value, list):
        return ParsedFindings(value, "ok")
    salvaged = recover_complete_objects(text)
    if salvaged:
        return ParsedFindings(salvaged, "salvaged", f"output was cut off; recovered {len(salvaged)} complete finding(s)")
    return ParsedFindings([], "unusable", "no valid JSON found" if (text or "").strip() else "empty response")
