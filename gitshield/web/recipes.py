"""Ready-made automations a repository can opt in to, and the background runner that applies them.

A recipe only *plans*: it yields steps that say what it would do and why. The runner decides what
happens with a step. In dry mode it writes "would" to the history and changes nothing; when the
recipe is on it claims the step in the history first and then acts. The history's unique key
(repo, recipe, target, mode) keeps one action from running twice, also after a crash.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from gitshield.core.scanner import Scanner
from gitshield.web import local_repos
from gitshield.web.ci_diagnosis import diagnose
from gitshield.web.config import settings
from gitshield.web.db import Database, now
from gitshield.web.github import MERGE_METHODS, GitHubClient, GitHubError
from gitshield.web.insights import pr_insights
from gitshield.web.local_repos import LocalRepoError
from gitshield.web.poller import Poller
from gitshield.web.review_diff import build_diff
from gitshield.web.review_repo_config import apply_repo_scan_config, load_repo_scan_config

log = logging.getLogger(__name__)

Mode = Literal["dry", "on"]
EXPECTED_ERRORS = (GitHubError, httpx.HTTPError, LocalRepoError)

# REST logins. Only a GitHub App can have the "[bot]" ending: a person may well be called "renovate", which
# is why insights.BOT_AUTHORS, made for labels and holding the bare names too, is not used here.
MERGEABLE_BOTS = {"dependabot[bot]", "renovate[bot]"}
# Failures with the same outcome on every run: trying again only costs CI minutes.
DETERMINISTIC_FAILURES = {"missing-secret-file", "node-version", "peer-conflict", "lockfile", "audit", "compile"}
# GitHub refuses to rerun a workflow later than this after its first run.
RERUN_LIMIT = timedelta(days=30)
# A green result older than this says little about today's main branch.
MAX_CI_AGE = timedelta(days=7)


def _older_than(timestamp: str | None, limit: timedelta) -> bool:
    """An unknown time counts as too old: without it there is no ground to act on."""
    return not timestamp or datetime.now(UTC) - datetime.fromisoformat(timestamp) > limit


@dataclass
class Step:
    """One thing a recipe looked at. ``target`` names its exact state, e.g. ``#12@<head sha>``."""

    target: str
    title: str
    detail: str
    #: act: ready to run. skipped: never for this target. waiting: not yet, look again next round.
    kind: Literal["act", "skipped", "waiting"] = "act"
    pr_number: int | None = None
    #: Does the work and returns what to write in the history.
    act: Callable[[], Awaitable[str]] | None = None


@dataclass
class Context:
    gh: GitHubClient
    repo: str
    mode: Mode
    #: True when the history already has a final answer for a target.
    settled: Callable[[str], bool]

    @property
    def owner_name(self) -> tuple[str, str]:
        owner, name = self.repo.split("/", 1)
        return owner, name


# ---- Recipes ------------------------------------------------------------------------------


async def _scan_findings(gh: GitHubClient, owner: str, name: str, pr: dict[str, Any]) -> int:
    """HIGH and CRITICAL findings of the static scan, after the repository's own ignore rules."""
    files = await gh.list_pull_files(owner, name, pr["number"])
    raw_diff, *_ = build_diff(files, settings.max_diff_chars)
    report = Scanner().scan_diff(Path("."), raw_diff=raw_diff)
    config = await load_repo_scan_config(gh, owner, name, pr)
    findings, *_ = apply_repo_scan_config(report.findings, config)
    return sum(1 for f in findings if f.severity.value in ("HIGH", "CRITICAL"))


async def _foreign_commit(gh: GitHubClient, owner: str, name: str, number: int) -> bool:
    """Whether anyone but the bot may have written a commit. The author name alone is no proof (it
    follows from a freely chosen e-mail address), so GitHub must also have verified the signature."""
    commits = await gh.pull_commits(owner, name, number)
    return not commits or any(
        (c.get("author") or {}).get("login") not in MERGEABLE_BOTS
        or not (c["commit"].get("verification") or {}).get("verified")
        for c in commits)


