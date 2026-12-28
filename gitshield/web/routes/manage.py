"""Merging pull requests and changing repository settings on GitHub."""

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from gitshield.web.github import GitHubError
from gitshield.web.routes.deps import gh

router = APIRouter()

MERGE_METHODS = {"squash": "allow_squash_merge", "merge": "allow_merge_commit", "rebase": "allow_rebase_merge"}


class MergeBody(BaseModel):
    #: Head commit the user saw; GitHub refuses the merge when the branch moved on since.
    sha: str = Field(min_length=7)
    method: Literal["squash", "merge", "rebase"]
    delete_branch: bool = False


class StateBody(BaseModel):
    state: Literal["open", "closed"]


class RepoPatch(BaseModel):
    description: str | None = Field(default=None, max_length=350)
    homepage: str | None = None
    archived: bool | None = None


@router.get("/api/repos/{owner}/{repo}/options")
async def repo_options(request: Request, owner: str, repo: str):
    """What the user may do in this repository, and the values the forms offer."""
    client = gh(request)
    data, labels, assignees = await asyncio.gather(
        client.get_repo(owner, repo), client.repo_labels(owner, repo), client.repo_assignees(owner, repo))
    permissions = data.get("permissions") or {}
    writable = not data["archived"]
    return {
        "can_push": writable and bool(permissions.get("push")),
        "can_triage": writable and bool(permissions.get("triage") or permissions.get("push")),
        "can_admin": bool(permissions.get("admin")),
        "archived": data["archived"],
        "has_issues": data.get("has_issues", True),
        # GitHub leaves the allow_* fields out for users who cannot push.
        "merge_methods": [m for m, key in MERGE_METHODS.items() if data.get(key)],
        "delete_branch_on_merge": bool(data.get("delete_branch_on_merge")),
        "labels": [{"name": label["name"], "color": label["color"]} for label in labels],
        "assignees": [a["login"] for a in assignees],
    }


@router.post("/api/repos/{owner}/{repo}/pulls/{number}/merge")
async def merge_pull(request: Request, owner: str, repo: str, number: int, body: MergeBody):
    client = gh(request)
    pr = await client.get_pull(owner, repo, number)
    if pr.get("merged") or pr["state"] != "open":
        raise HTTPException(409, "Bu PR açık değil.")
    if pr["head"]["sha"] != body.sha:
        raise HTTPException(409, "PR'a yeni commit geldi. Sayfayı yenileyip tekrar bak.")
    result = await client.merge_pull(owner, repo, number, body.sha, body.method)

    branch, branch_error = pr["head"]["ref"], None
    # A fork's branch is not ours to delete, and the default branch must never go.
    own = ((pr["head"].get("repo") or {}).get("full_name") or "").lower() == f"{owner}/{repo}".lower()
    deletable = own and branch not in (pr["base"]["ref"], pr["base"]["repo"]["default_branch"])
    deleted = False
    if body.delete_branch and deletable:
        try:
            await client.delete_branch(owner, repo, branch)
            deleted = True
        except GitHubError as e:
            # Already gone when the repository deletes merged branches itself. The merge stands either way.
            deleted = e.status_code in (404, 422)
            branch_error = None if deleted else e.message
    return {"merged": True, "sha": result.get("sha"), "branch_deleted": deleted, "branch_error": branch_error}


@router.post("/api/repos/{owner}/{repo}/pulls/{number}/state")
async def pull_state(request: Request, owner: str, repo: str, number: int, body: StateBody):
    pr = await gh(request).set_pull_state(owner, repo, number, body.state)
    return {"state": pr["state"]}


@router.patch("/api/repos/{owner}/{repo}")
async def patch_repo(request: Request, owner: str, repo: str, patch: RepoPatch):
    fields = patch.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "Değişecek alan yok.")
    data = await gh(request).update_repo(owner, repo, fields)
    return {"description": data["description"], "homepage": data["homepage"], "archived": data["archived"]}
