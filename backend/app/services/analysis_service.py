"""Orchestrates one REAL repository analysis. (The demo has its own isolated code path in app/demo.)

Gemini budget per analysis: 1 consistency call + 1 history call (+ at most one JSON repair) -- and zero
calls when nothing changed since the last run (result cache). Indexing never touches Gemini."""
import asyncio
import logging
from typing import Dict, List, Optional

from fastapi import HTTPException

from app import config
from app.analyzers.consistency import analyze_consistency
from app.analyzers.history import analyze_history
from app.llm import gemini_client
from app.models.findings import Finding
from app.rag import retriever
from app.rag.embeddings import EmbeddingError
from app.services import analysis_store, repository_service
from app.services.github_service import GitHubService

log = logging.getLogger("codeoops.analysis")


def compute_health(findings: List[Finding], total_files: int, doc_files: int) -> Dict:
    high = sum(1 for f in findings if f.severity == "High")
    medium = sum(1 for f in findings if f.severity == "Medium")
    low = sum(1 for f in findings if f.severity == "Low")
    # Simple weighted deduction heuristic -- a Code Oops-specific score, not an industry standard.
    score = max(0, 100 - min(100, high * 15 + medium * 8 + low * 3))
    coverage = None
    if total_files:
        coverage = round(min(1.0, doc_files / max(total_files * 0.15, 1)) * 100, 1)
    affected = sorted({e.file for f in findings for e in [f.documentation_evidence, f.code_evidence] if e})
    return {"health_score": score, "total_findings": len(findings), "high": high, "medium": medium, "low": low,
            "affected_files": affected, "documentation_coverage": coverage}


def describe_error(e: Exception) -> str:
    """Turn any failure into a useful, user-facing message."""
    if isinstance(e, HTTPException):
        return str(e.detail)
    if isinstance(e, EmbeddingError):
        return f"Local embedding error: {e}"
    if isinstance(e, repository_service.NothingToIndexError):
        return str(e)
    if isinstance(e, gemini_client.GeminiError):
        return str(e)
    if type(e).__module__.startswith("chromadb") or "chroma" in type(e).__name__.lower():
        return f"Vector store (ChromaDB) error: {str(e)[:200]}"
    return f"Unexpected error while analyzing: {type(e).__name__}: {str(e)[:200]}"


async def run_pipeline(owner: str, repo: str, gh: GitHubService) -> None:
    full = f"{owner}/{repo}"
    try:
        info = await gh.get_repository(owner, repo)
        branch = info.get("default_branch") or "main"

        idx = await repository_service.ingest_and_index(
            gh, owner, repo, branch, progress_cb=lambda s: analysis_store.mark_step(full, s))
        for w in idx["warnings"]:
            analysis_store.add_warning(full, w)

        # --- real commits / PRs / issues (GitHub API only; no Gemini) --------------------------------
        commits: List[Dict] = []
        issues: List[Dict] = []
        pulls: List[Dict] = []
        try:
            commits, issues, pulls = await asyncio.gather(
                gh.get_commits(owner, repo, config.MAX_COMMITS, detail_limit=config.MAX_COMMIT_DETAILS),
                gh.get_issues(owner, repo, config.MAX_ISSUES),
                gh.get_pulls(owner, repo, config.MAX_PULLS))
        except HTTPException as e:
            if e.status_code == 401:
                raise
            analysis_store.add_warning(full, f"Repository history could not be fully read: {e.detail}")
        hist_stats = await repository_service.index_history(full, commits, issues, pulls)
        analysis_store.mark_step(full, "reading_history")

        project_map = repository_service.build_project_map(idx["all_files"])
        analysis_store.mark_step(full, "building_knowledge")

        # --- Gemini phase: bounded, retrieval-grounded, failure-tolerant ------------------------------
        findings: List[Finding] = []
        events = []
        consistency = {"status": "skipped", "message": "", "gemini_calls": 0, "cached": False}
        history = {"status": "skipped", "message": "", "gemini_calls": 0, "cached": False}

        if not config.HAS_GEMINI_CREDS:
            msg = ("GEMINI_API_KEY is not configured: the repository was indexed locally, but consistency analysis and "
                   "history reasoning were skipped. Repository chat also needs Gemini.")
            consistency["message"] = history["message"] = msg
        else:
            budget = gemini_client.CallBudget(config.GEMINI_MAX_CALLS_PER_ANALYSIS)
            quota_hit = False
            try:
                retrieved = await asyncio.to_thread(retriever.retrieve_for_analysis, full)
                res = await asyncio.to_thread(analyze_consistency, retrieved, budget)
                findings = res.findings
                consistency = {"status": res.status, "message": res.message, "gemini_calls": res.gemini_calls,
                               "cached": res.cached, "chunks_sent": res.chunks_sent, "chars_sent": res.chars_sent,
                               "dropped_unverified": res.dropped, "finish_reason": res.finish_reason}
                if res.warning:
                    analysis_store.add_warning(full, res.warning)
            except gemini_client.GeminiError as e:
                consistency = {"status": "failed", "message": str(e), "gemini_calls": budget.used, "cached": False}
                quota_hit = isinstance(e, (gemini_client.GeminiQuotaError, gemini_client.GeminiModelError,
                                           gemini_client.GeminiNotConfiguredError, gemini_client.GeminiUnavailableError))
            if quota_hit:   # do not hammer an exhausted/misconfigured API with the second call
                history = {"status": "skipped", "message": "Skipped because the consistency call already failed: " + consistency["message"],
                           "gemini_calls": 0, "cached": False}
            elif budget.remaining < 1:   # hard cap: max 2 Gemini calls per analysis (consistency used its retry)
                history = {"status": "skipped", "gemini_calls": 0, "cached": False,
                           "message": f"Skipped to respect the limit of {config.GEMINI_MAX_CALLS_PER_ANALYSIS} Gemini calls per analysis."}
            else:
                try:
                    before = budget.used
                    hres = await asyncio.to_thread(analyze_history, commits, issues, pulls, budget)
                    events = hres.events
                    history = {"status": "ok", "message": hres.message, "gemini_calls": budget.used - before, "cached": hres.cached,
                               "items_sent": hres.items_sent, "dropped_unverified": hres.dropped}
                except gemini_client.GeminiError as e:
                    history = {"status": "failed", "message": str(e), "gemini_calls": budget.used - before, "cached": False}
            for part, label in ((consistency, "Consistency analysis"), (history, "History reasoning")):
                if part["status"] == "failed":
                    analysis_store.add_warning(full, f"{label} failed: {part['message']}")
        analysis_store.mark_step(full, "checking_consistency")

        analysis_store.complete(
            full, findings=[f.model_dump(mode="json") for f in findings], history=[e.model_dump(mode="json") for e in events],
            project_map=project_map, all_files=idx["all_files"], documentation_files=idx["documentation_files"],
            vocab=idx["vocab"], consistency=consistency, history_analysis=history,
            index={**idx["stats"], "history_items": hist_stats["total"], "history_embedded": hist_stats["embedded"],
                   "chunks": idx["chunks"], "embedding_model": config.LOCAL_EMBED_MODEL, "ingestion": idx["ingestion"]})
    except Exception as e:  # noqa: BLE001 - last line of defence: report, never crash the server
        if not isinstance(e, (HTTPException, EmbeddingError, repository_service.NothingToIndexError, gemini_client.GeminiError)):
            log.exception("Analysis of %s failed", full)
        analysis_store.set_error(full, describe_error(e))
