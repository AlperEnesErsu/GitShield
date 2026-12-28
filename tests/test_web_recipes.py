import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from gitshield.web import recipes
from gitshield.web.config import settings
from gitshield.web.db import Database
from gitshield.web.github import GitHubError
from gitshield.web.recipes import RecipeRunner
from tests.test_web_local import commit, git, pair  # noqa: F401 - pair is a fixture

REPO = "acme/app"
BOT = "dependabot[bot]"
SECRET_PATCH = '@@ -0,0 +1 @@\n+aws_key = "AKIAQYLPMN5HHHFPZAM2"'  # gitshield: ignore


def days_ago(days):
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def signed(login=BOT, verified=True):
    return {"author": {"login": login}, "commit": {"verification": {"verified": verified}}}


class FakeGitHub:
    """One repository; ``add`` puts an open pull request in it."""

    def __init__(self):
        self.pulls, self.nodes, self.state, self.commits, self.patches = [], {}, {}, {}, {}
        self.merged, self.reran = [], []
        self.merge_error = None
        self.ci_at = {}
        self.job_started = days_ago(1)

    def add(self, number, title="Bump httpx from 1.0.0 to 1.0.1", author=BOT, sha=None, ci="SUCCESS",
            state="clean", draft=False, commits=None, ci_days=1, patch="@@ -1 +1 @@\n-httpx==1.0.0\n+httpx==1.0.1"):
        sha = sha or f"sha-{number}"
        self.pulls.append({"number": number, "title": title, "state": "open", "draft": draft,
                           "user": {"login": author}, "head": {"sha": sha}, "base": {"ref": "main"}})
        self.nodes[number] = {
            "number": number, "title": title, "author": {"login": author.removesuffix("[bot]")},
            "commits": {"nodes": [{"commit": {"oid": sha, "statusCheckRollup": {"state": ci} if ci else None}}]}}
        self.state[number] = state
        self.ci_at[sha] = [] if ci_days is None else [{"completed_at": days_ago(ci_days)}, {"completed_at": None}]
        self.commits[number] = commits if commits is not None else [signed()]
        self.patches[number] = patch

    async def list_pulls(self, owner, repo, state="open", allow_stale=True):
        assert not allow_stale, "recipes act on the answer: it must be fresh"
        return [p for p in self.pulls if p["number"] not in self.merged]

    async def open_pulls_detail(self, owner, repo, allow_stale=True):
        assert not allow_stale
        return self.nodes

    async def get_pull(self, owner, repo, number):
        return {**next(p for p in self.pulls if p["number"] == number), "mergeable_state": self.state[number]}

    async def check_runs(self, owner, repo, sha):
        return self.ci_at[sha]

    async def pull_commits(self, owner, repo, number):
        return self.commits[number]

    async def list_pull_files(self, owner, repo, number):
        return [{"filename": "requirements.txt", "status": "modified", "patch": self.patches[number]}]

    async def get_repo(self, owner, repo):
        return {"allow_squash_merge": False, "allow_merge_commit": True}

    async def merge_pull(self, owner, repo, number, sha, method):
        if self.merge_error:
            raise self.merge_error
        self.merged.append(number)
        self.last_merge = (number, sha, method)
        return {"sha": "m"}

    async def actions_job(self, owner, repo, job_id):
        return {"run_id": job_id // 10, "started_at": self.job_started}

    async def rerun_failed_jobs(self, owner, repo, run_id):
        self.reran.append(run_id)


@pytest.fixture
def world(tmp_path):
    with Database(tmp_path / "t.db") as db:
        gh = FakeGitHub()
        yield db, gh, RecipeRunner(db, gh, 60)


def outcomes(db):
    return {(e["target"].split("@")[0], e["mode"]): e["outcome"] for e in db.recipe_events()}


# ---- Dependency merges --------------------------------------------------------------------


def test_nothing_happens_until_a_repository_opts_in(world):
    db, gh, runner = world
    gh.add(1)
    assert asyncio.run(runner.tick()) == 0
    assert gh.merged == [] and db.recipe_events() == []


def test_dry_mode_only_writes_down_what_it_would_do(world):
    db, gh, runner = world
    gh.add(1)
    db.set_recipe_mode(REPO, "dependency_merge", "dry")
    asyncio.run(runner.tick())
    asyncio.run(runner.tick())
    assert gh.merged == []
    assert [(e["pr_number"], e["outcome"]) for e in db.recipe_events()] == [(1, "would")], "written once"


def test_on_merges_the_tested_commit_after_a_dry_run(world):
    db, gh, runner = world
    gh.add(1)
    db.set_recipe_mode(REPO, "dependency_merge", "dry")
    asyncio.run(runner.tick())
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    assert asyncio.run(runner.tick()) == 1
    assert gh.last_merge == (1, "sha-1", "merge"), "locked to the head commit, with an allowed method"
    assert outcomes(db) == {("#1", "dry"): "would", ("#1", "on"): "done"}


def test_one_merge_per_round(world):
    db, gh, runner = world
    gh.add(1)
    gh.add(2)
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    asyncio.run(runner.tick())
    assert gh.merged == [1], "the second one was tested against the old main branch"
    asyncio.run(runner.tick())
    assert gh.merged == [1, 2]


@pytest.mark.parametrize("pull, outcome", [
    ({"title": "Bump httpx from 1.0.0 to 2.0.0"}, "skipped"),
    ({"title": "Bump httpx"}, "skipped"),
    ({"commits": [signed(), signed("mallory")]}, "skipped"),
    ({"commits": [signed(verified=False)]}, "skipped"),
    ({"commits": []}, "skipped"),
    ({"patch": SECRET_PATCH}, "skipped"),
    ({"state": "blocked"}, "waiting"),
    ({"state": "dirty"}, "waiting"),
    ({"state": "behind"}, "waiting"),
    ({"ci_days": 8}, "waiting"),
    ({"ci_days": None}, "waiting"),
    ({"state": "unknown"}, None),
    ({"state": "unstable"}, None),
    ({"ci": "PENDING"}, None),
    ({"ci": "FAILURE"}, None),
    ({"ci": None}, None),
    ({"draft": True}, None),
    ({"author": "someone"}, None),
    ({"author": "renovate"}, None),  # a person may own this name; only an app gets "[bot]"
    ({"commits": [signed("dependabot")]}, "skipped"),
    ({"title": "Refactor the client"}, None),
])
def test_what_is_never_merged(world, pull, outcome):
    db, gh, runner = world
    gh.add(1, **pull)
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    assert asyncio.run(runner.tick()) == 0
    assert gh.merged == []
    assert outcomes(db).get(("#1", "on")) == outcome


def test_a_waiting_pull_request_is_merged_once_it_is_ready(world):
    db, gh, runner = world
    gh.add(1, state="blocked")
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    asyncio.run(runner.tick())
    gh.state[1] = "clean"
    asyncio.run(runner.tick())
    assert gh.merged == [1]
    assert len(db.recipe_events()) == 1, "the waiting entry became the merge"


def test_a_failed_merge_is_reported_and_not_retried(world):
    db, gh, runner = world
    gh.add(1)
    gh.merge_error = GitHubError(405, "Base branch was modified")
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    asyncio.run(runner.tick())
    gh.merge_error = None
    asyncio.run(runner.tick())
    event = db.recipe_events()[0]
    assert gh.merged == [] and event["outcome"] == "failed" and "modified" in event["detail"]


def test_switching_off_during_a_round_stops_the_action(world):
    db, gh, runner = world
    gh.add(1)
    db.set_recipe_mode(REPO, "dependency_merge", "on")

    async def switched_off(owner, repo, number):
        db.set_recipe_mode(REPO, "dependency_merge", "off")
        return [signed()]

    gh.pull_commits = switched_off
    asyncio.run(runner.tick())
    assert gh.merged == []


def test_an_action_cut_off_by_a_shutdown_is_not_repeated(world):
    db, gh, runner = world
    gh.add(1)
    db.set_recipe_mode(REPO, "dependency_merge", "on")
    db.record_recipe_event(REPO, "dependency_merge", "#1@sha-1", "on", "running", "t", pr_number=1)
    db.fail_interrupted_recipes()
    asyncio.run(runner.tick())
    assert gh.merged == [] and outcomes(db) == {("#1", "on"): "failed"}


def test_one_broken_repository_does_not_stop_the_others(world):
    db, gh, runner = world
    gh.add(1)
    real = gh.list_pulls

    async def flaky(owner, repo, **kwargs):
        if repo == "aaa":
            raise GitHubError(500, "boom")
        return await real(owner, repo, **kwargs)

    gh.list_pulls = flaky
    for repo in ("acme/aaa", REPO):
        db.set_recipe_mode(repo, "dependency_merge", "on")
    asyncio.run(runner.tick())
    assert gh.merged == [1]
    assert runner.errors == [{"repo": "acme/aaa", "recipe": "dependency_merge", "error": "boom"}]


# ---- CI retries ---------------------------------------------------------------------------


def job(job_id=101, pattern="test-timeout", blame="unknown", is_actions=True):
    return {"id": job_id, "name": "test", "title": "Testler", "pattern": pattern, "blame": blame,
            "is_actions": is_actions}


def with_diagnosis(monkeypatch, jobs, pending=0):
    calls = []

    async def diagnose(gh, owner, repo, pr):
        calls.append(pr["number"])
        return {"pending": pending, "jobs": jobs}

    monkeypatch.setattr(recipes, "diagnose", diagnose)
    return calls


def test_failed_jobs_are_rerun_once_per_commit(world, monkeypatch):
    db, gh, runner = world
    with_diagnosis(monkeypatch, [job(101), job(102), job(201, "test-failure", "pr")])
    gh.add(1, title="Feature", author="me", ci="FAILURE")
    db.set_recipe_mode(REPO, "ci_retry", "on")
    asyncio.run(runner.tick())
    asyncio.run(runner.tick())
    assert sorted(gh.reran) == [10, 20], "each run once, although two of its jobs failed"

    gh.pulls[0]["head"]["sha"] = "new"
    asyncio.run(runner.tick())
    assert len(gh.reran) == 4, "a new commit gets its own retry"


@pytest.mark.parametrize("hopeless", [
    job(pattern="compile", blame="pr"), job(pattern="lockfile", blame="pr"),
    job(blame="base"), job(blame="outdated"), job(is_actions=False),
])
def test_a_retry_that_cannot_help_is_skipped(world, monkeypatch, hopeless):
    db, gh, runner = world
    calls = with_diagnosis(monkeypatch, [job(), hopeless])
    gh.add(1, title="Feature", author="me", ci="FAILURE")
    db.set_recipe_mode(REPO, "ci_retry", "on")
    asyncio.run(runner.tick())
    asyncio.run(runner.tick())
    assert gh.reran == [] and outcomes(db) == {("#1", "on"): "skipped"}
    assert calls == [1], "the logs are downloaded once, not every round"


def test_a_run_github_no_longer_reruns_is_skipped(world, monkeypatch):
    db, gh, runner = world
    with_diagnosis(monkeypatch, [job()])
    gh.job_started = days_ago(31)
    gh.add(1, title="Feature", author="me", ci="FAILURE")
    db.set_recipe_mode(REPO, "ci_retry", "on")
    asyncio.run(runner.tick())
    assert gh.reran == [] and outcomes(db) == {("#1", "on"): "skipped"}


def test_a_running_workflow_is_left_alone(world, monkeypatch):
    db, gh, runner = world
    with_diagnosis(monkeypatch, [job()], pending=1)
    gh.add(1, title="Feature", author="me", ci="FAILURE")
    db.set_recipe_mode(REPO, "ci_retry", "on")
    asyncio.run(runner.tick())
    assert gh.reran == [] and db.recipe_events() == []


# ---- Local clones -------------------------------------------------------------------------


@pytest.fixture
def clone(world, pair, monkeypatch):  # noqa: F811
    db, _, runner = world
    source, root = pair
    folder = root / "App (Mobile)"
    monkeypatch.setattr(settings, "projects_dir", str(root))
    # The clone's origin is a folder, so say which repository it belongs to.
    monkeypatch.setattr(recipes.local_repos, "github_name", lambda url: REPO if url.strip() else None)
    commit(source, "b.txt", "2")
    return db, runner, folder


def test_a_clean_clone_is_updated(clone):
    db, runner, folder = clone
    db.set_recipe_mode(REPO, "local_update", "dry")
    asyncio.run(runner.tick())
    assert not (folder / "b.txt").exists(), "dry mode leaves the files alone"
    db.set_recipe_mode(REPO, "local_update", "on")
    assert asyncio.run(runner.tick()) == 1
    assert (folder / "b.txt").exists() and runner.errors == []


@pytest.mark.parametrize("own_work", ["uncommitted", "unpushed"])
def test_a_clone_with_own_work_is_not_touched(clone, own_work):
    db, runner, folder = clone
    if own_work == "uncommitted":
        Path(folder / "mine.txt").write_text("x", encoding="utf-8")
    else:
        commit(folder, "mine.txt", "x")
    db.set_recipe_mode(REPO, "local_update", "on")
    asyncio.run(runner.tick())
    assert not (folder / "b.txt").exists() and (folder / "mine.txt").exists()
    assert [e["outcome"] for e in db.recipe_events()] == ["waiting"]
