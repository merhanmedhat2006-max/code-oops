import secrets
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app import config
from app.services import github_service, session_store
from app.services.github_service import GitHubService

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_COOKIE = "session_id"
STATE_COOKIE = "oauth_state"


def _login_redirect(error_code: str) -> RedirectResponse:
    resp = RedirectResponse(f"{config.FRONTEND_URL}/login?error={quote(error_code)}")
    resp.delete_cookie(STATE_COOKIE)
    return resp


@router.get("/github")
def github_login():
    if not config.HAS_GITHUB_CREDS:
        raise HTTPException(503, "GitHub OAuth is not configured on the server. Set GITHUB_CLIENT_ID / "
                                 "GITHUB_CLIENT_SECRET in backend/.env, or use Try Demo.")
    state = secrets.token_urlsafe(24)  # CSRF protection: must come back unchanged in the callback
    params = urlencode({
        "client_id": config.GITHUB_CLIENT_ID, "redirect_uri": config.GITHUB_REDIRECT_URI,
        "scope": "repo read:user", "state": state,
    })
    resp = RedirectResponse(f"https://github.com/login/oauth/authorize?{params}")
    resp.set_cookie(STATE_COOKIE, session_store.sign_value(state), httponly=True, samesite="lax",
                    secure=config.FRONTEND_URL.startswith("https"), max_age=600)
    return resp


@router.get("/github/callback")
async def github_callback(request: Request, code: str = None, error: str = None, state: str = None):
    if not config.HAS_GITHUB_CREDS:
        return _login_redirect("github_not_configured")
    if error:  # e.g. access_denied when the user clicks "Cancel" on GitHub
        return _login_redirect(error)
    if not code:
        return _login_redirect("missing_code")
    expected = session_store.unsign_value(request.cookies.get(STATE_COOKIE))
    if not expected or not state or not secrets.compare_digest(expected, state):
        return _login_redirect("invalid_state")

    try:
        async with httpx.AsyncClient(timeout=15, transport=github_service.DEFAULT_TRANSPORT) as client:
            token_resp = await client.post(
                "https://github.com/login/oauth/access_token", headers={"Accept": "application/json"},
                data={"client_id": config.GITHUB_CLIENT_ID, "client_secret": config.GITHUB_CLIENT_SECRET,
                      "code": code, "redirect_uri": config.GITHUB_REDIRECT_URI})
    except httpx.HTTPError:
        return _login_redirect("github_unreachable")
    try:
        token_data = token_resp.json()
    except ValueError:
        return _login_redirect("token_exchange_failed")
    access_token = token_data.get("access_token")
    if not access_token:
        return _login_redirect(token_data.get("error", "token_exchange_failed"))

    try:
        user = await GitHubService(access_token).get_user()
    except HTTPException:
        return _login_redirect("github_user_fetch_failed")

    cookie = session_store.create_session(access_token, user)
    resp = RedirectResponse(f"{config.FRONTEND_URL}/repositories")
    resp.delete_cookie(STATE_COOKIE)
    resp.set_cookie(SESSION_COOKIE, cookie, httponly=True, samesite="lax",
                    secure=config.FRONTEND_URL.startswith("https"), max_age=config.SESSION_MAX_AGE_SECONDS)
    return resp


@router.get("/me")
def get_me(request: Request):
    session = session_store.get_session(request.cookies.get(SESSION_COOKIE))
    if not session:
        raise HTTPException(401, "Not authenticated.")
    u = session["user"]
    return {"login": u.get("login"), "name": u.get("name"), "avatar_url": u.get("avatar_url")}


@router.post("/logout")
def logout(request: Request, response: Response):
    session_store.destroy_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}
