"""Weekly commits per project, for the project board."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request

from gitshield.web.github import GitHubError
from gitshield.web.routes.deps import gh

router = APIRouter()

WEEKS = 12
MAX_CONCURRENT = 8


@router.get("/api/pulse")
async def pulse(request: Request) -> dict[str, Any]:
    """Commits on the default branch by anyone, per week, for the last 12 weeks.

    The contribution calendar is not used here: it leaves out private repositories. GitHub counts
    a week as the seven days ending today. ``missing`` lists repositories whose numbers are not
    known (still being computed, or refused), so the UI never shows them as zero.
    """
    client = gh(request)
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    starts = [today - timedelta(days=7 * n - 1) for n in range(WEEKS, 0, -1)]
    sem = asyncio.Semaphore(MAX_CONCURRENT)
    known: dict[str, list[int]] = {}
    missing: list[str] = []

    async def load(repo: dict[str, Any]) -> None:
        name = repo["nameWithOwner"]
        if not repo["pushedAt"] or datetime.fromisoformat(repo["pushedAt"]) < starts[0]:
            known[name] = [0] * WEEKS  # nothing was pushed in the whole window: no need to ask
            return
        owner, short = name.split("/", 1)
        async with sem:
            try:
                data = await client.participation(owner, short)
            except GitHubError:
                data = None
        if data and len(data.get("all") or []) >= WEEKS:
            known[name] = data["all"][-WEEKS:]
        else:
            missing.append(name)

    await asyncio.gather(*(load(r) for r in (await client.list_repos())["repos"]))
    return {"weeks": [d.date().isoformat() for d in starts], "repos": known, "missing": sorted(missing)}
