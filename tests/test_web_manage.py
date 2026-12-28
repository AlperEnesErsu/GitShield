import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from gitshield.web.app import app
from gitshield.web.config import settings
from gitshield.web.github import GitHubClient

HEADERS = {"X-GitShield-Client": "test"}
ISSUE = {"number": 7, "title": "T", "html_url": "https://x/7", "state": "open", "user": None, "comments": 1,
         "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
         "labels": [{"name": "bug", "color": "ff0000", "id": 1}], "assignees": [{"login": "me"}], "body": None}


def pull(**changes):
    return {"number": 3, "state": "open", "merged": False,
            "head": {"sha": "abcdef1234", "ref": "feat/x", "repo": {"full_name": "acme/app"}},
            "base": {"ref": "main", "repo": {"default_branch": "main"}}, **changes}


@pytest.fixture
def github():
    """The API wired to a fake GitHub: ``routes`` maps (method, path) to (status, json)."""
    calls, routes = [], {}

    def handler(request):
        key = (request.method, request.url.path)
        calls.append((*key, json.loads(request.content) if request.content else None))
        status, body = routes.get(key, (404, {"message": f"no route {key}"}))
        return httpx.Response(status, json=body)

    gh = GitHubClient(token="t", base_url="https://api.github.test")
    gh._client = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))
    app.state.gh = gh
    client = TestClient(app, base_url="http://localhost", headers=HEADERS)
    writes = lambda: [c for c in calls if c[0] != "GET"]  # noqa: E731
    return SimpleNamespace(client=client, routes=routes, writes=writes, gh=gh)


def merge(github, **body):
    return github.client.post("/api/repos/acme/app/pulls/3/merge",
                              json={"sha": "abcdef1234", "method": "squash", "delete_branch": True, **body})


def test_merge_uses_the_commit_the_user_saw_and_deletes_the_branch(github):
    github.routes[("GET", "/repos/acme/app/pulls/3")] = (200, pull())
    github.routes[("PUT", "/repos/acme/app/pulls/3/merge")] = (200, {"sha": "m1", "merged": True})
    github.routes[("DELETE", "/repos/acme/app/git/refs/heads/feat/x")] = (200, {})
    resp = merge(github)
    assert resp.status_code == 200 and resp.json()["branch_deleted"] is True
    assert github.writes()[0] == ("PUT", "/repos/acme/app/pulls/3/merge",
                                  {"sha": "abcdef1234", "merge_method": "squash"})


def test_merge_is_refused_when_new_commits_arrived(github):
    github.routes[("GET", "/repos/acme/app/pulls/3")] = (200, pull())
    assert merge(github, sha="0000000").status_code == 409
    assert github.writes() == []


def test_closed_pull_is_not_merged(github):
    github.routes[("GET", "/repos/acme/app/pulls/3")] = (200, pull(state="closed"))
    assert merge(github).status_code == 409
    assert github.writes() == []


@pytest.mark.parametrize("head", [
    {"sha": "abcdef1234", "ref": "feat/x", "repo": {"full_name": "someone/app"}},
    {"sha": "abcdef1234", "ref": "feat/x", "repo": None},
    {"sha": "abcdef1234", "ref": "main", "repo": {"full_name": "acme/app"}},
])
def test_fork_and_default_branches_are_never_deleted(github, head):
    base = {"ref": "release", "repo": {"default_branch": "main"}}
    github.routes[("GET", "/repos/acme/app/pulls/3")] = (200, pull(head=head, base=base))
    github.routes[("PUT", "/repos/acme/app/pulls/3/merge")] = (200, {"sha": "m1"})
    assert merge(github).json()["branch_deleted"] is False
    assert [w[0] for w in github.writes()] == ["PUT"]


def test_merge_stands_when_the_branch_cannot_be_deleted(github):
    github.routes[("GET", "/repos/acme/app/pulls/3")] = (200, pull())
    github.routes[("PUT", "/repos/acme/app/pulls/3/merge")] = (200, {"sha": "m1"})
    github.routes[("DELETE", "/repos/acme/app/git/refs/heads/feat/x")] = (403, {"message": "protected"})
    body = merge(github).json()
    assert body["merged"] is True and body["branch_deleted"] is False and body["branch_error"] == "protected"


