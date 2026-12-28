"""Every open pull request in the one stage where it is stuck, for the flow page."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from gitshield.web.automation import MAX_CONCURRENT_REPOS, classify, load_open_pulls
from gitshield.web.db import Database
from gitshield.web.github import GitHubClient, GitHubError
from gitshield.web.insights import pr_insights

STAGES = ("opened", "ci", "review", "approve", "merged")
WRITE_PERMISSIONS = ("ADMIN", "MAINTAIN", "WRITE")
EVENT_LIMIT = 40


def stage_of(kind: str, ci: str, draft: bool) -> str:
    """The first thing that keeps a pull request from being merged. ``kind`` is the review state."""
    if draft:
        return "opened"
    if ci in ("failure", "pending"):
        return "ci"
    if kind == "new":
        return "opened"
    return "approve" if kind in ("approve", "done") else "review"


def writable_repos(repos: list[dict[str, Any]]) -> list[str]:
    """Repositories where a recipe could act."""
    return sorted((r["nameWithOwner"] for r in repos
                   if not r["isArchived"] and r.get("viewerPermission") in WRITE_PERMISSIONS), key=str.lower)


async def _merged(db: Database, gh: GitHubClient, repos: list[dict[str, Any]],
                  since: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    sem = asyncio.Semaphore(MAX_CONCURRENT_REPOS)
    errors: list[dict[str, str]] = []
    by_recipe = db.recipe_merges(since)

    async def load(full_name: str) -> list[dict[str, Any]]:
        owner, name = full_name.split("/", 1)
        async with sem:
            try:
                nodes = (await gh.merged_pulls(owner, name, since))["nodes"]
            except GitHubError as e:
                errors.append({"repo": full_name, "error": e.message})
                return []
        return [{"repo": full_name, "number": p["number"], "title": p["title"],
                 "author": (p["author"] or {}).get("login", ""), "created_at": p["createdAt"],
                 "merged_at": p["mergedAt"], "automatic": (full_name, p["number"]) in by_recipe}
                for p in nodes if p["mergedAt"] >= since]

    # A merge is a push, so a repository without a push in the window has nothing to show.
    names = [r["nameWithOwner"] for r in repos if not r["isArchived"] and (r["pushedAt"] or "") >= since
             and r["mergedPullRequests"]["totalCount"]]
    merged = [p for group in await asyncio.gather(*(load(n) for n in names)) for p in group]
    return sorted(merged, key=lambda p: p["merged_at"], reverse=True), errors


async def build_flow(db: Database, gh: GitHubClient, days: int = 7) -> dict[str, Any]:
    repos = (await gh.list_repos())["repos"]
    stale = gh.repos_stale()  # read before the pulls, like build_inbox
    # The start of that day, so that repeated requests share the client's cache.
    since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")
    loaded, (merged, errors) = await asyncio.gather(load_open_pulls(gh, repos), _merged(db, gh, repos, since))

    events = db.recipe_events(EVENT_LIMIT)
    latest_event: dict[tuple[str, str], dict[str, Any]] = {}
    for e in events:
        latest_event.setdefault((e["repo"], e["target"]), e)

    stages: dict[str, list[dict[str, Any]]] = {s: [] for s in STAGES}
    stages["merged"] = merged
    for full_name, pulls, details, error in loaded:
        if error:
            errors.append({"repo": full_name, "error": error})
        reviews = db.latest_reviews(full_name)
        for p in pulls:
            number, sha = p["number"], p["head"]["sha"]
            review = reviews.get(number)
            kind = classify(p, review)
            info = pr_insights(details.get(number), review, db.ci_verdict(full_name, number, sha))
            event = latest_event.get((full_name, f"#{number}@{sha}"))
            stages[stage_of(kind, info["ci"], bool(p.get("draft")))].append({
                "repo": full_name, "number": number, "title": p["title"], "author": p["user"]["login"],
                "created_at": p["created_at"], "draft": bool(p.get("draft")), "review": kind,
                "ci": info["ci"], "ci_blame": info["ci_blame"], "dependency": bool(info["dependency"]),
                "recipe": event and {k: event[k] for k in ("recipe", "mode", "outcome", "detail")},
            })
    for stage in STAGES[:-1]:
        stages[stage].sort(key=lambda c: c["created_at"])  # the longest waiting first
    return {
        "days": days, "stages": stages, "errors": errors, "stale": stale,
        "repos": writable_repos(repos),
        "recipes": db.recipe_modes(),
        "auto_review": [s["repo"] for s in db.auto_review_repos()],
        "events": [{k: e[k] for k in ("id", "repo", "recipe", "mode", "outcome", "pr_number", "title", "detail", "at")}
                   for e in events],
    }
