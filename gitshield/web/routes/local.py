"""Status of the user's local clones (see gitshield.web.local_repos)."""

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from gitshield.web import local_repos
from gitshield.web.config import settings
from gitshield.web.routes.deps import gh

router = APIRouter()


def _root() -> Path:
    if not settings.projects_dir:
        raise HTTPException(409, "GITSHIELD_PROJECTS_DIR ayarlı değil.")
    return Path(settings.projects_dir)


@router.get("/api/local")
async def local_status():
    if not settings.projects_dir:
        return {"enabled": False, "root": None, "clones": []}
    try:
        found = await asyncio.to_thread(local_repos.scan, _root())
    except local_repos.LocalRepoError as e:
        raise HTTPException(500, str(e)) from e
    return {"enabled": True, "root": settings.projects_dir, "clones": found}


@router.post("/api/local/fetch")
async def local_fetch(request: Request):
    """Ask GitHub how far every clone of a listed repository is behind."""
    root = _root()
    repos = {r["nameWithOwner"].lower() for r in (await gh(request).list_repos())["repos"]}
    try:
        found = await asyncio.to_thread(local_repos.fetch_all, root, repos)
    except local_repos.LocalRepoError as e:
        raise HTTPException(500, str(e)) from e
    return {"enabled": True, "root": settings.projects_dir, "clones": found}


@router.post("/api/local/{folder}/pull")
async def local_pull(folder: str):
    root = _root()
    try:
        return await asyncio.to_thread(lambda: local_repos.pull(local_repos.find_clone(root, folder)))
    except local_repos.LocalRepoError as e:
        raise HTTPException(409, str(e)) from e
