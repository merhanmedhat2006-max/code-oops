"""Efficient chunking.

* Parsers return contiguous, line-accurate segments.
* Small adjacent segments are PACKED together (no tiny chunks); oversized ones are split on line
  boundaries with exact line ranges.
* Every chunk gets a deterministic content hash + id, which drives incremental indexing.
"""
import hashlib
import os
from typing import Dict, List, Optional

from app import config
from app.parsers import python as py_parser, javascript as js_parser, markdown as md_parser
from app.rag import embeddings


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _slice(lines: List[str], start: int, end: int) -> str:
    return "\n".join(lines[start - 1:end])


def _split_by_lines(lines: List[str], start: int, end: int, max_chars: int) -> List[tuple]:
    """Split [start,end] into pieces <= max_chars on LINE boundaries. Returns [(start, end)]."""
    pieces, cur_start, cur_len = [], start, 0
    for ln in range(start, end + 1):
        add = len(lines[ln - 1]) + 1
        if cur_len + add > max_chars and ln > cur_start:
            pieces.append((cur_start, ln - 1))
            cur_start, cur_len = ln, 0
        cur_len += add
    pieces.append((cur_start, end))
    return pieces


def _label(names: List[Optional[str]]) -> str:
    uniq = [n for n in dict.fromkeys(n for n in names if n)]
    if len(uniq) <= 4:
        return ", ".join(uniq)
    return ", ".join(uniq[:4]) + f" (+{len(uniq) - 4} more)"


def _pack(lines: List[str], segments: List[Dict], name_key: str) -> List[Dict]:
    """Pack contiguous segments into chunks of ~TARGET chars; split segments larger than MAX."""
    # 1) expand oversized segments into line-accurate sub-segments
    flat: List[Dict] = []
    for seg in segments:
        size = len(_slice(lines, seg["start_line"], seg["end_line"]))
        if size > config.MAX_CHUNK_CHARS:
            for s, e in _split_by_lines(lines, seg["start_line"], seg["end_line"], config.TARGET_CHUNK_CHARS):
                flat.append({**seg, "start_line": s, "end_line": e})
        else:
            flat.append(seg)
    # 2) greedy packing of adjacent segments
    groups: List[List[Dict]] = []
    cur: List[Dict] = []
    cur_len = 0
    for seg in flat:
        seg_len = len(_slice(lines, seg["start_line"], seg["end_line"]))
        if cur and cur_len + seg_len > config.TARGET_CHUNK_CHARS:
            groups.append(cur)
            cur, cur_len = [], 0
        cur.append(seg)
        cur_len += seg_len + 1
    if cur:
        groups.append(cur)
    # 3) fold a tiny trailing group into its predecessor when it fits
    if len(groups) >= 2:
        last_len = len(_slice(lines, groups[-1][0]["start_line"], groups[-1][-1]["end_line"]))
        prev_len = len(_slice(lines, groups[-2][0]["start_line"], groups[-2][-1]["end_line"]))
        if last_len < config.MIN_CHUNK_CHARS and prev_len + last_len <= config.MAX_CHUNK_CHARS:
            groups[-2].extend(groups.pop())
    out = []
    for g in groups:
        start, end = g[0]["start_line"], g[-1]["end_line"]
        out.append({
            "start_line": start, "end_line": end, "text": _slice(lines, start, end),
            "label": _label([s.get(name_key) for s in g]),
        })
    return out


def content_hash(embed_text: str) -> str:
    """Deterministic hash of exactly what gets embedded + the model/version that embeds it."""
    h = hashlib.sha256()
    h.update(embeddings.model_fingerprint().encode())
    h.update(b"\0")
    h.update(embed_text.encode("utf-8", errors="replace"))
    return h.hexdigest()