async def dependency_merge(ctx: Context) -> AsyncIterator[Step]:
    """Merge small dependency updates by Dependabot or Renovate that are green on CI."""
    gh, (owner, name) = ctx.gh, ctx.owner_name
    details = await gh.open_pulls_detail(owner, name, allow_stale=False)
    for p in await gh.list_pulls(owner, name, allow_stale=False):
        number, sha = p["number"], p["head"]["sha"]
        info = pr_insights(details.get(number))
        dep = info["dependency"]
        target = f"#{number}@{sha}"
        if p["user"]["login"] not in MERGEABLE_BOTS or not dep or p.get("draft") or ctx.settled(target):
            continue

        def step(kind: Literal["act", "skipped", "waiting"], detail: str, target: str = target,
                 title: str = p["title"], number: int = number, **extra: Any) -> Step:
            return Step(target, title, detail, kind, number, **extra)

        if dep["change"] not in ("patch", "minor"):
            yield step("skipped", "Büyük sürüm atlaması: kırıcı değişiklik olabilir, sen bakmalısın."
                       if dep["change"] == "major" else "Sürüm farkı başlıktan okunamadı.")
            continue
        if info["ci"] != "success":
            continue  # the CI column already shows this
        pr = await gh.get_pull(owner, name, number)
        if pr["state"] != "open" or pr["head"]["sha"] != sha:
            continue  # moved on since the list was read
        state = pr.get("mergeable_state")
        if state == "blocked":
            yield step("waiting", "Dal koruması engelliyor, örneğin bir onay gerekiyor.")
        elif state == "dirty":
            yield step("waiting", "Ana dalla çakışıyor.")
        elif state == "behind":
            yield step("waiting", "Dal eski: önce güncellenmesi gerekiyor.")
        if state not in ("clean", "has_hooks"):
            continue
        runs = await gh.check_runs(owner, name, sha)
        if _older_than(max((r.get("completed_at") or "" for r in runs), default=""), MAX_CI_AGE):
            yield step("waiting", f"CI sonucu {MAX_CI_AGE.days} günden eski. PR'a \"@dependabot rebase\" yazarsan "
                                  "yeniden çalışır.")
            continue
        if await _foreign_commit(gh, owner, name, number):
            yield step("skipped", "PR'da bota ait olduğu doğrulanamayan commit var.")
            continue
        if findings := await _scan_findings(gh, owner, name, pr):
            yield step("skipped", f"GitShield taraması {findings} yüksek önemli bulgu buldu.")
            continue

        async def merge(number: int = number, sha: str = sha) -> str:
            allowed = await gh.get_repo(owner, name)
            method = next((m for m, field in MERGE_METHODS.items() if allowed.get(field)), "merge")
            await gh.merge_pull(owner, name, number, sha, method)
            return "CI yeşil, tarama temiz. Birleştirildi."

        yield step("act", "CI yeşil, tarama temiz. Birleştirilirdi.", act=merge)
        if ctx.mode == "on":
            return  # one per round: the others were tested against the old main branch


async def ci_retry(ctx: Context) -> AsyncIterator[Step]:
    """Rerun a pull request's failed CI jobs once per commit, if another run could turn out differently."""
    gh, (owner, name) = ctx.gh, ctx.owner_name
    details = await gh.open_pulls_detail(owner, name, allow_stale=False)
    for p in await gh.list_pulls(owner, name, allow_stale=False):
        number, sha = p["number"], p["head"]["sha"]
        target = f"#{number}@{sha}"
        if pr_insights(details.get(number))["ci"] != "failure" or ctx.settled(target):
            continue
        result = await diagnose(gh, owner, name, p)
        if result["pending"] or not result["jobs"]:
            continue  # GitHub cannot rerun a workflow that is still running
        hopeless = next((j for j in result["jobs"] if not j["is_actions"] or j["blame"] in ("base", "outdated")
                         or j.get("pattern") in DETERMINISTIC_FAILURES), None)
        if hopeless:
            yield Step(target, p["title"], f"{hopeless['name']}: {hopeless['title']}. Tekrar denemek çözmez.",
                       "skipped", number)
            continue
        jobs = [await gh.actions_job(owner, name, j["id"]) for j in result["jobs"]]
        if any(_older_than(j.get("started_at"), RERUN_LIMIT) for j in jobs):
            yield Step(target, p["title"], f"CI {RERUN_LIMIT.days} günden önce çalışmış, GitHub artık yeniden "
                                           "başlatmıyor. PR'a yeni commit gerekiyor.", "skipped", number)
            continue

        async def rerun(run_ids: set[int] = {j["run_id"] for j in jobs}, count: int = len(jobs)) -> str:  # noqa: B006, B008
            for run_id in run_ids:
                await gh.rerun_failed_jobs(owner, name, run_id)
            return f"{count} başarısız iş yeniden başlatıldı."

        yield Step(target, p["title"], f"{len(jobs)} başarısız iş yeniden başlatılırdı.", "act", number, rerun)


