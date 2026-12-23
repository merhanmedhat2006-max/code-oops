import asyncio
import base64
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException

from app import config

GITHUB_API = "https://api.github.com"
# Tests inject an httpx.MockTransport here so the real code path runs without the network.
DEFAULT_TRANSPORT: Optional[httpx.AsyncBaseTransport] = None


class GitHubService:
    def __init__(self, access_token: str, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.token = access_token
        self.transport = transport or DEFAULT_TRANSPORT
        self.headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _client(self, timeout: float = 20) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self.transport)

    async def _get(self, client: httpx.AsyncClient, url: str, params: Optional[dict] = None):
        try:
            resp = await client.get(url, headers=self.headers, params=params)
        except httpx.TimeoutException:
            raise HTTPException(504, "GitHub did not respond in time. Please try again.")
        except httpx.HTTPError as e:
            raise HTTPException(502, f"Could not reach GitHub: {type(e).__name__}.")

        if resp.status_code == 401:
            raise HTTPException(401, "GitHub token invalid or expired. Please log in again.")
        if resp.status_code in (403, 429):
            body = resp.text.lower()
            if resp.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in body or resp.status_code == 429:
                reset = resp.headers.get("x-ratelimit-reset")
                hint = f" It resets at unix time {reset}." if reset else ""
                raise HTTPException(429, f"GitHub API rate limit exceeded.{hint} Try again later.")
            raise HTTPException(
                403, "GitHub denied access to this resource. For private repositories make sure you granted "
                     "the 'repo' scope when signing in (log out and sign in again), and that your account (or org "
                     "OAuth-app approval) allows access.")
        if resp.status_code == 404:
            raise HTTPException(
                404, "GitHub resource not found. Check the repository name; private repositories also need the "
                     "'repo' OAuth scope and organization approval of this app.")
        if resp.status_code == 409:
            raise HTTPException(409, "This repository is empty (no commits yet), so there is nothing to analyze.")
        if resp.status_code >= 400:
            raise HTTPException(502 if resp.status_code >= 500 else resp.status_code,
                                f"GitHub API error ({resp.status_code}): {resp.text[:200]}")
        return resp

    async def get_user(self) -> Dict[str, Any]:
        async with self._client(15) as client:
            return (await self._get(client, f"{GITHUB_API}/user")).json()

    async def list_repositories(self) -> List[Dict[str, Any]]:
        repos: List[Dict[str, Any]] = []
        async with self._client(20) as client:
            for page in range(1, 4):
                resp = await self._get(client, f"{GITHUB_API}/user/repos",
                                       params={"per_page": 50, "page": page, "sort": "updated"})
                batch = resp.json()
                repos.extend(batch)
                if len(batch) < 50:
                    break
        return [
            {
                "name": r["name"], "owner": r["owner"]["login"], "full_name": r["full_name"],
                "description": r.get("description"), "language": r.get("language"),
                "private": r.get("private", False), "updated_at": r.get("updated_at"),
                "default_branch": r.get("default_branch", "main"),
            }
            for r in repos
        ]

    async def get_repository(self, owner: str, repo: str) -> Dict[str, Any]:
        async with self._client(15) as client:
            return (await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}")).json()

    async def get_tree(self, owner: str, repo: str, branch: str) -> Dict[str, Any]:
        """Returns {"blobs": [...], "truncated": bool}."""
        async with self._client(30) as client:
            resp = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/git/trees/{branch}",
                                   params={"recursive": "1"})
            data = resp.json()
            return {"blobs": [i for i in data.get("tree", []) if i.get("type") == "blob"],
                    "truncated": bool(data.get("truncated"))}

    async def get_blobs(self, owner: str, repo: str, shas: List[str]) -> Dict[str, Optional[str]]:
        """Fetch many blobs concurrently by sha (robust for any path). Returns sha -> text or None."""
        sem = asyncio.Semaphore(config.GITHUB_FETCH_CONCURRENCY)
        out: Dict[str, Optional[str]] = {}

        async with self._client(30) as client:
            async def one(sha: str):
                async with sem:
                    resp = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/git/blobs/{sha}")
                    data = resp.json()
                    if data.get("encoding") != "base64":
                        out[sha] = None
                        return
                    raw = base64.b64decode(data.get("content", ""))
                    if b"\x00" in raw[:2048]:  # binary
                        out[sha] = None
                        return
                    out[sha] = raw.decode("utf-8", errors="replace")

            await asyncio.gather(*(one(s) for s in shas))
        return out

    async def get_commits(self, owner: str, repo: str, limit: int, detail_limit: int = 0) -> List[Dict[str, Any]]:
        async with self._client(20) as client:
            resp = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/commits", params={"per_page": min(limit, 100)})
            commits = [
                {
                    "sha": c["sha"][:7],
                    "message": (c["commit"]["message"] or "")[:700],
                    "author": (c.get("author") or {}).get("login") or c["commit"]["author"]["name"],
                    "date": c["commit"]["author"]["date"],
                    "files": [],
                }
                for c in resp.json()
            ]
            if detail_limit:
                sem = asyncio.Semaphore(config.GITHUB_FETCH_CONCURRENCY)

                async def detail(c):
                    async with sem:
                        try:
                            r = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/commits/{c['sha']}")
                            c["files"] = [f["filename"] for f in r.json().get("files", [])][:20]
                        except HTTPException:
                            pass  # file list is a nice-to-have; never fail the analysis for it

                await asyncio.gather(*(detail(c) for c in commits[:detail_limit]))
            return commits

    async def get_issues(self, owner: str, repo: str, limit: int) -> List[Dict[str, Any]]:
        async with self._client(20) as client:
            resp = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/issues",
                                   params={"per_page": min(limit * 2, 100), "state": "all"})
            return [
                {"number": i["number"], "title": i["title"], "state": i["state"],
                 "body": (i.get("body") or "")[:700], "created_at": i.get("created_at")}
                for i in resp.json() if "pull_request" not in i  # the issues API also lists PRs
            ][:limit]

    async def get_pulls(self, owner: str, repo: str, limit: int) -> List[Dict[str, Any]]:
        async with self._client(20) as client:
            resp = await self._get(client, f"{GITHUB_API}/repos/{owner}/{repo}/pulls",
                                   params={"per_page": min(limit, 100), "state": "all"})
            return [
                {"number": p["number"], "title": p["title"], "state": p["state"],
                 "body": (p.get("body") or "")[:700], "merged_at": p.get("merged_at"), "created_at": p.get("created_at")}
                for p in resp.json()
            ]
