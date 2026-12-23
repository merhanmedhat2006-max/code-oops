"""REAL repository chat (strictly repository-scoped, grounded, cited). Demo chat is in app/demo/chat.py."""
from typing import List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.deps import require_analysis
from app.models.findings import ChatResponse, ChatTurn
from app.services import chat_service

router = APIRouter(prefix="/api/repositories", tags=["chat"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: List[ChatTurn] = Field(default_factory=list, max_length=20)  # trimmed server-side before use


@router.post("/{owner}/{repo}/ask", response_model=ChatResponse)
def ask_repository(owner: str, repo: str, body: AskRequest, request: Request):
    # plain `def`: FastAPI runs it in a worker thread, so local embedding / Gemini never block the event loop
    state = require_analysis(owner, repo, request)
    if state["status"] != "complete":
        raise HTTPException(409, "Analysis of this repository is not complete yet.")
    return chat_service.answer_question(f"{owner}/{repo}", body.question, body.history, state.get("vocab") or set())
