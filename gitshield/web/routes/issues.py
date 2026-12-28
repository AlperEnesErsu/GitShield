"""Working with GitHub issues without leaving the dashboard."""

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from gitshield.web.routes.deps import gh, issue_json

router = APIRouter()


class IssueBody(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    body: str = ""
    labels: list[str] = []
    assignees: list[str] = []


class IssuePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    body: str | None = None
    state: Literal["open", "closed"] | None = None
    state_reason: Literal["completed", "not_planned", "reopened"] | None = None
    labels: list[str] | None = None
    assignees: list[str] | None = None


class CommentBody(BaseModel):
    body: str = Field(min_length=1)


def _comment_json(c: dict[str, Any]) -> dict[str, Any]:
    user = c.get("user") or {}
    return {"id": c["id"], "author": user.get("login", "ghost"), "author_avatar": user.get("avatar_url"),
            "body": c.get("body") or "", "created_at": c["created_at"], "url": c["html_url"]}


@router.post("/api/repos/{owner}/{repo}/issues", status_code=201)
async def create_issue(request: Request, owner: str, repo: str, body: IssueBody):
    return issue_json(await gh(request).open_issue(owner, repo, body.model_dump()))


@router.get("/api/repos/{owner}/{repo}/issues/{number}")
async def get_issue(request: Request, owner: str, repo: str, number: int):
    client = gh(request)
    issue, comments = await asyncio.gather(
        client.get_issue(owner, repo, number), client.issue_comments(owner, repo, number))
    return {**issue_json(issue), "body": issue.get("body") or "",
            "thread": [_comment_json(c) for c in comments]}


@router.patch("/api/repos/{owner}/{repo}/issues/{number}")
async def patch_issue(request: Request, owner: str, repo: str, number: int, patch: IssuePatch):
    fields = patch.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "Değişecek alan yok.")
    return issue_json(await gh(request).update_issue(owner, repo, number, fields))


@router.post("/api/repos/{owner}/{repo}/issues/{number}/comments", status_code=201)
async def add_comment(request: Request, owner: str, repo: str, number: int, body: CommentBody):
    return _comment_json(await gh(request).comment_issue(owner, repo, number, body.body))
