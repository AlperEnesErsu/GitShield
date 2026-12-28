import asyncio
import time

import httpx
import pytest

pytest.importorskip("fastapi")

from gitshield.web.github import GitHubClient, GitHubError, rate_limit_message


def response(status, headers=None, body=""):
    return httpx.Response(status, headers=headers or {}, text=body)


def test_rate_limit_messages():
    reset = int(time.time()) + 600
    primary = rate_limit_message(response(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}))
    assert "limiti doldu" in primary and time.strftime("%H:%M", time.localtime(reset)) in primary
    secondary = rate_limit_message(response(403, {"retry-after": "60"}, "You have exceeded a secondary rate limit"))
    assert "60 sn" in secondary
    assert rate_limit_message(response(403, {}, "Resource not accessible by integration")) is None
    assert rate_limit_message(response(404)) is None


def test_client_raises_readable_429():
    def handler(request):
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "0"},
                              json={"message": "API rate limit exceeded"})

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))
    with pytest.raises(GitHubError) as err:
        asyncio.run(gh.viewer())
    assert err.value.status_code == 429 and "limiti doldu" in err.value.message


def test_repeated_reads_are_cached_and_writes_invalidate():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"html_url": "https://x"})
        return httpx.Response(200, json=[{"number": 1}])

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))

    async def scenario():
        await gh.list_pulls("acme", "app")
        await gh.list_pulls("acme", "app")  # served from cache
        await gh.list_pulls("acme", "other")  # different repo: fetched
        await gh.create_review("acme", "app", 1, "sha", "body", "COMMENT", [])
        await gh.list_pulls("acme", "app")  # invalidated by the write: fetched again

    asyncio.run(scenario())
    gets = [c for c in calls if c[0] == "GET"]
    assert gets == [("GET", "/repos/acme/app/pulls"), ("GET", "/repos/acme/other/pulls"),
                    ("GET", "/repos/acme/app/pulls")]


def _repo_client(calls, fail_after=None):
    def handler(request):
        calls.append(request.url.path)
        if fail_after is not None and len(calls) > fail_after:
            return httpx.Response(500, json={"message": "boom"})
        node = {"nameWithOwner": f"acme/app{len(calls)}"}
        return httpx.Response(200, json={"data": {"viewer": {"login": "me", "repositories": {
            "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [node]}}}})

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))
    return gh


def test_repo_list_is_fetched_once_for_concurrent_callers():
    calls = []
    gh = _repo_client(calls)

    async def scenario():
        return await asyncio.gather(gh.list_repos(), gh.list_repos(), gh.list_repos())

    results = asyncio.run(scenario())
    assert len(calls) == 1
    assert all(r["repos"][0]["nameWithOwner"] == "acme/app1" for r in results)
    assert not gh.repos_stale()


def test_stale_repo_list_is_served_at_once_and_refreshed_in_background():
    calls = []
    gh = _repo_client(calls)
    saved = []
    gh.on_repos = saved.append
    gh.seed_repos({"login": "me", "repos": [{"nameWithOwner": "acme/saved"}]})

    async def scenario():
        first = await gh.list_repos()
        assert first["repos"][0]["nameWithOwner"] == "acme/saved" and gh.repos_stale()
        await gh._repo_task  # the background refresh
        second = await gh.list_repos()
        forced = await gh.list_repos(refresh=True)
        return second, forced

    second, forced = asyncio.run(scenario())
    assert second["repos"][0]["nameWithOwner"] == "acme/app1"
    assert forced["repos"][0]["nameWithOwner"] == "acme/app2"
    assert len(calls) == 2 and len(saved) == 2 and not gh.repos_stale()


def test_failed_background_refresh_keeps_the_stale_repo_list():
    calls = []
    gh = _repo_client(calls, fail_after=0)
    gh.seed_repos({"login": "me", "repos": []})

    async def scenario():
        await gh.list_repos()
        await asyncio.wait([gh._repo_task])
        return await gh.list_repos()

    assert asyncio.run(scenario()) == {"login": "me", "repos": []}
    assert gh.repos_stale()


def test_viewer_is_cached():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"login": "me"})

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))

    async def scenario():
        await gh.viewer()
        await gh.viewer()

    asyncio.run(scenario())
    assert calls == ["/user"]


def _merged_client(pages, calls):
    def handler(request):
        import json
        cursor = json.loads(request.content)["variables"]["cursor"]
        calls.append(cursor)
        index = int(cursor or 0)
        nodes = [{"number": i, "updatedAt": ts} for i, ts in enumerate(pages[index])]
        return httpx.Response(200, json={"data": {"repository": {"pullRequests": {
            "pageInfo": {"hasNextPage": index + 1 < len(pages), "endCursor": str(index + 1)},
            "nodes": nodes}}}})

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))
    return gh


