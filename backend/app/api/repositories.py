from fastapi import APIRouter, Depends

from app.deps import github_for, require_session

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


@router.get("")
async def list_repositories(session: dict = Depends(require_session)):
    return {"repositories": await github_for(session).list_repositories()}


@router.get("/{owner}/{repo}")
async def get_repository(owner: str, repo: str, session: dict = Depends(require_session)):
    return await github_for(session).get_repository(owner, repo)
