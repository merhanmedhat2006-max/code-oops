from typing import Dict

from fastapi import HTTPException, Request

from app.services import analysis_store, session_store
from app.services.github_service import GitHubService

SESSION_COOKIE = "session_id"
_UNAUTH = "Not authenticated. Please log in with GitHub, or use Try Demo."


def optional_session(request: Request):
    return session_store.get_session(request.cookies.get(SESSION_COOKIE))


def require_session(request: Request) -> Dict:
    session = optional_session(request)
    if not session:
        raise HTTPException(401, _UNAUTH)
    return session


def github_for(session: Dict) -> GitHubService:
    return GitHubService(session["access_token"])


def require_analysis(owner: str, repo: str, request: Request) -> Dict:
    """Real-repo read access: valid session AND the analysis belongs to this user. Returns the state."""
    session = require_session(request)
    state = analysis_store.get(f"{owner}/{repo}")
    if not state:
        raise HTTPException(404, "No analysis found for this repository. Trigger /analyze first.")
    if state.get("user") and state["user"] != session["user"].get("login"):
        raise HTTPException(403, "This analysis belongs to a different GitHub account.")
    return state
