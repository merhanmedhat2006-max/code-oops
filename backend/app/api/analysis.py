"""REAL GitHub repository analysis. Contains no demo logic; demo lives in app/api/demo.py."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from app.deps import github_for, require_analysis, require_session
from app.models.findings import Finding
from app.services import analysis_store
from app.services.analysis_service import compute_health, run_pipeline

router = APIRouter(prefix="/api/repositories", tags=["analysis"])

HEALTH_NOTE = "Code Oops Health Score is a proprietary heuristic, not an industry standard metric."


@router.post("/{owner}/{repo}/analyze")
async def analyze_repository(owner: str, repo: str, background_tasks: BackgroundTasks,
                             session: dict = Depends(require_session)):
    full = f"{owner}/{repo}"
    login = session["user"].get("login", "")
    if not analysis_store.try_start(full, login):
        existing = analysis_store.get(full)
        if existing and existing["user"] != login:
            raise HTTPException(409, "This repository is currently being analyzed for another account. Try again shortly.")
        return {"status": "in_progress", "repository": full}  # already running: do not start a duplicate
    background_tasks.add_task(run_pipeline, owner, repo, github_for(session))
    return {"status": "in_progress", "repository": full}


@router.get("/{owner}/{repo}/analysis")
def get_analysis_status(owner: str, repo: str, request: Request):
    state = require_analysis(owner, repo, request)
    return {
        "repository": f"{owner}/{repo}", "status": state["status"], "steps": state["steps"], "error": state["error"],
        "warnings": state["warnings"], "index": state["index"],
        "consistency": state["consistency"], "history": state["history_analysis"],
    }


@router.get("/{owner}/{repo}/findings")
def get_findings(owner: str, repo: str, request: Request):
    state = require_analysis(owner, repo, request)
    return {"repository": f"{owner}/{repo}", "findings": state["findings"], "is_demo": False,
            "analysis": state["consistency"], "warnings": state["warnings"]}


@router.get("/{owner}/{repo}/health")
def get_health(owner: str, repo: str, request: Request):
    state = require_analysis(owner, repo, request)
    findings = [Finding(**f) for f in state["findings"]]
    health = compute_health(findings, len(state["all_files"]), len(state["documentation_files"]))
    consistency = state["consistency"] or {}
    complete = consistency.get("status") == "ok"
    if not complete:   # never present "we could not check" as a perfect 100% score
        health["health_score"] = None
    return {
        "repository": f"{owner}/{repo}", **health, "analysis_complete": complete,
        "analysis_message": None if complete else (consistency.get("message") or "Consistency analysis did not run."),
        "warnings": state["warnings"], "index": state["index"],
        "last_analysis_time": state["last_analysis_time"], "is_demo": False, "note": HEALTH_NOTE,
    }


@router.get("/{owner}/{repo}/history")
def get_history(owner: str, repo: str, request: Request):
    state = require_analysis(owner, repo, request)
    return {"repository": f"{owner}/{repo}", "events": state["history"], "is_demo": False,
            "analysis": state["history_analysis"]}


@router.get("/{owner}/{repo}/map")
def get_project_map(owner: str, repo: str, request: Request):
    state = require_analysis(owner, repo, request)
    return {"repository": f"{owner}/{repo}", "map": state["project_map"], "is_demo": False}