def _finalize(chunks: List[Dict], repo: str, path: str) -> List[Dict]:
    """Add embed_text, content_hash, chunk_id and the full metadata set."""
    seen: Dict[str, int] = {}
    out = []
    for c in chunks:
        meta = c["metadata"]
        label = meta.get("symbol") or meta.get("section") or ""
        embed_text = f"{path}\n{label}\n{c['text']}" if label else f"{path}\n{c['text']}"
        h = content_hash(embed_text)
        n = seen.get(h, 0)
        seen[h] = n + 1
        chunk_id = f"{h[:40]}-{n}" if n else h[:40]
        full = {
            "repository": repo, "file": path, "type": "", "language": "", "symbol": "", "section": "",
            "start_line": 1, "end_line": 1, **meta,
            "chunk_id": chunk_id, "content_hash": h,
            "embedding_model": config.LOCAL_EMBED_MODEL, "embedding_version": config.EMBEDDING_VERSION,
        }
        out.append({"id": chunk_id, "text": c["text"], "embed_text": embed_text, "metadata": full})
    return out


def chunk_file(repo_full_name: str, path: str, content: str, file_kind: str) -> List[Dict]:
    """file_kind: 'source_code' | 'documentation' | 'configuration'. Returns finalized chunks."""
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    if not content.strip():
        return []
    lines = content.split("\n")
    raw: List[Dict] = []

    if file_kind == "documentation":
        segs = md_parser.parse_sections(content)
        for p in _pack(lines, segs, "section"):
            raw.append({"text": p["text"], "metadata": {
                "type": "documentation", "section": p["label"], "start_line": p["start_line"], "end_line": p["end_line"]}})
    elif file_kind == "source_code":
        language = config.SOURCE_EXTENSIONS.get(_ext(path), "unknown")
        parser = py_parser if language == "python" else js_parser
        for p in _pack(lines, parser.parse_symbols(content), "symbol"):
            raw.append({"text": p["text"], "metadata": {
                "type": "source_code", "language": language, "symbol": p["label"],
                "start_line": p["start_line"], "end_line": p["end_line"]}})
    else:
        segs = [{"symbol": os.path.basename(path), "start_line": 1, "end_line": len(lines)}]
        for p in _pack(lines, segs, "symbol"):
            raw.append({"text": p["text"], "metadata": {
                "type": "configuration", "start_line": p["start_line"], "end_line": p["end_line"]}})
    return _finalize([c for c in raw if c["text"].strip()], repo_full_name, path)


def history_chunks(repo: str, commits: List[Dict], issues: List[Dict], pulls: List[Dict]) -> List[Dict]:
    """Searchable chunks for REAL commits / PRs / issues, so chat can answer history questions from them."""
    raw = []
    for c in commits:
        raw.append(("commit", f"commit {c['sha']}", f"Commit {c['sha']} by {c.get('author')} on {(c.get('date') or '')[:10]}:\n"
                    f"{c.get('message', '')}" + (f"\nFiles changed: {', '.join(c.get('files', [])[:12])}" if c.get("files") else "")))
    for p in pulls:
        raw.append(("pull_request", f"PR #{p['number']}", f"Pull request #{p['number']} [{p['state']}]: {p['title']}\n{p.get('body') or ''}"
                    + (f"\nMerged at {p['merged_at'][:10]}" if p.get("merged_at") else "")))
    for i in issues:
        raw.append(("issue", f"Issue #{i['number']}", f"Issue #{i['number']} [{i['state']}]: {i['title']}\n{i.get('body') or ''}"))

    out = []
    seen: Dict[str, int] = {}
    for kind, ref, text in raw:
        embed_text = f"{ref}\n{text}"
        h = content_hash(embed_text)
        n = seen.get(h, 0)
        seen[h] = n + 1
        cid = f"{h[:40]}-{n}" if n else h[:40]
        out.append({"id": cid, "text": text, "embed_text": embed_text, "metadata": {
            "repository": repo, "file": ref, "ref": ref, "type": kind, "language": "", "symbol": "", "section": "",
            "start_line": 0, "end_line": 0, "chunk_id": cid, "content_hash": h,
            "embedding_model": config.LOCAL_EMBED_MODEL, "embedding_version": config.EMBEDDING_VERSION}})
    return out
