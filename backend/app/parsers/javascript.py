"""JS/TS parser: contiguous, line-accurate segments split at function/class/type declarations and at
Express-style route registrations (`app.get('/x', ...)`), which are the API surface docs talk about."""
import re
from typing import Dict, List, Tuple

_DECL = [
    re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*[(<]"),
    re.compile(r"^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|\w+\s*=>)"),
    re.compile(r"^(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(\w+)"),
    re.compile(r"^(?:export\s+)?(?:interface|enum)\s+(\w+)"),
    re.compile(r"^(?:export\s+)?type\s+(\w+)\s*(?:<[^>]*>)?\s*="),
]
_ROUTE = re.compile(r"^\s*(?:app|router|server|api)\.(get|post|put|patch|delete|use|all)\s*\(\s*['\"`]([^'\"`]*)['\"`]")


def parse_symbols(content: str) -> List[Dict]:
    lines = content.split("\n")
    markers: List[Tuple[int, str, str]] = []
    for idx, line in enumerate(lines):
        for pat in _DECL:
            m = pat.match(line)
            if m:
                markers.append((idx + 1, m.group(1), "function"))
                break
        else:
            r = _ROUTE.match(line)
            if r:
                markers.append((idx + 1, f"route {r.group(1).upper()} {r.group(2)}", "route"))
    if not markers:
        return [{"symbol": None, "kind": "module", "start_line": 1, "end_line": len(lines)}] if lines else []

    segs: List[Dict] = []
    if markers[0][0] > 1 and "\n".join(lines[: markers[0][0] - 1]).strip():
        segs.append({"symbol": "module header", "kind": "module", "start_line": 1, "end_line": markers[0][0] - 1})
    elif markers[0][0] > 1:
        markers[0] = (1, markers[0][1], markers[0][2])
    for i, (start, name, kind) in enumerate(markers):
        end = markers[i + 1][0] - 1 if i + 1 < len(markers) else len(lines)
        segs.append({"symbol": name, "kind": kind, "start_line": start, "end_line": end})
    return segs
