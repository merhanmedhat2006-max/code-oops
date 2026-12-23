"""DEMO mode: static, public, key-free, and completely isolated from real analysis
(no GitHub, no ChromaDB, no Gemini, no shared stores)."""
from typing import List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.demo import chat as demo_chat
from app.demo.data import (DEMO_DOC_FILES, DEMO_FILES_BY_NAME, DEMO_FINDINGS, DEMO_HISTORY, DEMO_PROJECT_MAP,
                           DEMO_REPO_FULL_NAME, DEMO_REPOSITORY)
from app.models.findings import ChatResponse, ChatTurn
from app.services.analysis_service import compute_health
from app.models.findings import Finding

router = APIRouter(prefix="/api/demo", tags=["demo"])
_STEPS = {k: True for k in ["repository_connected", "reading_files", "detecting_documentation", "indexing_code",
                            "indexing_documentation", "reading_history", "building_knowledge", "checking_consistency"]}


def _check(repo: str):
    if repo != DEMO_REPOSITORY["name"]:
        raise HTTPException(404, "Unknown demo repository.")


@router.get("/repositories")
def list_demo_repositories():
    return {"repositories": [DEMO_REPOSITORY]}


@router.post("/{repo}/analyze")
def analyze_demo(repo: str):
    _check(repo)
    return {"status": "complete", "repository": DEMO_REPO_FULL_NAME, "is_demo": True}


@router.get("/{repo}/analysis")
def demo_status(repo: str):
    _check(repo)
    return {"repository": DEMO_REPO_FULL_NAME, "status": "complete", "steps": _STEPS, "error": None,
            "warnings": [], "index": None, "is_demo": True}


@router.get("/{repo}/findings")
def demo_findings(repo: str):
    _check(repo)
    return {"repository": DEMO_REPO_FULL_NAME, "findings": DEMO_FINDINGS, "is_demo": True, "warnings": []}


@router.get("/{repo}/health")
def demo_health(repo: str):
    _check(repo)
    health = compute_health([Finding(**f) for f in DEMO_FINDINGS], len(DEMO_FILES_BY_NAME), len(DEMO_DOC_FILES))
    return {"repository": DEMO_REPO_FULL_NAME, **health, "analysis_complete": True, "analysis_message": None,
            "warnings": [], "index": None, "last_analysis_time": None, "is_demo": True,
            "note": "Demo data. Code Oops Health Score is a proprietary heuristic, not an industry standard metric."}


@router.get("/{repo}/history")
def demo_history(repo: str):
    _check(repo)
    return {"repository": DEMO_REPO_FULL_NAME, "events": DEMO_HISTORY, "is_demo": True}


@router.get("/{repo}/map")
def demo_map(repo: str):
    _check(repo)
    return {"repository": DEMO_REPO_FULL_NAME, "map": DEMO_PROJECT_MAP, "is_demo": True}


class DemoAsk(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: List[ChatTurn] = Field(default_factory=list, max_length=20)


@router.post("/{repo}/ask", response_model=ChatResponse)
def demo_ask(repo: str, body: DemoAsk):
    _check(repo)
    return demo_chat.answer(body.question)
