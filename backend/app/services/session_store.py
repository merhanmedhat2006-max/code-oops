"""In-memory sessions (single-instance MVP). The cookie carries `session_id.signature` (HMAC with
SESSION_SECRET), so forged/tampered cookies are rejected before any lookup. Sessions expire."""
import hashlib
import hmac
import secrets
import time
from typing import Dict, Optional

from app import config

_sessions: Dict[str, Dict] = {}


def _sign(value: str) -> str:
    return hmac.new(config.SESSION_SECRET.encode(), value.encode(), hashlib.sha256).hexdigest()[:40]


def sign_value(value: str) -> str:
    return f"{value}.{_sign(value)}"


def unsign_value(signed: Optional[str]) -> Optional[str]:
    if not signed or "." not in signed:
        return None
    value, sig = signed.rsplit(".", 1)
    return value if hmac.compare_digest(sig, _sign(value)) else None


def create_session(access_token: str, user: dict) -> str:
    session_id = secrets.token_urlsafe(32)
    _sessions[session_id] = {"access_token": access_token, "user": user, "created": time.time()}
    return sign_value(session_id)


def get_session(cookie_value: Optional[str]) -> Optional[Dict]:
    session_id = unsign_value(cookie_value)
    if not session_id:
        return None
    s = _sessions.get(session_id)
    if s and time.time() - s["created"] > config.SESSION_MAX_AGE_SECONDS:
        _sessions.pop(session_id, None)
        return None
    return s


def destroy_session(cookie_value: Optional[str]):
    session_id = unsign_value(cookie_value)
    if session_id:
        _sessions.pop(session_id, None)
