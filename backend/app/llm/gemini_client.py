"""The only module that talks to Gemini. Generation only -- there is no embedding code here.

Responsibilities: retries with exponential backoff for 429/5xx, clear typed errors (so the API never
crashes on quota problems), JSON parsing with a single bounded repair attempt, and a per-analysis
call budget.
"""
import json
import logging
import random
import re
import time
from typing import Any, Optional

from app import config

log = logging.getLogger("codeoops.gemini")


class GeminiError(Exception):
    http_status = 502


class GeminiNotConfiguredError(GeminiError):
    http_status = 503


class GeminiQuotaError(GeminiError):
    http_status = 429


class GeminiUnavailableError(GeminiError):
    http_status = 503


class GeminiModelError(GeminiError):
    http_status = 502


class GeminiResponseError(GeminiError):
    http_status = 502


class GeminiBudgetExceeded(GeminiError):
    http_status = 429


class CallBudget:
    """Caps how many Gemini calls a single analysis (or chat turn) may make."""

    def __init__(self, max_calls: int):
        self.max_calls = max_calls
        self.used = 0

    @property
    def remaining(self) -> int:
        return self.max_calls - self.used

    def consume(self) -> None:
        if self.used >= self.max_calls:
            raise GeminiBudgetExceeded(f"Gemini call budget exhausted ({self.max_calls} calls for this operation).")
        self.used += 1


_client: Any = None
_sleep = time.sleep  # patched in tests so backoff does not actually wait


def set_client(client: Any) -> None:
    """Dependency-injection hook (tests)."""
    global _client
    _client = client


def _get_client():
    global _client
    if _client is None:
        if not config.HAS_GEMINI_CREDS:
            raise GeminiNotConfiguredError("GEMINI_API_KEY is not configured on the server.")
        from google import genai
        from google.genai import types
        _client = genai.Client(
            api_key=config.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=config.GEMINI_TIMEOUT_SECONDS * 1000),
        )
    return _client


def _status_code(exc: Exception) -> Optional[int]:
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def _is_transient(exc: Exception) -> bool:
    code = _status_code(exc)
    if code is not None:
        return code == 429 or code >= 500
    name = type(exc).__name__.lower()
    return any(s in name for s in ("timeout", "connect", "network", "remoteprotocol", "readerror"))


def _backoff(attempt: int) -> float:
    delay = min(config.GEMINI_BACKOFF_MAX_SECONDS, config.GEMINI_BACKOFF_BASE_SECONDS * (2 ** attempt))
    return delay + random.uniform(0, delay * 0.25)


def _translate(exc: Exception) -> GeminiError:
    code = _status_code(exc)
    msg = str(getattr(exc, "message", None) or exc)[:300]
    if code == 429:
        return GeminiQuotaError(
            "Gemini quota or rate limit exceeded (HTTP 429). Wait a while or check your plan/quota at "
            f"https://aistudio.google.com. Indexing is unaffected. Details: {msg}")
    if code == 404:
        return GeminiModelError(
            f"Gemini model '{config.GEMINI_MODEL}' was not found (HTTP 404). It may have been retired -- set "
            "GEMINI_MODEL in backend/.env to a currently available model (e.g. gemini-flash-latest).")
    if code in (400, 401, 403):
        return GeminiError(f"Gemini rejected the request (HTTP {code}); check GEMINI_API_KEY and GEMINI_MODEL. Details: {msg}")
    if code is not None and code >= 500:
        return GeminiUnavailableError(f"Gemini is temporarily unavailable (HTTP {code}). Try again shortly.")
    return GeminiUnavailableError(f"Could not reach Gemini: {msg}")


_warned_thinking = False


def thinking_supported() -> bool:
    """Older google-genai releases (e.g. the pinned 1.2.0) cannot control thinking; newer ones can."""
    from google.genai import types
    thinking = getattr(types, "ThinkingConfig", None)
    return "thinking_budget" in getattr(thinking, "model_fields", {})


def max_tokens_hint() -> str:
    if thinking_supported():
        return " Set GEMINI_THINKING_BUDGET=0 in backend/.env to stop the model spending its output limit on thinking."
    return (" The model likely spent its output limit on internal thinking: raise GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS in "
            "backend/.env (or upgrade google-genai to use GEMINI_THINKING_BUDGET).")


def _finish_reason(resp) -> Optional[str]:
    try:
        cands = getattr(resp, "candidates", None) or []
        fr = getattr(cands[0], "finish_reason", None) if cands else None
        return getattr(fr, "name", None) or (str(fr) if fr else None)
    except Exception:  # noqa: BLE001 - diagnostics must never break a call
        return None


