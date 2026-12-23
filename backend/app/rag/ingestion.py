"""Repository file selection + fetching. Pure filtering/prioritisation logic is sync and unit-testable;
nothing here touches Gemini or embeddings."""
import os
from typing import Dict, List

from app import config
from app.services.github_service import GitHubService


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _classify(path: str) -> str:
    lower = path.lower()
    filename = os.path.basename(lower)
    ext = _ext(lower)
    if filename in config.CONFIG_FILENAMES:
        return "configuration"
    if ext in config.SOURCE_EXTENSIONS:
        return "source_code"
    if ext in (".md", ".mdx", ".rst"):
        return "documentation"
    if ext == ".txt" and (lower.startswith(config.DOC_TEXT_DIRS) or filename.startswith(("readme", "changelog", "contributing"))):
        return "documentation"
    return "skip"


def _is_ignored(path: str) -> bool:
    lower = path.lower()
    parts = lower.split("/")
    if any(p in config.IGNORED_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    if name in config.IGNORED_FILENAMES or name.endswith(config.IGNORED_FILENAME_SUFFIXES):
        return True
    return _ext(name) in config.IGNORED_EXTENSIONS


def _priority(path: str, kind: str) -> int:
    """Lower = more important. README -> docs -> config -> API/auth/entrypoint code -> other code -> tests."""
    lower = path.lower()
    name = os.path.basename(lower)
    if name.startswith("readme") and "/" not in lower:
        return 0
    if kind == "documentation":
        return 1 if lower.startswith(config.DOC_TEXT_DIRS) or "/" not in lower else 2
    if kind == "configuration":
        return 3
    is_test = "test" in lower.split("/") or "tests" in lower.split("/") or name.startswith("test_") or ".test." in name or ".spec." in name
    if is_test:
        return 7
    if any(k in lower for k in ("api", "route", "auth", "login", "endpoint", "controller", "handler", "main", "app.", "server", "index", "config", "settings", "model", "schema")):
        return 4
    return 5 if lower.count("/") <= 2 else 6


async def select_files(gh: GitHubService, owner: str, repo: str, branch: str) -> Dict:
    """Pick a prioritised, size-bounded subset. Returns {"files": [...], "report": {...}}."""
    tree = await gh.get_tree(owner, repo, branch)
    candidates: List[Dict] = []
    skipped_large = 0
    for item in tree["blobs"]:
        path = item["path"]
        if _is_ignored(path):
            continue
        kind = _classify(path)
        if kind == "skip":
            continue
        size = item.get("size") or 0
        if size > config.MAX_FILE_SIZE_BYTES:
            skipped_large += 1
            continue
        candidates.append({"path": path, "kind": kind, "size": size, "sha": item.get("sha")})

    candidates.sort(key=lambda c: (_priority(c["path"], c["kind"]), c["size"], c["path"]))
    selected, total = [], 0
    for c in candidates:
        if len(selected) >= config.MAX_FILES_TO_FETCH or total + c["size"] > config.MAX_TOTAL_BYTES:
            continue
        selected.append(c)
        total += c["size"]
    report = {
        "candidate_files": len(candidates), "selected_files": len(selected), "skipped_too_large": skipped_large,
        "skipped_over_limit": len(candidates) - len(selected), "selected_bytes": total,
        "tree_truncated": tree["truncated"],
    }
    return {"files": selected, "report": report}


async def fetch_file_contents(gh: GitHubService, owner: str, repo: str, files: List[Dict]) -> List[Dict]:
    blobs = await gh.get_blobs(owner, repo, [f["sha"] for f in files if f.get("sha")])
    fetched = []
    for f in files:
        content = blobs.get(f.get("sha"))
        if content is None or not content.strip():
            continue
        fetched.append({**f, "content": content})
    return fetched