async def local_update(ctx: Context) -> AsyncIterator[Step]:
    """Fast-forward the clones on this computer that are behind GitHub and have no work of their own."""
    if not settings.projects_dir:
        return
    root = Path(settings.projects_dir)
    for _, folder in await asyncio.to_thread(local_repos.clones_of, root, {ctx.repo.lower()}):
        clone = await asyncio.to_thread(local_repos.fetch, folder)
        if clone["error"]:
            raise LocalRepoError(f"{folder.name}: {clone['error']}")
        if not clone["upstream"] or not clone["behind"]:
            continue
        target = f"{folder.name}@{await asyncio.to_thread(local_repos.upstream_sha, folder)}"
        title = f"{folder.name} ({clone['branch']}), {clone['behind']} commit geride"
        if ctx.settled(target):
            continue
        if clone["changes"]:
            yield Step(target, title, f"Commit edilmemiş {clone['changes']} dosya var, dokunulmadı.", "waiting")
            continue
        if clone["ahead"]:
            yield Step(target, title, f"Gönderilmemiş {clone['ahead']} commit var, dokunulmadı.", "waiting")
            continue

        async def pull(folder: Path = folder, behind: int = clone["behind"]) -> str:
            await asyncio.to_thread(local_repos.pull, folder)
            return f"{behind} commit alındı."

        yield Step(target, title, f"{clone['behind']} commit alınırdı.", act=pull)


RECIPES: dict[str, Callable[[Context], AsyncIterator[Step]]] = {
    "ci_retry": ci_retry,
    "dependency_merge": dependency_merge,
    # Last, so that a merge made in this round reaches the clone in the same round.
    "local_update": local_update,
}


# ---- Runner -------------------------------------------------------------------------------


class RecipeRunner(Poller):
    def __init__(self, db: Database, gh: GitHubClient, interval_sec: int):
        super().__init__(interval_sec)
        self.db = db
        self.gh = gh
        self.busy = False
        self.last_run_at: str | None = None
        #: Problems of the last round, one per repository and recipe.
        self.errors: list[dict[str, str]] = []

    def status(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "interval_sec": self.interval, "busy": self.busy,
                "last_run_at": self.last_run_at, "next_run_in_sec": self.next_run_in_sec(), "errors": self.errors}

    async def tick(self) -> int:
        if self.busy:
            return 0
        self.busy = True
        acted, errors = 0, []
        try:
            modes = self.db.recipe_modes()
            for key in RECIPES:
                for repo in modes.get(key, {}):
                    try:
                        acted += await self._run(key, repo)
                    except EXPECTED_ERRORS as e:
                        errors.append({"repo": repo, "recipe": key, "error": str(e) or type(e).__name__})
                    except Exception as e:  # one broken repository must not stop the others or the loop
                        log.exception("Recipe %s failed for %s", key, repo)
                        errors.append({"repo": repo, "recipe": key, "error": str(e) or type(e).__name__})
        finally:
            self.errors = errors
            self.busy = False
            self.last_run_at = now()
        return acted

    async def _run(self, key: str, repo: str) -> int:
        # Read now: the user may have switched it since the round began.
        mode = self.db.recipe_mode(repo, key)
        if mode not in ("dry", "on"):
            return 0
        ctx = Context(self.gh, repo, "on" if mode == "on" else "dry",
                      lambda target: self.db.recipe_event_settled(repo, key, target, mode))
        acted = 0
        async for step in RECIPES[key](ctx):
            acted += await self._apply(key, repo, mode, step)
        return acted

    async def _apply(self, key: str, repo: str, mode: str, step: Step) -> int:
        def record(outcome: str, detail: str) -> bool:
            return self.db.record_recipe_event(repo, key, step.target, mode, outcome, step.title, detail,
                                               step.pr_number)

        if step.kind != "act":
            record(step.kind, step.detail)
            return 0
        if mode == "dry":
            record("would", step.detail)
            return 0
        # Planning takes seconds: the user may have switched the recipe off meanwhile.
        if self.db.recipe_mode(repo, key) != "on" or not record("running", ""):
            return 0
        assert step.act is not None
        try:
            detail, outcome = await step.act(), "done"
        except EXPECTED_ERRORS as e:
            # Not tried again for this target: the user sees it in the history and decides.
            detail, outcome = str(e) or type(e).__name__, "failed"
        except Exception as e:
            log.exception("Recipe %s could not act on %s %s", key, repo, step.target)
            detail, outcome = str(e) or type(e).__name__, "failed"
        self.db.finish_recipe_event(repo, key, step.target, outcome, detail)
        return int(outcome == "done")
