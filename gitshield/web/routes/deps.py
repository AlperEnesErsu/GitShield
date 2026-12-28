"""Shared request helpers for the route modules."""

from typing import Any

from fastapi import HTTPException, Request

from gitshield.web.db import Database
from gitshield.web.github import GitHubClient


def db(request: Request) -> Database:
    return request.app.state.db


def gh(request: Request) -> GitHubClient:
    return request.app.state.gh


def _review_or_404(request: Request, review_id: int) -> dict[str, Any]:
    review = db(request).get_review(review_id)
    if not review:
        raise HTTPException(404, "Review not found")
    return review


def issue_json(i: dict[str, Any]) -> dict[str, Any]:
    """One GitHub issue as the UI reads it. A deleted account leaves ``user`` empty."""
    return {
        "number": i["number"],
        "title": i["title"],
        "url": i["html_url"],
        "state": i["state"],
        "author": (i.get("user") or {}).get("login", "ghost"),
        "comments": i["comments"],
        "created_at": i["created_at"],
        "updated_at": i["updated_at"],
        "labels": [{"name": label["name"], "color": label["color"]} for label in i["labels"]],
        "assignees": [a["login"] for a in i["assignees"]],
    }
