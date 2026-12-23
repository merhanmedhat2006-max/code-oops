"""Markdown/RST/text parser: contiguous, line-accurate sections split at headings (levels 1-3).
Headings inside fenced code blocks are ignored."""
import re
from typing import Dict, List, Tuple

_HEADER = re.compile(r"^(#{1,3})\s+(.*\S)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


def parse_sections(content: str) -> List[Dict]:
    lines = content.split("\n")
    if not lines or not content.strip():
        return []
    markers: List[Tuple[int, str]] = []
    in_fence = False
    for idx, line in enumerate(lines):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _HEADER.match(line)
        if m:
            markers.append((idx + 1, m.group(2).strip()))
    if not markers:
        return [{"section": "Document", "start_line": 1, "end_line": len(lines)}]
    if markers[0][0] > 1 and "\n".join(lines[: markers[0][0] - 1]).strip():
        markers.insert(0, (1, "Intro"))
    elif markers[0][0] > 1:
        markers[0] = (1, markers[0][1])
    out = []
    for i, (start, title) in enumerate(markers):
        end = markers[i + 1][0] - 1 if i + 1 < len(markers) else len(lines)
        out.append({"section": title, "start_line": start, "end_line": end})
    return out
