import asyncio
import base64
import hashlib
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from gitshield.web.config import settings

REPOS_QUERY = """
query($cursor: String) {
  viewer {
    login
    repositories(
      first: 50
      after: $cursor
      affiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]
      ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]
      orderBy: {field: PUSHED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        nameWithOwner
        name
        owner { login }
        description
        url
        isPrivate
        isArchived
        isFork
        pushedAt
        updatedAt
        stargazerCount
        viewerPermission
        forkCount
        primaryLanguage { name color }
        defaultBranchRef {
          name
          target { ... on Commit { messageHeadline committedDate statusCheckRollup { state } } }
        }
        languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
          totalSize
          edges { size node { name color } }
        }
        pullRequests(states: OPEN) { totalCount }
        mergedPullRequests: pullRequests(states: MERGED) { totalCount }
        issues(states: OPEN) { totalCount }
      }
    }
  }
}
"""

REPO_OVERVIEW_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    description
    url
    homepageUrl
    isPrivate
    isArchived
    createdAt
    pushedAt
    diskUsage
    stargazerCount
    forkCount
    watchers { totalCount }
    licenseInfo { name }
    defaultBranchRef {
      name
      target { ... on Commit { history { totalCount } } }
    }
    languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
      totalSize
      edges { size node { name color } }
    }
    openPullRequests: pullRequests(states: OPEN) { totalCount }
    mergedPullRequests: pullRequests(states: MERGED) { totalCount }
    closedPullRequests: pullRequests(states: CLOSED) { totalCount }
    openIssues: issues(states: OPEN) { totalCount }
    closedIssues: issues(states: CLOSED) { totalCount }
  }
}
"""

_BY_REPO = "(maxRepositories: 25) { repository { nameWithOwner isPrivate } contributions { totalCount } }"
# Commits also list the days they happened on (most recent first), for per-repo trend lines.
_COMMITS_BY_REPO = (
    "(maxRepositories: 25) { repository { nameWithOwner isPrivate } "
    "contributions(first: 100, orderBy: {field: OCCURRED_AT, direction: DESC}) { totalCount nodes { occurredAt commitCount } } }"
)

# Without from/to GitHub answers for the last year, ending today.
ACTIVITY_QUERY = """
query {
  viewer {
    login
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
      commitContributionsByRepository COMMITS_BY_REPO
      pullRequestContributionsByRepository BY_REPO
      pullRequestReviewContributionsByRepository BY_REPO
      issueContributionsByRepository BY_REPO
    }
  }
}
""".replace(" COMMITS_BY_REPO", _COMMITS_BY_REPO).replace(" BY_REPO", _BY_REPO)

ACTIVITY_TTL_SEC = 600
MAX_REPO_PAGES = 10
MAX_PR_FILES = 300
REPO_CACHE_TTL_SEC = 60
READ_TTL_SEC = 30
# After READ_TTL_SEC an entry is still answered at once for this long while a background
# request refreshes it; past it the caller waits for GitHub again.
STALE_TTL_SEC = 300
VIEWER_TTL_SEC = 300
# Weekly commit counts change slowly and GitHub computes them on demand.
PARTICIPATION_TTL_SEC = 600

OPEN_PULLS_DETAIL_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 50, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        number
        title
        additions
        deletions
        changedFiles
        authorAssociation
        author { login }
        files(first: 100) { nodes { path additions deletions } }
        commits(last: 1) { nodes { commit { oid statusCheckRollup { state } } } }
      }
    }
  }
}
"""