def test_issue_create_read_update_comment(github):
    comment = {"id": 1, "user": {"login": "me", "avatar_url": "a"}, "body": "hi",
               "created_at": "2026-01-01T00:00:00Z", "html_url": "https://x/c"}
    base = "/repos/acme/app/issues"
    github.routes.update({
        ("POST", base): (201, ISSUE), ("GET", f"{base}/7"): (200, ISSUE),
        ("GET", f"{base}/7/comments"): (200, [comment]), ("POST", f"{base}/7/comments"): (201, comment),
        ("PATCH", f"{base}/7"): (200, {**ISSUE, "state": "closed"}),
    })
    api, c = f"/api{base}", github.client
    assert c.post(api, json={"title": "T", "labels": ["bug"], "assignees": ["me"]}).status_code == 201
    detail = c.get(f"{api}/7").json()
    assert detail["author"] == "ghost" and detail["body"] == "" and detail["thread"][0]["body"] == "hi"
    closed = c.patch(f"{api}/7", json={"state": "closed", "state_reason": "not_planned"})
    assert closed.json()["state"] == "closed"
    assert c.post(f"{api}/7/comments", json={"body": "hi"}).status_code == 201
    assert [w[2] for w in github.writes()] == [
        {"title": "T", "body": "", "labels": ["bug"], "assignees": ["me"]},
        {"state": "closed", "state_reason": "not_planned"}, {"body": "hi"}]


@pytest.mark.parametrize("method, path, body", [
    ("POST", "/api/repos/acme/app/issues", {"title": ""}),
    ("PATCH", "/api/repos/acme/app/issues/7", {}),
    ("PATCH", "/api/repos/acme/app/issues/7", {"state": "deleted"}),
    ("PATCH", "/api/repos/acme/app", {}),
    ("POST", "/api/repos/acme/app/pulls/3/state", {"state": "merged"}),
])
def test_bad_input_never_reaches_github(github, method, path, body):
    assert github.client.request(method, path, json=body).status_code == 422
    assert github.writes() == []


def test_archiving_shows_in_the_cached_list_at_once(github):
    github.gh.seed_repos({"login": "me", "repos": [{"nameWithOwner": "acme/app", "isArchived": False}]})
    github.routes[("PATCH", "/repos/acme/app")] = (200, {"description": "d", "homepage": None, "archived": True})
    assert github.client.patch("/api/repos/acme/app", json={"archived": True}).json()["archived"] is True
    assert github.gh._repo_cache[1]["repos"][0]["isArchived"] is True
    assert github.gh.repos_stale()


def test_options_follow_permissions(github):
    repo = {"archived": False, "has_issues": True, "allow_squash_merge": True, "allow_merge_commit": False,
            "allow_rebase_merge": True, "permissions": {"push": True, "admin": False}}
    github.routes.update({("GET", "/repos/acme/app"): (200, repo), ("GET", "/repos/acme/app/labels"): (200, []),
                          ("GET", "/repos/acme/app/assignees"): (200, [{"login": "me"}])})
    options = github.client.get("/api/repos/acme/app/options").json()
    assert options["merge_methods"] == ["squash", "rebase"]
    assert (options["can_push"], options["can_admin"], options["assignees"]) == (True, False, ["me"])


def test_local_status_is_off_without_a_projects_folder(github, monkeypatch):
    monkeypatch.setattr(settings, "projects_dir", "")
    assert github.client.get("/api/local").json() == {"enabled": False, "root": None, "clones": []}
    assert github.client.post("/api/local/fetch").status_code == 409


def test_local_pull_reports_the_reason(github, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "projects_dir", str(tmp_path))
    resp = github.client.post("/api/local/nope/pull")
    assert resp.status_code == 409 and "bulunamadı" in resp.json()["detail"]


def test_pulse_covers_private_repos_and_never_reports_unknown_as_zero(github):
    recent = datetime.now(UTC).isoformat()
    old = (datetime.now(UTC) - timedelta(days=200)).isoformat()
    github.gh._repo_cache = (float("inf"), {"login": "me", "repos": [
        {"nameWithOwner": f"acme/{name}", "isPrivate": name == "private", "pushedAt": pushed}
        for name, pushed in [("private", recent), ("pending", recent), ("refused", recent), ("old", old), ("empty", None)]]})
    github.routes.update({
        ("GET", "/repos/acme/private/stats/participation"): (200, {"all": list(range(52)), "owner": [0] * 52}),
        ("GET", "/repos/acme/pending/stats/participation"): (202, {}),
        ("GET", "/repos/acme/refused/stats/participation"): (403, {"message": "no"}),
    })
    body = github.client.get("/api/pulse").json()
    assert body["repos"] == {"acme/private": list(range(40, 52)), "acme/old": [0] * 12, "acme/empty": [0] * 12}
    assert body["missing"] == ["acme/pending", "acme/refused"]
    # Twelve 7-day windows, the last one ending today.
    assert len(body["weeks"]) == 12
    assert body["weeks"][-1] == (datetime.now(UTC) - timedelta(days=6)).date().isoformat()
