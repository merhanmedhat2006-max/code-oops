"""Central configuration. All secrets stay server-side (never sent to the frontend)."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
load_dotenv(BASE_DIR / ".env")  # always backend/.env, regardless of the current working directory


def _path(value: str) -> str:
    """Resolve relative paths against backend/ so the app behaves the same from any cwd."""
    p = Path(value)
    return str(p if p.is_absolute() else (BASE_DIR / p).resolve())


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# --- GitHub OAuth -----------------------------------------------------------------------------
GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET", "")
GITHUB_REDIRECT_URI = os.getenv("GITHUB_REDIRECT_URI", "http://localhost:8000/api/auth/github/callback")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

# --- Gemini (generation ONLY: consistency analysis, chat, history reasoning) -------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# NOTE: `gemini-1.5-flash` was shut down by Google (Sept 2025) and returns 404. The `-latest` alias
# keeps working as models are retired; set GEMINI_MODEL to pin a specific model.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
GEMINI_MAX_RETRIES = _int("GEMINI_MAX_RETRIES", 3)          # retries on 429 / 5xx / network errors
GEMINI_BACKOFF_BASE_SECONDS = _float("GEMINI_BACKOFF_BASE_SECONDS", 2.0)
GEMINI_BACKOFF_MAX_SECONDS = _float("GEMINI_BACKOFF_MAX_SECONDS", 30.0)
GEMINI_TIMEOUT_SECONDS = _int("GEMINI_TIMEOUT_SECONDS", 90)
# Hard cap on Gemini calls for ONE repository analysis: 1 request + 1 retry (only if the reply is unusable).
# Analysis calls are made with a single HTTP attempt, so 429/5xx are never retried.
GEMINI_MAX_CALLS_PER_ANALYSIS = _int("GEMINI_MAX_CALLS_PER_ANALYSIS", 2)

# Output limit for the analysis call. Thinking models spend part of this on internal reasoning, so keep headroom.
GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS = _int("GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS", 16384)  # a limit, not billed unless used
# Optional: cap/disable internal "thinking" (0 = off). Needs a newer google-genai than the pinned 1.2.0 (ignored with a
# warning otherwise). Unset = model default.
_tb = os.getenv("GEMINI_THINKING_BUDGET", "").strip()
GEMINI_THINKING_BUDGET = int(_tb) if _tb.lstrip("-").isdigit() else None

# --- Local embeddings (the ONLY embedding path; Gemini is never used for embeddings) ------------
LOCAL_EMBED_MODEL = os.getenv("LOCAL_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
# Bump when the text that gets embedded (or the chunking scheme) changes, to force a clean re-index.
EMBEDDING_VERSION = "v2"
EMBED_BATCH_SIZE = _int("EMBED_BATCH_SIZE", 32)
EMBED_PRELOAD = os.getenv("EMBED_PRELOAD", "1") != "0"

# --- ChromaDB / caches ---------------------------------------------------------------------------
CHROMA_PERSIST_DIRECTORY = _path(os.getenv("CHROMA_PERSIST_DIRECTORY", "./data/chroma"))
CACHE_DIRECTORY = _path(os.getenv("CACHE_DIRECTORY", "./data/cache"))

# --- Sessions ---------------------------------------------------------------------------------------
SESSION_SECRET_IS_DEFAULT = not os.getenv("SESSION_SECRET") or os.getenv("SESSION_SECRET") in (
    "change-me-in-production", "dev-insecure-secret-change-me",
)
# If unset we use a random per-process secret (sessions are in-memory anyway), never a known constant.
SESSION_SECRET = os.getenv("SESSION_SECRET") if not SESSION_SECRET_IS_DEFAULT else secrets.token_urlsafe(48)
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7

DEMO_MODE_AVAILABLE = True  # the demo dataset is static and fully independent of every key

HAS_GITHUB_CREDS = bool(GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET)
HAS_GEMINI_CREDS = bool(GEMINI_API_KEY)

# --- Ingestion limits (keep repositories small enough to index cheaply and quickly) ---------------
MAX_FILES_TO_FETCH = _int("MAX_FILES_TO_FETCH", 150)
MAX_FILE_SIZE_BYTES = _int("MAX_FILE_SIZE_BYTES", 60_000)
MAX_TOTAL_BYTES = _int("MAX_TOTAL_BYTES", 1_500_000)
MAX_CHUNKS = _int("MAX_CHUNKS", 1500)
GITHUB_FETCH_CONCURRENCY = _int("GITHUB_FETCH_CONCURRENCY", 8)
MAX_COMMITS = 40
MAX_COMMIT_DETAILS = 15   # commits for which the changed-file list is fetched
MAX_ISSUES = 25
MAX_PULLS = 25

# --- Chunking (all-MiniLM-L6-v2 only reads ~256 word-pieces, so keep chunks ~1KB) ------------------
TARGET_CHUNK_CHARS = 1100
MAX_CHUNK_CHARS = 1600
MIN_CHUNK_CHARS = 250

# --- Retrieval / Gemini context budgets -------------------------------------------------------------
# Similarity = 1 - cosine distance. Chunks below this are treated as "not evidence".
RETRIEVAL_MIN_SIMILARITY = _float("RETRIEVAL_MIN_SIMILARITY", 0.20)
CHAT_TOP_K = _int("CHAT_TOP_K", 6)
CHAT_HISTORY_TOP_K = 4
CHAT_MAX_CONTEXT_CHARS = _int("CHAT_MAX_CONTEXT_CHARS", 9000)
CHAT_MAX_CHUNK_CHARS = 1500
CHAT_HISTORY_MESSAGES = 4          # prior messages (not whole conversation) sent for follow-ups
CHAT_HISTORY_MESSAGE_CHARS = 300
CHAT_MAX_QUESTION_CHARS = 800
ANALYSIS_MAX_DOC_CHUNKS = 5
ANALYSIS_MAX_CODE_CHUNKS = 6
ANALYSIS_MAX_CONTEXT_CHARS = _int("ANALYSIS_MAX_CONTEXT_CHARS", 9000)
ANALYSIS_MAX_CHUNK_CHARS = 1000
MIN_FINDING_CONFIDENCE = 0.5

IGNORED_DIR_PARTS = {
    ".git", "node_modules", "dist", "build", "out", "__pycache__", ".next", ".nuxt", ".venv", "venv", "env",
    "vendor", "target", ".idea", ".vscode", "coverage", ".tox", ".mypy_cache", ".pytest_cache", ".gradle",
    "bower_components", "site-packages", "__snapshots__", ".cache", ".turbo", "storybook-static",
}
IGNORED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp", ".pdf", ".woff", ".woff2", ".ttf",
    ".eot", ".otf", ".zip", ".tar", ".gz", ".tgz", ".7z", ".rar", ".lock", ".map", ".mp4", ".mov", ".mp3",
    ".wav", ".exe", ".dll", ".so", ".dylib", ".bin", ".pyc", ".class", ".jar", ".o", ".a", ".wasm",
    ".sqlite", ".db", ".parquet", ".csv", ".ipynb",
}
# Generated / vendored artifacts that are noise for documentation-vs-code analysis.
IGNORED_FILENAME_SUFFIXES = (".min.js", ".min.css", ".bundle.js", ".d.ts", "_pb2.py", "_pb2_grpc.py", ".pb.go", ".generated.ts")
IGNORED_FILENAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "pipfile.lock", "composer.lock", "cargo.lock", "npm-shrinkwrap.json"}

SOURCE_EXTENSIONS = {".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
                     ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript"}
DOC_EXTENSIONS = {".md", ".mdx", ".rst", ".txt"}
DOC_TEXT_DIRS = ("docs/", "doc/", "documentation/")
CONFIG_FILENAMES = {"package.json", "requirements.txt", "pyproject.toml", "pipfile", "setup.py", "setup.cfg",
                    "docker-compose.yml", "docker-compose.yaml", "dockerfile", ".env.example", ".env.sample",
                    "env.example", "tsconfig.json", "vite.config.ts", "vite.config.js", "makefile"}
