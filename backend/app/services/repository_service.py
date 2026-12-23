import asyncio
import logging
from typing import Callable, Dict, List, Optional

from app import config
from app.rag import chunking, ingestion, vector_store
from app.services import intent
from app.services.github_service import GitHubService

log = logging.getLogger("codeoops.repository")


class NothingToIndexError(RuntimeError):
    pass


def _sum(*stats: Dict) -> Dict:
    keys = ("embedded", "reused", "deleted", "metadata_updated", "total")
    return {k: sum(s.get(k, 0) for s in stats) for k in keys}


async def ingest_and_index(gh: GitHubService, owner: str, repo: str, branch: str,
                           progress_cb: Optional[Callable[[str], None]] = None) -> Dict:
    """tree -> filter -> fetch -> chunk -> (incremental) LOCAL embeddings -> ChromaDB. No Gemini here."""
    full = f"{owner}/{repo}"
    report = progress_cb or (lambda s: None)
    warnings: List[str] = []

    selection = await ingestion.select_files(gh, owner, repo, branch)
    fetched = await ingestion.fetch_file_contents(gh, owner, repo, selection["files"])
    r = selection["report"]
    report("reading_files")
    if r["tree_truncated"]:
        warnings.append("GitHub truncated this repository's file tree (very large repository); only part of it could be listed.")
    if r["skipped_over_limit"]:
        warnings.append(f"Large repository: indexed the {r['selected_files']} highest-priority files "
                        f"(README/docs/config/API code first); {r['skipped_over_limit']} lower-priority files were skipped.")
    if r["skipped_too_large"]:
        warnings.append(f"{r['skipped_too_large']} files larger than {config.MAX_FILE_SIZE_BYTES // 1000} KB were skipped.")

    if not fetched:
        raise NothingToIndexError(
            "No supported files were found. Code Oops indexes README/Markdown docs, Python/JavaScript/TypeScript "
            "source and common config files (package.json, requirements.txt, .env.example, ...).")
    doc_files = [f["path"] for f in fetched if f["kind"] == "documentation"]
    report("detecting_documentation")

    # chunking is CPU-only but cheap; files are already priority-ordered so the cap drops the least important
    by_type: Dict[str, List[Dict]] = {"source_code": [], "documentation": [], "configuration": []}
    for f in fetched:
        by_type[f["kind"]].extend(chunking.chunk_file(full, f["path"], f["content"], f["kind"]))
    total = sum(len(v) for v in by_type.values())
    if total > config.MAX_CHUNKS:
        budget = config.MAX_CHUNKS
        for kind in ("documentation", "configuration", "source_code"):   # keep docs/config first
            by_type[kind] = by_type[kind][:budget]
            budget = max(0, budget - len(by_type[kind]))
        warnings.append(f"Chunk limit reached: kept {config.MAX_CHUNKS} of {total} chunks.")

    removed = await asyncio.to_thread(vector_store.purge_stale_collections, full)
    if removed:
        log.info("Removed %d stale/legacy collections", removed)

    code_stats = await asyncio.to_thread(vector_store.sync_chunks, full, by_type["source_code"], ["source_code"])
    report("indexing_code")
    doc_stats = await asyncio.to_thread(
        vector_store.sync_chunks, full, by_type["documentation"] + by_type["configuration"], ["documentation", "configuration"])
    report("indexing_documentation")

    all_chunks = [c for v in by_type.values() for c in v]
    vocab = intent.vocabulary_from([f["path"] for f in fetched], [c["metadata"].get("symbol", "") for c in all_chunks])
    return {
        "stats": _sum(code_stats, doc_stats),
        "chunks": {k: len(v) for k, v in by_type.items()},
        "ingestion": r, "warnings": warnings, "vocab": vocab,
        "documentation_files": doc_files, "all_files": [f["path"] for f in fetched],
    }


async def index_history(repo: str, commits: List[Dict], issues: List[Dict], pulls: List[Dict]) -> Dict:
    chunks = chunking.history_chunks(repo, commits, issues, pulls)
    return await asyncio.to_thread(vector_store.sync_chunks, repo, chunks, ["commit", "pull_request", "issue"])


def build_project_map(all_files: List[str]) -> Dict:
    root: Dict = {}
    for path in all_files:
        parts = path.split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
        node.setdefault("__files__", []).append(parts[-1])
    return root