def test_merged_pulls_pages_back_to_the_window_start():
    calls = []
    pages = [["2026-03-10T00:00:00Z", "2026-03-05T00:00:00Z"],
             ["2026-03-03T00:00:00Z", "2026-02-20T00:00:00Z"],   # last one is before the window
             ["2026-01-01T00:00:00Z"]]
    gh = _merged_client(pages, calls)
    result = asyncio.run(gh.merged_pulls("acme", "app", "2026-03-01T00:00:00Z"))
    assert calls == [None, "1"], "the third page is never requested"
    assert len(result["nodes"]) == 4 and result["truncated"] is False


def test_merged_pulls_reports_truncation_at_the_page_cap(monkeypatch):
    monkeypatch.setattr("gitshield.web.github.MAX_MERGED_PAGES", 2)
    calls = []
    gh = _merged_client([["2026-03-10T00:00:00Z"]] * 5, calls)
    result = asyncio.run(gh.merged_pulls("acme", "app", "2026-03-01T00:00:00Z"))
    assert len(calls) == 2 and result["truncated"] is True


def _counting_client(calls, fail=lambda n: False):
    def handler(request):
        calls.append(request.url.path)
        if fail(len(calls)):
            return httpx.Response(500, json={"message": "boom"})
        return httpx.Response(200, json=[{"number": len(calls)}])

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))
    return gh


def _age(gh, key, seconds):
    stamp, value = gh._read_cache[key]
    gh._read_cache[key] = (stamp - seconds, value)


PULLS_KEY = ("pulls", "acme", "app", "open")


def test_expired_read_is_served_stale_and_refreshed_in_background():
    from gitshield.web.github import READ_TTL_SEC
    calls = []
    gh = _counting_client(calls)

    async def scenario():
        first = await gh.list_pulls("acme", "app")
        _age(gh, PULLS_KEY, READ_TTL_SEC + 1)
        stale = await gh.list_pulls("acme", "app")  # answered at once from the old value
        await gh._inflight[PULLS_KEY]               # the refresh it started
        fresh = await gh.list_pulls("acme", "app")
        return first, stale, fresh

    first, stale, fresh = asyncio.run(scenario())
    assert first == stale == [{"number": 1}]
    assert fresh == [{"number": 2}]
    assert len(calls) == 2


def test_fresh_read_waits_instead_of_using_a_stale_value():
    from gitshield.web.github import READ_TTL_SEC
    calls = []
    gh = _counting_client(calls)

    async def scenario():
        await gh.list_pulls("acme", "app")
        _age(gh, PULLS_KEY, READ_TTL_SEC + 1)
        return await gh.list_pulls("acme", "app", allow_stale=False)

    assert asyncio.run(scenario()) == [{"number": 2}]


def test_too_old_read_is_not_served():
    from gitshield.web.github import READ_TTL_SEC, STALE_TTL_SEC
    calls = []
    gh = _counting_client(calls)

    async def scenario():
        await gh.list_pulls("acme", "app")
        _age(gh, PULLS_KEY, READ_TTL_SEC + STALE_TTL_SEC + 1)
        return await gh.list_pulls("acme", "app")

    assert asyncio.run(scenario()) == [{"number": 2}]


def test_concurrent_reads_share_one_fetch():
    calls = []
    gh = _counting_client(calls)

    async def scenario():
        return await asyncio.gather(*(gh.list_pulls("acme", "app") for _ in range(5)))

    assert all(r == [{"number": 1}] for r in asyncio.run(scenario()))
    assert len(calls) == 1


def test_failed_background_refresh_keeps_the_old_value():
    from gitshield.web.github import READ_TTL_SEC
    calls = []
    gh = _counting_client(calls, fail=lambda n: n == 2)

    async def scenario():
        await gh.list_pulls("acme", "app")
        _age(gh, PULLS_KEY, READ_TTL_SEC + 1)
        stale = await gh.list_pulls("acme", "app")
        await asyncio.wait([gh._inflight[PULLS_KEY]])
        return stale, gh._read_cache[PULLS_KEY][1]

    stale, kept = asyncio.run(scenario())
    assert stale == kept == [{"number": 1}]


def test_write_during_refresh_does_not_store_the_older_read():
    from gitshield.web.github import READ_TTL_SEC
    calls = []
    gh = _counting_client(calls)

    async def scenario():
        await gh.list_pulls("acme", "app")
        _age(gh, PULLS_KEY, READ_TTL_SEC + 1)
        await gh.list_pulls("acme", "app")  # starts a background refresh
        task = gh._inflight[PULLS_KEY]
        gh.invalidate("acme", "app")        # GitShield wrote to the repo meanwhile
        await task
        return PULLS_KEY in gh._read_cache

    assert asyncio.run(scenario()) is False, "a read that began before the write must not be cached"
