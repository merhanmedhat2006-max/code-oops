"""DEMO chat. Fully self-contained: static canned answers about the bundled demo repository, no Gemini, no
ChromaDB, no keys. It reuses the same scope gate as real chat so the demo behaves like the product."""
import re
from typing import List, Tuple

from app.demo.data import DEMO_FILES_BY_NAME
from app.models.findings import ChatResponse, ChatSource
from app.rag import grounding
from app.services import intent

_VOCAB = intent.vocabulary_from(DEMO_FILES_BY_NAME, ["login", "register", "payment", "refund", "stripe", "authentication", "otp"])


def _src(file: str, typ: str, snippet: str = None, lines: Tuple[int, int] = (None, None)) -> ChatSource:
    return ChatSource(file=file, type=typ, start_line=lines[0], end_line=lines[1], snippet=snippet)


def _r(status: str, answer: str, sources: List[ChatSource] = None) -> ChatResponse:
    return ChatResponse(answer=answer, sources=sources or [], status=status, gemini_used=False, demo=True)


def answer(question: str) -> ChatResponse:
    q = (question or "").strip().lower()
    verdict = intent.classify(question, _VOCAB)
    if verdict == "out_of_scope":
        return _r("out_of_scope", grounding.OUT_OF_SCOPE_MESSAGE)

    why = intent.is_why_question(question)
    if re.search(r"\botp\b|one[- ]time", q):
        if why:
            return _r("answered", "PR #42 added OTP as part of the authentication security update (it is linked to issue #38).",
                      [_src("PR #42", "pull_request"), _src("Issue #38", "issue")])
        return _r("answered", "The login endpoint requires an `otp` field in addition to email and password.",
                  [_src("src/auth/login.py", "source_code", 'def login(email: str, password: str, otp: str):', (20, 27))])
    if re.search(r"stripe", q) and (why or re.search(r"upgrad|version|5\.4|7\.9|bump", q)):
        return _r("history_unavailable", grounding.NO_HISTORY_REASON, [_src("PR #51", "pull_request")])
    if why and re.search(r"refund", q):
        return _r("answered", "PR #55 closed issue #53, a customer support request to support partial refunds.",
                  [_src("PR #55", "pull_request"), _src("Issue #53", "issue")])
    if re.search(r"payment|stripe|refund|charge", q):
        return _r("answered", "Payment processing lives in src/payments/payment.py, which calls src/payments/stripe_service.py for the Stripe API calls, including charges and refunds.",
                  [_src("src/payments/payment.py", "source_code"), _src("src/payments/stripe_service.py", "source_code")])
    if re.search(r"\bauth\w*|login|register|session|password", q):
        return _r("answered", "Authentication is handled by src/auth/login.py and src/auth/auth_service.py; login requires an OTP code.",
                  [_src("src/auth/login.py", "source_code"), _src("src/auth/auth_service.py", "source_code"), _src("docs/authentication.md", "documentation")])
    if re.search(r"database|\bdb\b|storage|persist", q):
        return _r("insufficient_evidence", grounding.INSUFFICIENT_EVIDENCE)
    if re.search(r"depend|requirement|install", q):
        return _r("answered", "Dependencies are listed in requirements.txt (it pins stripe==7.9.0).", [_src("requirements.txt", "configuration")])
    return _r("insufficient_evidence", grounding.INSUFFICIENT_EVIDENCE)
