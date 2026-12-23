"""LOCAL embeddings only (sentence-transformers). This module never talks to Gemini.

The same model is used for indexing and for query embedding, so vectors are always comparable.
"""
import logging
import threading
from typing import List, Optional, Protocol

from app import config

log = logging.getLogger("codeoops.embeddings")


class EmbeddingError(RuntimeError):
    """The local embedding model could not be loaded or failed while encoding."""


class Embedder(Protocol):
    def encode(self, texts: List[str]) -> List[List[float]]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise EmbeddingError(
                "The 'sentence-transformers' package is not installed. Run: pip install -r requirements.txt"
            ) from e
        try:
            self._model = SentenceTransformer(model_name)
        except Exception as e:  # network failure on first download, corrupt cache, bad name...
            raise EmbeddingError(
                f"Could not load local embedding model '{model_name}': {e}. The model is downloaded from "
                "Hugging Face on first use; make sure this machine can reach huggingface.co once, or "
                "pre-download it (see README)."
            ) from e

    def encode(self, texts: List[str]) -> List[List[float]]:
        try:
            vectors = self._model.encode(
                texts, batch_size=config.EMBED_BATCH_SIZE, normalize_embeddings=True,
                show_progress_bar=False, convert_to_numpy=True,
            )
        except Exception as e:
            raise EmbeddingError(f"Local embedding failed: {e}") from e
        return [v.tolist() for v in vectors]


_lock = threading.Lock()
_embedder: Optional[Embedder] = None
_injected = False


def model_fingerprint() -> str:
    """Identifies model + chunk-text scheme. Part of every chunk hash and of the collection name."""
    return f"{config.LOCAL_EMBED_MODEL}@{config.EMBEDDING_VERSION}"


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        with _lock:
            if _embedder is None:
                log.info("Loading local embedding model %s", config.LOCAL_EMBED_MODEL)
                _embedder = SentenceTransformerEmbedder(config.LOCAL_EMBED_MODEL)
    return _embedder


def set_embedder(embedder: Optional[Embedder]) -> None:
    """Dependency-injection hook (used by tests). Pass None to go back to the real model."""
    global _embedder, _injected
    with _lock:
        _embedder = embedder
        _injected = embedder is not None


def is_ready() -> bool:
    return _embedder is not None


def preload() -> None:
    """Best-effort warm-up so the first analysis does not pay the model-load cost."""
    try:
        get_embedder()
    except EmbeddingError as e:
        log.warning("Embedding model preload failed: %s", e)


def embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    return get_embedder().encode(texts)


def embed_query(text: str) -> List[float]:
    return embed_texts([text])[0]