def _response_text(resp) -> str:
    try:
        return getattr(resp, "text", None) or ""
    except Exception:  # SDK raises when there are no candidates (e.g. blocked)
        return ""


def _call(prompt: str, system_instruction: Optional[str], json_mode: bool, budget: Optional[CallBudget],
          max_output_tokens: int, response_schema: Any = None, max_attempts: Optional[int] = None,
          thinking_budget: Optional[int] = None):
    """One logical Gemini call. Returns (text, finish_reason).
    max_attempts: total HTTP attempts (None = 1 + GEMINI_MAX_RETRIES). 1 means NEVER retry (used for the analysis,
    so every HTTP request is counted against the per-analysis budget and 429s are not hammered)."""
    client = _get_client()
    if budget is not None:
        budget.consume()

    from google.genai import types
    kwargs: dict = {}
    if response_schema is not None:
        kwargs["response_schema"] = response_schema
    global _warned_thinking
    if thinking_budget is not None:
        if thinking_supported():
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
        elif not _warned_thinking:
            _warned_thinking = True
            log.warning("GEMINI_THINKING_BUDGET is set but the installed google-genai is too old to support it; ignoring.")
    cfg = types.GenerateContentConfig(
        system_instruction=system_instruction, temperature=0.0, max_output_tokens=max_output_tokens,
        response_mime_type="application/json" if (json_mode or response_schema is not None) else None, **kwargs,
    )

    attempts = max_attempts if max_attempts is not None else config.GEMINI_MAX_RETRIES + 1
    last: Optional[Exception] = None
    for attempt in range(attempts):
        try:
            resp = client.models.generate_content(model=config.GEMINI_MODEL, contents=prompt, config=cfg)
            text, finish = _response_text(resp), _finish_reason(resp)
            if not text.strip():
                hint = max_tokens_hint() if finish == "MAX_TOKENS" else ""
                raise GeminiResponseError(f"Gemini returned an empty or blocked response (finish_reason={finish}).{hint}")
            return text, finish
        except GeminiError:
            raise
        except Exception as exc:  # SDK APIError / network errors
            last = exc
            if _is_transient(exc) and attempt < attempts - 1:
                delay = _backoff(attempt)
                log.warning("Gemini transient error (%s); retry %d/%d in %.1fs", _status_code(exc) or type(exc).__name__,
                            attempt + 1, attempts - 1, delay)
                _sleep(delay)
                continue
            raise _translate(exc) from exc
    raise _translate(last or RuntimeError("unknown"))  # pragma: no cover


def generate(prompt: str, system_instruction: Optional[str] = None, json_mode: bool = False,
             budget: Optional[CallBudget] = None, max_output_tokens: int = 4096) -> str:
    """One logical Gemini call (with internal retries). Returns the response text."""
    return _call(prompt, system_instruction, json_mode, budget, max_output_tokens)[0]


def generate_structured(prompt: str, system_instruction: Optional[str], response_schema: Any,
                        budget: Optional[CallBudget] = None, max_output_tokens: int = 8192,
                        max_attempts: Optional[int] = 1, thinking_budget: Optional[int] = None):
    """Structured-output call (response_schema enforced by Gemini). Returns (text, finish_reason).
    Defaults to a single HTTP attempt: no retries on 429/5xx."""
    return _call(prompt, system_instruction, True, budget, max_output_tokens, response_schema=response_schema,
                 max_attempts=max_attempts, thinking_budget=thinking_budget)


def extract_json(raw: str) -> Optional[Any]:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        return json.loads(raw)
    except ValueError:
        m = re.search(r"\{.*\}|\[.*\]", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return None
    return None


def generate_json(prompt: str, system_instruction: Optional[str] = None, budget: Optional[CallBudget] = None,
                  max_output_tokens: int = 4096, max_attempts: Optional[int] = None) -> Any:
    """Generate and parse JSON. On malformed output makes at most ONE repair call (if budget allows)."""
    raw = _call(prompt, system_instruction, True, budget, max_output_tokens, max_attempts=max_attempts)[0]
    parsed = extract_json(raw)
    if parsed is not None:
        return parsed
    if budget is not None and budget.remaining <= 0:
        raise GeminiResponseError("Gemini returned malformed JSON and no call budget is left to retry.")
    repair = (prompt + "\n\nYour previous reply was not valid JSON. Reply with ONLY the JSON object, no markdown, no commentary.")
    raw2 = _call(repair, system_instruction, True, budget, max_output_tokens, max_attempts=max_attempts)[0]
    parsed2 = extract_json(raw2)
    if parsed2 is None:
        raise GeminiResponseError("Gemini returned malformed JSON twice.")
    return parsed2
