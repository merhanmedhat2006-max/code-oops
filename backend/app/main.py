import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.api import analysis, auth, chat, demo, repositories
from app.llm.gemini_client import GeminiError
from app.rag import embeddings
from app.rag.embeddings import EmbeddingError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("codeoops")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.SESSION_SECRET_IS_DEFAULT:
        log.warning("SESSION_SECRET is not set: using a random per-process secret (all sessions reset on restart).")
    log.info("Embeddings: LOCAL %s | Gemini model (generation only): %s | Gemini key: %s",
             config.LOCAL_EMBED_MODEL, config.GEMINI_MODEL, "set" if config.HAS_GEMINI_CREDS else "NOT set")
    if config.EMBED_PRELOAD:   # warm the local model in the background so the first analysis is not slow
        threading.Thread(target=embeddings.preload, daemon=True).start()
    yield


app = FastAPI(title="Code Oops API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[config.FRONTEND_URL], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(GeminiError)
async def gemini_error_handler(request: Request, exc: GeminiError):
    return JSONResponse(status_code=exc.http_status, content={"detail": str(exc)})


@app.exception_handler(EmbeddingError)
async def embedding_error_handler(request: Request, exc: EmbeddingError):
    return JSONResponse(status_code=503, content={"detail": f"Local embedding error: {exc}"})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Unexpected server error: {type(exc).__name__}"})


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "github_configured": config.HAS_GITHUB_CREDS,
        "gemini_configured": config.HAS_GEMINI_CREDS,
        "demo_available": config.DEMO_MODE_AVAILABLE,
        "embedding_model": config.LOCAL_EMBED_MODEL,
        "embedding_model_loaded": embeddings.is_ready(),
        "gemini_model": config.GEMINI_MODEL,
    }


app.include_router(auth.router)
app.include_router(repositories.router)
app.include_router(analysis.router)
app.include_router(chat.router)
app.include_router(demo.router)
