import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from gitshield.web.app import app
from gitshield.web.db import Database
from gitshield.web.flow import build_flow, stage_of

RECENT = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
OLD = "2020-01-01T00:00:00Z"


def repo(name, permission="ADMIN", archived=False, pulls=0, merged=1):
    return {"nameWithOwner": name, "isArchived": archived, "viewerPermission": permission, "pushedAt": RECENT,
            "pullRequests": {"totalCount": pulls}, "mergedPullRequests": {"totalCount": merged}}


def pull(number, created=RECENT):
    return {"number": number, "title": f"PR {number}", "user": {"login": "me"}, "head": {"sha": f"s{number}"},
            "created_at": created, "draft": False}


class FakeGitHub:
    def __init__(self):
        self.repos = [repo("acme/App", pulls=3), repo("acme/read", "READ"), repo("acme/old", archived=True)]

    def repos_stale(self):
        return False

    async def list_repos(self, refresh=False):
        return {"login": "me", "repos": self.repos}

    async def list_pulls(self, owner, name, state="open", allow_stale=True):
        return [pull(1), pull(2, OLD), pull(3)]

    async def open_pulls_detail(self, owner, name, allow_stale=True):
        def node(n, state):
            return {"number": n, "title": f"PR {n}", "author": {"login": "me"},
                    "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": state}}}]}}
        return {1: node(1, "SUCCESS"), 2: node(2, "SUCCESS"), 3: node(3, "FAILURE")}

    async def merged_pulls(self, owner, name, since=None):
        if name != "App":
            return {"nodes": [], "truncated": False}
        return {"truncated": False, "nodes": [
            {"number": n, "title": "m", "author": None, "createdAt": OLD, "mergedAt": at}
            for n, at in ((8, RECENT), (9, RECENT), (7, OLD))]}


@pytest.mark.parametrize("kind, ci, draft, stage", [
    ("new", "none", False, "opened"),
    ("new", "success", False, "opened"),
    ("approve", "success", True, "opened"),
    ("new", "pending", False, "ci"),
    ("approve", "failure", False, "ci"),
    ("running", "success", False, "review"),
    ("failed", "none", False, "review"),
    ("outdated", "success", False, "review"),
    ("approve", "success", False, "approve"),
    ("done", "success", False, "approve"),
])
def test_stage_is_the_first_obstacle(kind, ci, draft, stage):
    assert stage_of(kind, ci, draft) == stage


def test_flow_places_every_pull_request_once(tmp_path):
    with Database(tmp_path / "t.db") as db:
        db.record_recipe_event("acme/App", "dependency_merge", "#9@x", "on", "done", "m", pr_number=9)
        db.record_recipe_event("acme/App", "ci_retry", "#3@s3", "dry", "would", "PR 3", "d", 3)
        flow = asyncio.run(build_flow(db, FakeGitHub()))
    stages = flow["stages"]
    assert [c["number"] for c in stages["opened"]] == [2, 1], "the longest waiting first"
    assert [c["number"] for c in stages["ci"]] == [3]
    assert stages["ci"][0]["recipe"]["outcome"] == "would"
    assert {c["number"]: c["automatic"] for c in stages["merged"]} == {8: False, 9: True}, "only this week's"
    assert flow["repos"] == ["acme/App"], "a recipe can only act where the user may write"


@pytest.fixture
def client(tmp_path):
    with Database(tmp_path / "t.db") as db:
        app.state.db, app.state.gh = db, FakeGitHub()
        triggered = []
        app.state.recipes = SimpleNamespace(trigger=lambda: triggered.append(1), status=dict)
        http = TestClient(app, base_url="http://localhost", headers={"X-GitShield-Client": "test"})
        yield SimpleNamespace(http=http, db=db, triggered=triggered)


def put(client, mode, repo="acme/App", recipe="ci_retry"):
    return client.http.put(f"/api/repos/{repo}/recipes/{recipe}", json={"mode": mode}).status_code


def test_a_recipe_must_run_dry_before_it_is_switched_on(client):
    assert put(client, "on") == 409
    assert put(client, "dry") == 200 and put(client, "on") == 200
    assert client.db.recipe_modes() == {"ci_retry": {"acme/App": "on"}}
    assert len(client.triggered) == 2
    assert put(client, "off") == 200 and client.db.recipe_modes() == {}


def test_recipe_names_and_repositories_are_checked(client):
    assert put(client, "dry", repo="ACME/app") == 200
    assert client.db.recipe_modes() == {"ci_retry": {"acme/App": "dry"}}, "stored as GitHub spells it"
    assert put(client, "dry", repo="acme/read") == 403
    assert put(client, "dry", repo="acme/old") == 403
    assert put(client, "dry", repo="acme/unknown") == 403
    assert put(client, "dry", recipe="format_disk") == 422
    assert put(client, "sometimes") == 422
    assert client.http.get("/api/flow").status_code == 200
