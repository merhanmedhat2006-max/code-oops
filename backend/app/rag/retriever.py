"""Retrieval: LOCAL query embeddings -> ChromaDB (filtered by repository) -> relevance threshold -> budget.
No Gemini involved."""
from typing import Dict, Iterable, List, Optional

from app import config
from app.rag import embeddings, vector_store

HISTORY_TYPES = ("commit", "pull_request", "issue")

# Topics that tend to drift between docs and code. Retrieval for them is LOCAL (free); the matches are
# merged into ONE bounded context that is sent to Gemini in a single call.
ANALYSIS_TOPICS = [
    "API endpoints, routes and required request parameters",
    "authentication, login and authorization flow",
    "environment variables and configuration settings",
    "installation, setup and run instructions",
    "database, storage and data models",
    "public functions, return values and response format",
    "dependencies and versions",
]


def retrieve(repo: str, query_text: str, k: int, types: Optional[Iterable[str]] = None,
             min_similarity: Optional[float] = None) -> List[Dict]:
    """Top-k chunks of this repository above the similarity threshold, best first."""
    threshold = config.RETRIEVAL_MIN_SIMILARITY if min_similarity is None else min_similarity
    vec = embeddings.embed_query(query_text)
    hits = vector_store.query(repo, vec, n_results=k, types=types)
    return sorted((h for h in hits if h["similarity"] >= threshold), key=lambda h: -h["similarity"])


def budget_hits(hits: List[Dict], max_chunks: int, max_chars: int, per_chunk_chars: int) -> List[Dict]:
    """Keep best hits while respecting a chunk-count and total-character budget (texts are trimmed)."""
    out, used = [], 0
    for h in sorted(hits, key=lambda h: -h["similarity"]):
        if len(out) >= max_chunks:
            break
        text = h["text"][:per_chunk_chars]
        if used + len(text) > max_chars and out:
            continue
        out.append({**h, "text": text})
        used += len(text)
    return out


def retrieve_for_analysis(repo: str) -> Dict[str, List[Dict]]:
    """Merge per-topic local retrievals into deduplicated, budgeted doc/code sets."""
    vecs = embeddings.embed_texts(ANALYSIS_TOPICS)  # one local batch for all topics
    docs: Dict[str, Dict] = {}
    code: Dict[str, Dict] = {}
    for vec in vecs:
        for h in vector_store.query(repo, vec, n_results=4, types=["documentation"]):
            if h["similarity"] >= config.RETRIEVAL_MIN_SIMILARITY:
                if h["id"] not in docs or h["similarity"] > docs[h["id"]]["similarity"]:
                    docs[h["id"]] = h
        for h in vector_store.query(repo, vec, n_results=4, types=["source_code", "configuration"]):
            if h["similarity"] >= config.RETRIEVAL_MIN_SIMILARITY:
                if h["id"] not in code or h["similarity"] > code[h["id"]]["similarity"]:
                    code[h["id"]] = h
    half = config.ANALYSIS_MAX_CONTEXT_CHARS // 2
    return {
        "documentation": budget_hits(list(docs.values()), config.ANALYSIS_MAX_DOC_CHUNKS, half, config.ANALYSIS_MAX_CHUNK_CHARS),
        "code": budget_hits(list(code.values()), config.ANALYSIS_MAX_CODE_CHUNKS, half, config.ANALYSIS_MAX_CHUNK_CHARS),
    }
