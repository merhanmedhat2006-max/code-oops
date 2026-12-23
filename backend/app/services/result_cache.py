"""Tiny on-disk cache so unchanged inputs never trigger a repeat Gemini call.
Key = sha256(model + prompt version + system + prompt); the prompt embeds the retrieved context, so any
change in the underlying repository content naturally produces a new key."""
import hashlib
import json
import logging
import os
import tempfile
from typing import Any, Optional

from app import config

log = logging.getLogger("codeoops.cache")


def make_key(kind: str, *parts: str) -> str:
    h = hashlib.sha256()
    for p in (kind, config.GEMINI_MODEL, *parts):
        h.update(p.encode("utf-8", errors="replace"))
        h.update(b"\0")
    return h.hexdigest()


def _path(key: str) -> str:
    return os.path.join(config.CACHE_DIRECTORY, f"{key}.json")


def get(key: str) -> Optional[Any]:
    try:
        with open(_path(key), "r", encoding="utf-8") as f:
            return json.load(f)["value"]
    except (OSError, ValueError, KeyError):
        return None


def put(key: str, value: Any) -> None:
    try:
        os.makedirs(config.CACHE_DIRECTORY, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=config.CACHE_DIRECTORY, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"value": value}, f)
        os.replace(tmp, _path(key))
    except OSError as e:  # cache is best-effort
        log.warning("Could not write cache entry: %s", e)
