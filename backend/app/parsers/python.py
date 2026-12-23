"""Python parser: splits a file into CONTIGUOUS, line-accurate segments (header, then one per top-level
function/class). Decorators stay with the function they decorate (important for `@app.post("/x")`
route evidence). Huge classes are split per method. Falls back to a regex scan on syntax errors."""
import ast
import re
from typing import Dict, List, Tuple

from app import config

_DEF_RE = re.compile(r"^(?:async\s+)?def\s+(\w+)\s*\(|^class\s+(\w+)\s*[:(]")


def _segments_from_markers(lines: List[str], markers: List[Tuple[int, str, str]]) -> List[Dict]:
    """markers: (start_line, symbol, kind) sorted by start. Segment i spans start_i .. start_{i+1}-1."""
    segs: List[Dict] = []
    if not markers:
        return [{"symbol": None, "kind": "module", "start_line": 1, "end_line": len(lines)}] if lines else []
    if markers[0][0] > 1 and "\n".join(lines[: markers[0][0] - 1]).strip():
        segs.append({"symbol": "module header", "kind": "module", "start_line": 1, "end_line": markers[0][0] - 1})
    elif markers[0][0] > 1:
        markers = [(1, markers[0][1], markers[0][2])] + markers[1:]
    for i, (start, name, kind) in enumerate(markers):
        end = markers[i + 1][0] - 1 if i + 1 < len(markers) else len(lines)
        segs.append({"symbol": name, "kind": kind, "start_line": start, "end_line": end})
    return segs


def _regex_markers(lines: List[str]) -> List[Tuple[int, str, str]]:
    markers = []
    for idx, line in enumerate(lines):
        m = _DEF_RE.match(line)
        if not m:
            continue
        start = idx + 1
        while start > 1 and lines[start - 2].startswith("@"):  # pull decorators up with the def
            start -= 1
        markers.append((start, m.group(1) or m.group(2), "class" if m.group(2) else "function"))
    return markers


def _ast_markers(content: str, lines: List[str]) -> List[Tuple[int, str, str]]:
    tree = ast.parse(content)
    markers = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            markers.append((start, node.name, kind))
            # Split a very large class per method so retrieval can point at the method.
            if isinstance(node, ast.ClassDef) and (node.end_lineno or 0) - start > 0:
                size = sum(len(l) + 1 for l in lines[start - 1:node.end_lineno])
                if size > config.MAX_CHUNK_CHARS * 1.5:
                    for sub in node.body:
                        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            sstart = min([sub.lineno] + [d.lineno for d in sub.decorator_list])
                            if sstart > start:
                                markers.append((sstart, f"{node.name}.{sub.name}", "method"))
    return sorted(set(markers))


def parse_symbols(content: str) -> List[Dict]:
    lines = content.split("\n")
    try:
        markers = _ast_markers(content, lines)
    except (SyntaxError, ValueError):
        markers = _regex_markers(lines)
    return _segments_from_markers(lines, markers)