MERGED_PULLS_QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, first: 100, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number title createdAt mergedAt updatedAt author { login } }
    }
  }
}
"""
# Upper bound per repository and window: 10 pages of 100 merged PRs.
MAX_MERGED_PAGES = 10

# In the order GitShield prefers them, with the repository field that says each one is allowed.
MERGE_METHODS = {"squash": "allow_squash_merge", "merge": "allow_merge_commit", "rebase": "allow_rebase_merge"}


def rate_limit_message(resp: httpx.Response) -> str | None:
    """A readable message when GitHub refused the request because of a rate limit, else None."""
    if resp.status_code not in (403, 429):
        return None
    if resp.headers.get("x-ratelimit-remaining") == "0":
        reset = resp.headers.get("x-ratelimit-reset")
        when = time.strftime("%H:%M", time.localtime(int(reset))) if reset and reset.isdigit() else "kısa süre sonra"
        return f"GitHub API limiti doldu; {when} itibarıyla sıfırlanır. O zamana kadar sayfaları yenilemeyi azalt."
    retry = resp.headers.get("retry-after")
    if retry or "secondary rate limit" in resp.text.lower():
        wait = f"{retry} sn" if retry else "bir süre"
        return f"GitHub çok sık istek yapıldığını bildirdi (ikincil limit); {wait} bekleyip tekrar dene."
    return None


class GitHubError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class GitHubClient:
    def __init__(self, token: str | None = None, base_url: str | None = None):
        self.token = token if token is not None else settings.github_token
        self.base_url = (base_url or settings.github_api_url).rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=30.0,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "GitShield-Web",
                **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            },
        )
        self._repo_cache: tuple[float, dict[str, Any]] | None = None
        self._repo_task: asyncio.Task[dict[str, Any]] | None = None
        # Called with every freshly fetched repository list (the app persists it across restarts).
        self.on_repos: Callable[[dict[str, Any]], None] | None = None
        # Short-lived cache for reads that several pages repeat (inbox, repo page, metrics).
        self._read_cache: dict[tuple, tuple[float, Any]] = {}
        # One running fetch per key, shared by every caller that needs it meanwhile.
        self._inflight: dict[tuple, asyncio.Task[Any]] = {}

    async def _cached(self, key: tuple, ttl: float, load: Callable[[], Awaitable[Any]],
                      stale_ttl: float = 0.0) -> Any:
        """Cached read. Within ``ttl`` the cached value is returned. For ``stale_ttl`` after
        that it is still returned at once while a background fetch replaces it (stale while
        revalidate); later, or with nothing cached, the caller waits. Concurrent callers of
        one key share a single fetch."""
        hit = self._read_cache.get(key)
        if hit:
            age = time.monotonic() - hit[0]
            if age < ttl:
                return hit[1]
            if age < ttl + stale_ttl:
                self._refresh(key, load)
                return hit[1]
        # shield: one caller going away must not cancel the fetch the others are waiting on.
        return await asyncio.shield(self._refresh(key, load))

    def _refresh(self, key: tuple, load: Callable[[], Awaitable[Any]]) -> "asyncio.Task[Any]":
        task = self._inflight.get(key)
        if task is not None and not task.done():
            return task

        async def run() -> Any:
            value = await load()
            # A write that invalidated the key meanwhile dropped this task: do not store a
            # value read before that write.
            if self._inflight.get(key) is task:
                self._read_cache[key] = (time.monotonic(), value)
            return value

        def done(t: "asyncio.Task[Any]") -> None:
            if self._inflight.get(key) is t:
                del self._inflight[key]
            if not t.cancelled():
                t.exception()  # a failed background refresh keeps the old value; mark it seen

        task = asyncio.create_task(run())
        self._inflight[key] = task
        task.add_done_callback(done)
        return task

    def invalidate(self, owner: str, repo: str) -> None:
        """Drop cached reads of one repository (after GitShield itself changed something there)."""
        for key in [k for k in self._read_cache if k[1:3] == (owner, repo)]:
            del self._read_cache[key]
        for key in [k for k in self._inflight if k[1:3] == (owner, repo)]:
            del self._inflight[key]

    def expire_repos(self, full_name: str | None = None, **changes: Any) -> None:
        """After a write that changes the repository list: keep answering the cached list, but
        fetch it again on the next read. ``changes`` are GraphQL fields already known to be new
        (e.g. ``isArchived=True``), so the cached entry of ``full_name`` is right meanwhile."""
        if not self._repo_cache:
            return
        data = self._repo_cache[1]
        for repo in data["repos"]:
            if changes and repo["nameWithOwner"].lower() == (full_name or "").lower():
                repo.update(changes)
        self._repo_cache = (float("-inf"), data)
        self._repo_task = None  # a fetch already running may have read the old state

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        if not self.token:
            raise GitHubError(401, "GITHUB_TOKEN is not configured.")
        resp = await self._client.request(method, path, **kwargs)
        limited = rate_limit_message(resp)
        if limited:
            raise GitHubError(429, limited)
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("message", resp.text)
                errors = resp.json().get("errors")
                if errors:
                    detail = f"{detail}: {errors}"
            except ValueError:
                detail = resp.text
            raise GitHubError(resp.status_code, detail)
        return resp

    async def _paginate(self, path: str, params: dict[str, Any], max_pages: int = 10) -> list[Any]:
        items: list[Any] = []
        params = {"per_page": 100, **params}
        for page in range(1, max_pages + 1):
            resp = await self._request("GET", path, params={**params, "page": page})
            batch = resp.json()
            items.extend(batch)
            if len(batch) < params["per_page"] or 'rel="next"' not in resp.headers.get("link", ""):
                break
        return items

    # ---- Viewer & repositories -------------------------------------------------

    async def viewer(self) -> dict[str, Any]:
        async def load() -> dict[str, Any]:
            return (await self._request("GET", "/user")).json()

        return await self._cached(("viewer",), VIEWER_TTL_SEC, load)

    async def activity(self, refresh: bool = False) -> dict[str, Any]:
        """The viewer's contribution calendar and per-repository totals for the last year."""
        if refresh:
            self._read_cache.pop(("activity",), None)
        data = await self._cached(("activity",), ACTIVITY_TTL_SEC, lambda: self._graphql(ACTIVITY_QUERY, {}))
        return data["viewer"]

    def token_fingerprint(self) -> str:
        """Identifies the token without storing it, so a persisted cache is not shown to another account."""
        return hashlib.sha256(self.token.encode()).hexdigest()[:16]

    def seed_repos(self, result: dict[str, Any]) -> None:
        """Start from a list saved by an earlier run: served at once, refreshed on first use."""
        self._repo_cache = (float("-inf"), result)

    def repos_age_sec(self) -> float | None:
        """Seconds since the repository list was fetched; None when it comes from an earlier run."""
        if not self._repo_cache or self._repo_cache[0] == float("-inf"):
            return None
        return time.monotonic() - self._repo_cache[0]

    def repos_stale(self) -> bool:
        age = self.repos_age_sec()
        return self._repo_cache is not None and (age is None or age >= REPO_CACHE_TTL_SEC)

    async def list_repos(self, refresh: bool = False) -> dict[str, Any]:
        """All repositories the token can see, with open PR/issue counts (GraphQL).

        The query takes seconds, so a cached list is always answered immediately; once it is
        older than the TTL a background refresh replaces it for the next caller. Only the very
        first call (nothing cached) and ``refresh=True`` wait for GitHub.
        """
        if self._repo_cache and not refresh:
            if self.repos_stale():
                self._start_repo_refresh()
            return self._repo_cache[1]
        # shield: one caller going away must not cancel the fetch the others are waiting on.
        return await asyncio.shield(self._start_repo_refresh())

    def _start_repo_refresh(self) -> "asyncio.Task[dict[str, Any]]":
        """Single flight: concurrent callers share one fetch instead of each running the query."""
        if self._repo_task is None or self._repo_task.done():
            self._repo_task = asyncio.create_task(self._fetch_repos())
            # A failed background refresh keeps the stale list; mark the exception as seen.
            self._repo_task.add_done_callback(lambda t: t.cancelled() or t.exception())
        return self._repo_task

    async def _fetch_repos(self) -> dict[str, Any]:
        repos: list[dict[str, Any]] = []
        cursor: str | None = None
        login = ""
        for _ in range(MAX_REPO_PAGES):
            viewer = (await self._graphql(REPOS_QUERY, {"cursor": cursor}))["viewer"]
            login = viewer["login"]
            conn = viewer["repositories"]
            repos.extend(conn["nodes"])
            if not conn["pageInfo"]["hasNextPage"]:
                break
            cursor = conn["pageInfo"]["endCursor"]

        result = {"login": login, "repos": repos}
        self._repo_cache = (time.monotonic(), result)
        if self.on_repos:
            self.on_repos(result)
        return result

    async def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        resp = await self._request("POST", "/graphql", json={"query": query, "variables": variables})
        payload = resp.json()
        if payload.get("errors"):
            raise GitHubError(502, str(payload["errors"]))
        return payload["data"]

    async def repo_overview(self, owner: str, repo: str) -> dict[str, Any]:
        data = await self._cached(("overview", owner, repo), READ_TTL_SEC, lambda: self._graphql(
            REPO_OVERVIEW_QUERY, {"owner": owner, "name": repo}), STALE_TTL_SEC)
        if not data.get("repository"):
            raise GitHubError(404, f"{owner}/{repo} not found")
        return data["repository"]

    async def open_pulls_detail(self, owner: str, repo: str,
                                allow_stale: bool = True) -> dict[int, dict[str, Any]]:
        """Size, files, author association and CI rollup for every open PR, keyed by number.
        ``allow_stale=False`` for decisions that act on the answer (approving on green CI)."""
        data = await self._cached(("detail", owner, repo), READ_TTL_SEC, lambda: self._graphql(
            OPEN_PULLS_DETAIL_QUERY, {"owner": owner, "name": repo}),
            STALE_TTL_SEC if allow_stale else 0.0)
        nodes = ((data.get("repository") or {}).get("pullRequests") or {}).get("nodes", [])
        return {n["number"]: n for n in nodes}

    async def merged_pulls(self, owner: str, repo: str, since: str | None = None) -> dict[str, Any]:
        """Merged PRs, most recently updated first, back to ``since`` (an ISO timestamp).

        Returns ``{"nodes": [...], "truncated": bool}``. GitHub cannot sort by merge time, but
        a PR merged after ``since`` was also updated after it, so paging stops at the first
        page whose last PR was updated before ``since``. ``truncated`` is true when the page
        cap was reached first, i.e. older merges inside the window may be missing.
        Without ``since`` only the first page is read.
        """
        async def load() -> dict[str, Any]:
            nodes: list[dict[str, Any]] = []
            cursor: str | None = None
            for _ in range(MAX_MERGED_PAGES if since else 1):
                data = await self._graphql(MERGED_PULLS_QUERY, {"owner": owner, "name": repo, "cursor": cursor})
                conn = ((data.get("repository") or {}).get("pullRequests") or {})
                page = conn.get("nodes") or []
                nodes.extend(page)
                info = conn.get("pageInfo") or {}
                # ISO-8601 UTC timestamps in one format compare correctly as strings.
                if not info.get("hasNextPage") or not since or not page or page[-1]["updatedAt"] < since:
                    return {"nodes": nodes, "truncated": False}
                cursor = info["endCursor"]
            return {"nodes": nodes, "truncated": True}

        return await self._cached(("merged", owner, repo, since), READ_TTL_SEC, load, STALE_TTL_SEC)

    async def participation(self, owner: str, repo: str) -> dict[str, list[int]] | None:
        """Weekly commit counts for the last 52 weeks; None while GitHub is still computing them."""
        key = ("participation", owner, repo)
        hit = self._read_cache.get(key)
        if hit and time.monotonic() - hit[0] < PARTICIPATION_TTL_SEC:
            return hit[1]
        resp = await self._request("GET", f"/repos/{owner}/{repo}/stats/participation")
        if resp.status_code == 202 or not resp.content:
            return None  # not cached: the next call should ask again
        self._read_cache[key] = (time.monotonic(), resp.json())
        return self._read_cache[key][1]

    # ---- Pull requests ---------------------------------------------------------

    async def list_pulls(self, owner: str, repo: str, state: str = "open",
                         allow_stale: bool = True) -> list[dict[str, Any]]:
        """``allow_stale=False`` where a new head commit must not be missed (the auto-reviewer)."""
        return await self._cached(("pulls", owner, repo, state), READ_TTL_SEC, lambda: self._paginate(
            f"/repos/{owner}/{repo}/pulls", {"state": state, "sort": "updated", "direction": "desc"}, 3),
            STALE_TTL_SEC if allow_stale else 0.0)

    async def get_pull(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/repos/{owner}/{repo}/pulls/{number}")
        return resp.json()

    async def pull_commits(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return await self._paginate(f"/repos/{owner}/{repo}/pulls/{number}/commits", {}, 3)

    async def list_pull_files(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/repos/{owner}/{repo}/pulls/{number}/files", {}, max_pages=MAX_PR_FILES // 100
        )

    async def compare(self, owner: str, repo: str, base: str, head: str) -> dict[str, Any]:
        """Commits and per-file patches between two commits (used for incremental reviews)."""
        resp = await self._request("GET", f"/repos/{owner}/{repo}/compare/{base}...{head}")
        return resp.json()

    async def create_review(
        self,
        owner: str,
        repo: str,
        number: int,
        commit_id: str,
        body: str,
        event: str,
        comments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        resp = await self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls/{number}/reviews",
            json={"commit_id": commit_id, "body": body, "event": event, "comments": comments},
        )
        self.invalidate(owner, repo)
        return resp.json()

    # ---- Checks & Actions (CI diagnosis) -------------------------------------------------

    async def check_runs(self, owner: str, repo: str, sha: str) -> list[dict[str, Any]]:
        resp = await self._request("GET", f"/repos/{owner}/{repo}/commits/{sha}/check-runs",
                                   params={"per_page": 100})
        return resp.json().get("check_runs", [])

    async def actions_job(self, owner: str, repo: str, job_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/repos/{owner}/{repo}/actions/jobs/{job_id}")
        return resp.json()

    async def actions_run(self, owner: str, repo: str, run_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"/repos/{owner}/{repo}/actions/runs/{run_id}")
        return resp.json()

    async def workflow_runs(self, owner: str, repo: str, workflow_id: int, branch: str,
                            limit: int = 5) -> list[dict[str, Any]]:
        resp = await self._request(
            "GET", f"/repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs",
            params={"branch": branch, "status": "completed", "per_page": limit})
        return resp.json().get("workflow_runs", [])

    async def run_jobs(self, owner: str, repo: str, run_id: int) -> list[dict[str, Any]]:
        resp = await self._request("GET", f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
                                   params={"per_page": 100})
        return resp.json().get("jobs", [])

    async def job_logs(self, owner: str, repo: str, job_id: int) -> str:
        """Plain-text log of an Actions job. GitHub answers with a redirect to blob storage;
        httpx drops the Authorization header when the redirect leaves api.github.com."""
        resp = await self._request("GET", f"/repos/{owner}/{repo}/actions/jobs/{job_id}/logs",
                                   follow_redirects=True)
        return resp.text

    async def rerun_job(self, owner: str, repo: str, job_id: int) -> None:
        await self._request("POST", f"/repos/{owner}/{repo}/actions/jobs/{job_id}/rerun")
        self.invalidate(owner, repo)

    async def rerun_failed_jobs(self, owner: str, repo: str, run_id: int) -> None:
        await self._request("POST", f"/repos/{owner}/{repo}/actions/runs/{run_id}/rerun-failed-jobs")
        self.invalidate(owner, repo)

    # ---- Contents, branches & PR creation (fix PRs) ----------------------------------

    async def get_file(self, owner: str, repo: str, path: str, ref: str) -> dict[str, Any]:
        """File metadata + decoded text at ``ref``."""
        resp = await self._request("GET", f"/repos/{owner}/{repo}/contents/{path}", params={"ref": ref})
        data = resp.json()
        if isinstance(data, list) or data.get("type") != "file":
            raise GitHubError(422, f"{path} bir dosya değil")
        data["text"] = base64.b64decode(data.get("content", "")).decode("utf-8")
        return data

    async def create_branch(self, owner: str, repo: str, branch: str, sha: str) -> None:
        await self._request("POST", f"/repos/{owner}/{repo}/git/refs",
                            json={"ref": f"refs/heads/{branch}", "sha": sha})

    async def update_file(self, owner: str, repo: str, path: str, branch: str, text: str,
                          blob_sha: str, message: str) -> dict[str, Any]:
        resp = await self._request("PUT", f"/repos/{owner}/{repo}/contents/{path}", json={
            "message": message, "branch": branch, "sha": blob_sha,
            "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        })
        return resp.json()

    async def create_pull(self, owner: str, repo: str, title: str, head: str, base: str,
                          body: str) -> dict[str, Any]:
        resp = await self._request("POST", f"/repos/{owner}/{repo}/pulls",
                                   json={"title": title, "head": head, "base": base, "body": body})
        self.invalidate(owner, repo)
        return resp.json()

    # ---- Issues ----------------------------------------------------------------

    async def list_issues(self, owner: str, repo: str, state: str = "open") -> list[dict[str, Any]]:
        items = await self._paginate(
            f"/repos/{owner}/{repo}/issues", {"state": state, "sort": "updated"}, 3
        )
        # The issues endpoint also returns pull requests; keep real issues only.
        return [i for i in items if "pull_request" not in i]

    async def create_issue(self, owner: str, repo: str, title: str, body: str) -> dict[str, Any]:
        return await self.open_issue(owner, repo, {"title": title, "body": body})

    async def open_issue(self, owner: str, repo: str, fields: dict[str, Any]) -> dict[str, Any]:
        """``fields``: title, body, labels, assignees."""
        resp = await self._request("POST", f"/repos/{owner}/{repo}/issues", json=fields)
        self._changed(owner, repo)
        return resp.json()

    async def get_issue(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        return (await self._request("GET", f"/repos/{owner}/{repo}/issues/{number}")).json()

    async def issue_comments(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        return await self._paginate(f"/repos/{owner}/{repo}/issues/{number}/comments", {}, 3)

    async def update_issue(self, owner: str, repo: str, number: int,
                           fields: dict[str, Any]) -> dict[str, Any]:
        """``fields``: title, body, state, state_reason, labels, assignees."""
        resp = await self._request("PATCH", f"/repos/{owner}/{repo}/issues/{number}", json=fields)
        self._changed(owner, repo)
        return resp.json()

    async def comment_issue(self, owner: str, repo: str, number: int, body: str) -> dict[str, Any]:
        resp = await self._request("POST", f"/repos/{owner}/{repo}/issues/{number}/comments",
                                   json={"body": body})
        return resp.json()

    # ---- Merging & repository settings -------------------------------------------

    def _changed(self, owner: str, repo: str, **changes: Any) -> None:
        self.invalidate(owner, repo)
        self.expire_repos(f"{owner}/{repo}", **changes)

    async def merge_pull(self, owner: str, repo: str, number: int, sha: str, method: str) -> dict[str, Any]:
        """Merge only if the head is still ``sha`` (what the user looked at); GitHub answers 409 otherwise."""
        resp = await self._request("PUT", f"/repos/{owner}/{repo}/pulls/{number}/merge",
                                   json={"sha": sha, "merge_method": method})
        self._changed(owner, repo)
        return resp.json()

    async def set_pull_state(self, owner: str, repo: str, number: int, state: str) -> dict[str, Any]:
        resp = await self._request("PATCH", f"/repos/{owner}/{repo}/pulls/{number}", json={"state": state})
        self._changed(owner, repo)
        return resp.json()

    async def delete_branch(self, owner: str, repo: str, branch: str) -> None:
        await self._request("DELETE", f"/repos/{owner}/{repo}/git/refs/heads/{quote(branch)}")

    async def get_repo(self, owner: str, repo: str) -> dict[str, Any]:
        async def load() -> dict[str, Any]:
            return (await self._request("GET", f"/repos/{owner}/{repo}")).json()

        return await self._cached(("repo", owner, repo), VIEWER_TTL_SEC, load)

    async def repo_labels(self, owner: str, repo: str) -> list[dict[str, Any]]:
        return await self._cached(("labels", owner, repo), VIEWER_TTL_SEC,
                                  lambda: self._paginate(f"/repos/{owner}/{repo}/labels", {}, 3))

    async def repo_assignees(self, owner: str, repo: str) -> list[dict[str, Any]]:
        return await self._cached(("assignees", owner, repo), VIEWER_TTL_SEC,
                                  lambda: self._paginate(f"/repos/{owner}/{repo}/assignees", {}, 2))

    async def update_repo(self, owner: str, repo: str, fields: dict[str, Any]) -> dict[str, Any]:
        """``fields``: description, homepage, archived."""
        data = (await self._request("PATCH", f"/repos/{owner}/{repo}", json=fields)).json()
        self._changed(owner, repo, description=data["description"], isArchived=data["archived"])
        return data
