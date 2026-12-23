"""In-memory analysis results for REAL repositories only (the demo never touches this store).
Keyed by "owner/repo" and bound to the GitHub user that ran the analysis, so one user can never read
another user's analysis of a private repository."""
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

_store: Dict[str, Dict] = {}
_lock = threading.Lock()

STEP_KEYS = [
    "repository_connected", "reading_files", "detecting_documentation", "indexing_code", "indexing_documentation",
    "reading_history", "building_knowledge", "checking_consistency",
]


def _blank(user: str) -> Dict:
    return {
        "status": "in_progress", "user": user, "steps": {k: k == "repository_connected" for k in STEP_KEYS},
        "findings": [], "history": [], "project_map": {}, "all_files": [], "documentation_files": [],
        "vocab": set(), "warnings": [], "index": None, "consistency": None, "history_analysis": None,
        "error": None, "last_analysis_time": None,
    }


def try_start(repo: str, user: str) -> bool:
    """Begin a run. False if one is already in progress for this repository (prevents duplicate runs)."""
    with _lock:
        cur = _store.get(repo)
        if cur and cur["status"] == "in_progress":
            return False
        previous = cur if cur and cur["status"] == "complete" and cur["user"] == user else None
        _store[repo] = _blank(user)
        if previous:                       # keep showing the last good result while re-analysis runs
            _store[repo]["previous"] = {k: previous[k] for k in ("findings", "history", "last_analysis_time")}
        return True


def mark_step(repo: str, step: str):
    if repo in _store:
        _store[repo]["steps"][step] = True


def add_warning(repo: str, message: str):
    if repo in _store and message not in _store[repo]["warnings"]:
        _store[repo]["warnings"].append(message)


def set_error(repo: str, message: str):
    if repo not in _store:
        _store[repo] = _blank("")
    _store[repo]["status"] = "error"
    _store[repo]["error"] = message


def complete(repo: str, **fields):
    s = _store[repo]
    s.update(fields)
    s["steps"] = {k: True for k in STEP_KEYS}
    s["status"] = "complete"
    s["error"] = None
    s["last_analysis_time"] = datetime.now(timezone.utc).isoformat()


def get(repo: str) -> Optional[Dict]:
    return _store.get(repo)


def clear():  # tests
    with _lock:
        _store.clear()
