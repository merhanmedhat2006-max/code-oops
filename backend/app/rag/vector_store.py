"""Persistent ChromaDB store with INCREMENTAL indexing.

* One collection per (repository, embedding model/version) -- vectors from different models can never
  mix, and changing LOCAL_EMBED_MODEL transparently starts a clean collection.
* sync_chunks(): unchanged chunk (same hash) -> reuse stored embedding; new/changed -> embed locally;
  chunk no longer present -> deleted. Nothing unchanged is ever re-embedded.
"""
import hashlib
import logging
import threading
from typing import Dict, Iterable, List, Optional, Sequence

import chromadb
from chromadb.config import Settings

from app import config
from app.rag import embeddings

log = logging.getLogger("codeoops.vector_store")

_client = None
_client_path: Optional[str] = None
_write_lock = threading.RLock()
LEGACY_PREFIX = "repo_"          # collections written by the old Gemini-embedding version
COLLECTION_PREFIX = "co_"
ADD_BATCH = 200
_META_COMPARE = ("file", "start_line", "end_line", "symbol", "section", "ref", "type", "language")


def _get_client():
    global _client, _client_path
    if _client is None or _client_path != config.CHROMA_PERSIST_DIRECTORY:
        _client = chromadb.PersistentClient(
            path=config.CHROMA_PERSIST_DIRECTORY, settings=Settings(anonymized_telemetry=False))
        _client_path = config.CHROMA_PERSIST_DIRECTORY
    return _client


def reset_client() -> None:
    """Drop the cached client (tests switch directories)."""
    global _client, _client_path
    _client, _client_path = None, None


def _repo_key(repo: str) -> str:
    return hashlib.sha1(repo.lower().encode()).hexdigest()[:16]


def collection_name(repo: str) -> str:
    model = hashlib.sha1(embeddings.model_fingerprint().encode()).hexdigest()[:8]
    return f"{COLLECTION_PREFIX}{_repo_key(repo)}_{model}"  # 3 + 16 + 1 + 8 = 28 chars


def get_collection(repo: str):
    return _get_client().get_or_create_collection(
        name=collection_name(repo),
        metadata={"hnsw:space": "cosine", "repository": repo,
                  "embedding_model": config.LOCAL_EMBED_MODEL, "embedding_version": config.EMBEDDING_VERSION},
    )


def purge_stale_collections(repo: str) -> int:
    """Delete (a) legacy Gemini-embedding collections and (b) collections of this repo built with a
    different embedding model/version. Returns how many were removed."""
    removed = 0
    client = _get_client()
    keep = collection_name(repo)
    prefix = f"{COLLECTION_PREFIX}{_repo_key(repo)}_"
    for col in client.list_collections():
        name = col.name if hasattr(col, "name") else str(col)
        stale = name.startswith(LEGACY_PREFIX) or (name.startswith(prefix) and name != keep)
        if stale:
            try:
                client.delete_collection(name)
                removed += 1
            except Exception as e:  # pragma: no cover
                log.warning("Could not delete stale collection %s: %s", name, e)
    return removed


def _clean_meta(meta: Dict) -> Dict:
    return {k: (v if v is not None else "") for k, v in meta.items() if isinstance(v, (str, int, float, bool)) or v is None}


def _existing(col, scope_types: Sequence[str]) -> Dict[str, Dict]:
    """id -> metadata for every stored chunk of the given types."""
    out: Dict[str, Dict] = {}
    where = {"type": {"$in": list(scope_types)}}
    offset = 0
    while True:
        res = col.get(where=where, include=["metadatas"], limit=2000, offset=offset)
        ids = res.get("ids") or []
        if not ids:
            break
        for i, m in zip(ids, res.get("metadatas") or []):
            out[i] = m or {}
        offset += len(ids)
        if len(ids) < 2000:
            break
    return out


def sync_chunks(repo: str, chunks: List[Dict], scope_types: Sequence[str]) -> Dict:
    """Make the collection's chunks of `scope_types` equal to `chunks`, embedding only what's new."""
    with _write_lock:
        col = get_collection(repo)
        existing = _existing(col, scope_types)
        wanted = {c["id"]: c for c in chunks}

        to_add = [c for cid, c in wanted.items() if cid not in existing]
        to_delete = [cid for cid in existing if cid not in wanted]
        to_update = [
            c for cid, c in wanted.items()
            if cid in existing and any(existing[cid].get(k) != c["metadata"].get(k) for k in _META_COMPARE)
        ]

        # Embed FIRST: if the local model fails we have not modified the index at all.
        new_vectors: List[List[float]] = []
        if to_add:
            new_vectors = embeddings.embed_texts([c["embed_text"] for c in to_add])

        for i in range(0, len(to_add), ADD_BATCH):
            batch = to_add[i:i + ADD_BATCH]
            col.add(ids=[c["id"] for c in batch], documents=[c["text"] for c in batch],
                    embeddings=new_vectors[i:i + ADD_BATCH], metadatas=[_clean_meta(c["metadata"]) for c in batch])
        for i in range(0, len(to_update), ADD_BATCH):
            batch = to_update[i:i + ADD_BATCH]
            col.update(ids=[c["id"] for c in batch], metadatas=[_clean_meta(c["metadata"]) for c in batch])
        for i in range(0, len(to_delete), ADD_BATCH):
            col.delete(ids=to_delete[i:i + ADD_BATCH])

        return {
            "embedded": len(to_add),                         # new/changed -> embedded locally
            "reused": len(wanted) - len(to_add),             # unchanged -> existing embedding reused
            "deleted": len(to_delete),                       # no longer in repo -> removed
            "metadata_updated": len(to_update),
            "total": len(wanted),
        }


def query(repo: str, query_embedding: List[float], n_results: int,
          types: Optional[Iterable[str]] = None) -> List[Dict]:
    col = get_collection(repo)
    if col.count() == 0:
        return []
    clauses: List[Dict] = [{"repository": repo}]
    if types:
        clauses.append({"type": {"$in": list(types)}})
    where = clauses[0] if len(clauses) == 1 else {"$and": clauses}
    res = col.query(query_embeddings=[query_embedding], n_results=max(1, n_results), where=where,
                    include=["documents", "metadatas", "distances"])
    out = []
    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    for cid, doc, meta, dist in zip(ids, docs, metas, dists):
        out.append({"id": cid, "text": doc, "metadata": meta, "similarity": round(1.0 - float(dist), 4)})
    return out


def count(repo: str) -> int:
    return get_collection(repo).count()


def get_by_ids(repo: str, ids: List[str]) -> List[Dict]:
    col = get_collection(repo)
    res = col.get(ids=ids, include=["documents", "metadatas"])
    return [{"id": i, "text": d, "metadata": m} for i, d, m in zip(res["ids"], res["documents"], res["metadatas"])]
