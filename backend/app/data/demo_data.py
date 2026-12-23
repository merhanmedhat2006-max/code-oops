DEMO_REPO_FULL_NAME = "demo/payment-api"

DEMO_REPOSITORY = {
    "name": "payment-api",
    "owner": "demo",
    "full_name": DEMO_REPO_FULL_NAME,
    "description": "Demo repository bundled with Code Oops to showcase analysis without API keys.",
    "language": "Python",
    "private": False,
    "updated_at": "2026-08-01T12:00:00Z",
    "default_branch": "main",
}

DEMO_FINDINGS = [
    {
        "title": "Login endpoint requires OTP not mentioned in docs",
        "type": "missing_parameter",
        "severity": "High",
        "confidence": 0.94,
        "explanation": "README documents POST /login as requiring only email and password, but the current implementation also requires an otp field, so following the documented request will fail.",
        "documentation_evidence": {"file": "README.md", "start_line": 40, "end_line": 48, "snippet": "POST /login\n\nRequired:\nemail\npassword", "section": "Authentication"},
        "code_evidence": {"file": "src/auth/login.py", "start_line": 20, "end_line": 27, "snippet": "@app.post(\"/login\")\ndef login(email: str, password: str, otp: str):", "section": None},
        "suggested_update": "POST /login\n\nRequired:\nemail\npassword\notp",
    },
    {
        "title": "Stripe API version mismatch",
        "type": "dependency_mismatch",
        "severity": "Medium",
        "confidence": 0.81,
        "explanation": "docs/api.md references stripe==5.4.0, but requirements.txt pins stripe==7.9.0, and payment_service.py uses fields only present in v7, so the documented version would break the current integration.",
        "documentation_evidence": {"file": "docs/api.md", "start_line": 12, "end_line": 15, "snippet": "Dependencies:\nstripe==5.4.0", "section": "Dependencies"},
        "code_evidence": {"file": "requirements.txt", "start_line": 3, "end_line": 3, "snippet": "stripe==7.9.0", "section": None},
        "suggested_update": "Dependencies:\nstripe==7.9.0",
    },
    {
        "title": "Refund endpoint undocumented",
        "type": "missing_endpoint",
        "severity": "Medium",
        "confidence": 0.88,
        "explanation": "src/payments/payment.py implements POST /payments/refund, but no documentation file mentions this endpoint.",
        "documentation_evidence": None,
        "code_evidence": {"file": "src/payments/payment.py", "start_line": 55, "end_line": 63, "snippet": "@app.post(\"/payments/refund\")\ndef refund(payment_id: str, amount: float | None = None):", "section": None},
        "suggested_update": "Add a section documenting POST /payments/refund, including payment_id (required) and amount (optional, defaults to full refund).",
    },
    {
        "title": "Config example missing STRIPE_WEBHOOK_SECRET",
        "type": "missing_configuration",
        "severity": "Low",
        "confidence": 0.72,
        "explanation": "stripe_service.py reads STRIPE_WEBHOOK_SECRET from the environment, but .env.example only lists STRIPE_SECRET_KEY.",
        "documentation_evidence": {"file": ".env.example", "start_line": 1, "end_line": 2, "snippet": "STRIPE_SECRET_KEY=", "section": None},
        "code_evidence": {"file": "src/payments/stripe_service.py", "start_line": 8, "end_line": 8, "snippet": "webhook_secret = os.environ[\"STRIPE_WEBHOOK_SECRET\"]", "section": None},
        "suggested_update": "STRIPE_SECRET_KEY=\nSTRIPE_WEBHOOK_SECRET=",
    },
    {
        "title": "Register response shape outdated in docs",
        "type": "wrong_return_value",
        "severity": "Low",
        "confidence": 0.65,
        "explanation": "Documentation shows /register returning only {\"id\": ...}, but register.py now also returns a created_at timestamp. This is a possible mismatch; the docs example may simply be abbreviated.",
        "documentation_evidence": {"file": "docs/authentication.md", "start_line": 30, "end_line": 33, "snippet": "Response:\n{\"id\": \"usr_123\"}", "section": "Register"},
        "code_evidence": {"file": "src/auth/register.py", "start_line": 41, "end_line": 44, "snippet": "return {\"id\": user.id, \"created_at\": user.created_at}", "section": None},
        "suggested_update": "Response:\n{\"id\": \"usr_123\", \"created_at\": \"2026-01-01T00:00:00Z\"}",
    },
]

DEMO_HISTORY = [
    {
        "title": "Authentication",
        "what_changed": "OTP requirement added to the login flow.",
        "when": "2026-06-14",
        "commit_sha": "abc123",
        "related_pr": "#42",
        "related_issue": "#38",
        "why": "PR #42 added OTP as part of the authentication security update.",
        "files_changed": ["src/auth/login.py", "README.md"],
    },
    {
        "title": "Payments",
        "what_changed": "Stripe SDK upgraded from 5.4.0 to 7.9.0.",
        "when": "2026-07-02",
        "commit_sha": "def456",
        "related_pr": "#51",
        "related_issue": None,
        "why": "Reason could not be determined from repository history.",
        "files_changed": ["requirements.txt", "src/payments/stripe_service.py"],
    },
    {
        "title": "Payments",
        "what_changed": "Refund endpoint added.",
        "when": "2026-07-20",
        "commit_sha": "ghi789",
        "related_pr": "#55",
        "related_issue": "#53",
        "why": "PR #55 closed issue #53, a customer support request to support partial refunds.",
        "files_changed": ["src/payments/payment.py"],
    },
]

DEMO_PROJECT_MAP = {
    "src/": {
        "auth/": ["login.py", "register.py", "auth_service.py"],
        "payments/": ["payment.py", "stripe_service.py"],
    },
    "docs/": ["api.md", "authentication.md"],
    "README.md": None,
}

DEMO_CHAT_ANSWERS = {
    "default": {
        "answer": "Authentication is mainly handled by src/auth/login.py and src/auth/auth_service.py. The repository uses JWT for session tokens and requires an OTP code at login.",
        "sources": [
            {"file": "src/auth/login.py", "type": "source_code"},
            {"file": "src/auth/auth_service.py", "type": "source_code"},
            {"file": "README.md", "type": "documentation"},
        ],
    },
    "payment": {
        "answer": "Payment processing lives in src/payments/payment.py, which calls into src/payments/stripe_service.py for the actual Stripe API calls, including charges and refunds.",
        "sources": [
            {"file": "src/payments/payment.py", "type": "source_code"},
            {"file": "src/payments/stripe_service.py", "type": "source_code"},
        ],
    },
    "database": {
        "answer": "Based on the repository's dependencies and configuration, this project does not appear to use a dedicated database in the demo dataset; user and payment records are represented as in-memory models for demonstration purposes.",
        "sources": [{"file": "requirements.txt", "type": "configuration"}],
    },
}
