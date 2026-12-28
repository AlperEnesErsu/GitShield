"""State of the git clones on this computer, matched to GitHub repositories by their origin URL.

Only direct subfolders of ``GITSHIELD_PROJECTS_DIR`` are read. The two actions are the safe ones:
``git fetch`` (never touches files) and ``git pull --ff-only`` (refuses when histories diverged or
when it would overwrite uncommitted work).
"""

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STATUS_TIMEOUT_SEC = 20
NETWORK_TIMEOUT_SEC = 90
WORKERS = 8

_GITHUB_REMOTE = re.compile(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", re.IGNORECASE)


class LocalRepoError(Exception):
    pass


def github_name(remote: str) -> str | None:
    """'https://github.com/a/b.git' or 'git@github.com:a/b' -> 'a/b'."""
    match = _GITHUB_REMOTE.search(remote.strip())
    return f"{match[1]}/{match[2]}" if match else None


def _git(folder: Path, *args: str, timeout: int = STATUS_TIMEOUT_SEC) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "GIT_OPTIONAL_LOCKS": "0",  # a status read must not get in the way of the user's own git
        "GIT_TERMINAL_PROMPT": "0",  # fail instead of waiting for a password nobody can type
        "GCM_INTERACTIVE": "never",
        "LC_ALL": "C",
    }
    try:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args], cwd=folder, env=env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        raise LocalRepoError(f"git {args[0]} {timeout} saniyede bitmedi.") from e
    except OSError as e:
        raise LocalRepoError(f"git çalıştırılamadı: {e}") from e


def parse_status(text: str) -> dict[str, Any]:
    """Read ``git status --porcelain=v2 --branch``."""
    state: dict[str, Any] = {"branch": None, "upstream": None, "ahead": 0, "behind": 0, "changes": 0}
    for line in text.splitlines():
        if line.startswith("# branch.head "):
            head = line.removeprefix("# branch.head ")
            state["branch"] = None if head == "(detached)" else head
        elif line.startswith("# branch.upstream "):
            state["upstream"] = line.removeprefix("# branch.upstream ")
        elif line.startswith("# branch.ab "):
            ahead, behind = line.removeprefix("# branch.ab ").split()
            state["ahead"], state["behind"] = int(ahead), -int(behind)
        elif line and not line.startswith("#"):
            state["changes"] += 1
    return state


def _fetched_at(folder: Path) -> str | None:
    try:
        mtime = (folder / ".git" / "FETCH_HEAD").stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(mtime, UTC).isoformat()


def read_clone(folder: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"folder": folder.name, "path": str(folder), "repo": None, "branch": None,
                            "upstream": None, "ahead": 0, "behind": 0, "changes": 0,
                            "fetched_at": _fetched_at(folder), "error": None}
    try:
        info["repo"] = github_name(_git(folder, "config", "--get", "remote.origin.url").stdout)
        status = _git(folder, "status", "--porcelain=v2", "--branch")
        if status.returncode:
            raise LocalRepoError(_reason(status))
        info.update(parse_status(status.stdout))
    except LocalRepoError as e:
        info["error"] = str(e)
    return info


def _reason(result: subprocess.CompletedProcess[str]) -> str:
    lines = [line for line in (result.stderr or result.stdout).splitlines() if line.strip()]
    decisive = [line for line in lines if line.startswith(("fatal:", "error:"))]
    return (decisive or lines or [f"git {result.returncode} koduyla bitti"])[0]


def clones(root: Path) -> list[Path]:
    """Direct subfolders of ``root`` that are git working copies (``.git`` is a file in worktrees)."""
    try:
        return sorted((d for d in root.iterdir() if (d / ".git").exists()), key=lambda d: d.name.lower())
    except OSError as e:
        raise LocalRepoError(f"{root} okunamadı: {e.strerror or e}") from e


def scan(root: Path) -> list[dict[str, Any]]:
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(read_clone, clones(root)))


def find_clone(root: Path, name: str) -> Path:
    """``name`` comes from a request: it must be one of the listed folders, never a path."""
    for folder in clones(root):
        if folder.name == name:
            return folder
    raise LocalRepoError(f"{name} klasörü bulunamadı.")


def clones_of(root: Path, repos: set[str]) -> list[tuple[str, Path]]:
    """(lower-case full name, folder) of the clones that belong to ``repos`` (lower-case full names)."""
    def name(folder: Path) -> str:
        return (github_name(_git(folder, "config", "--get", "remote.origin.url").stdout) or "").lower()

    folders = clones(root)
    with ThreadPoolExecutor(WORKERS) as pool:
        return [(n, f) for n, f in zip(pool.map(name, folders), folders, strict=True) if n in repos]


def fetch(folder: Path) -> dict[str, Any]:
    """Ask GitHub what is new, then read the clone. Only remote-tracking refs change, never files."""
    try:
        result = _git(folder, "fetch", "--quiet", "origin", timeout=NETWORK_TIMEOUT_SEC)
        if result.returncode:
            raise LocalRepoError(_reason(result))
    except LocalRepoError as e:
        return {**read_clone(folder), "error": str(e)}
    return read_clone(folder)


def fetch_all(root: Path, repos: set[str]) -> list[dict[str, Any]]:
    """Fetch the clones of ``repos`` (lower-case full names), then read every clone again."""
    def one(folder: Path) -> dict[str, Any]:
        info = read_clone(folder)
        return fetch(folder) if (info["repo"] or "").lower() in repos else info

    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(one, clones(root)))


def upstream_sha(folder: Path) -> str:
    result = _git(folder, "rev-parse", "@{upstream}")
    if result.returncode:
        raise LocalRepoError(_reason(result))
    return result.stdout.strip()


def pull(folder: Path) -> dict[str, Any]:
    before = read_clone(folder)
    if not before["upstream"]:
        raise LocalRepoError("Bu dalın GitHub'da karşılığı yok.")
    result = _git(folder, "pull", "--ff-only", "--quiet", timeout=NETWORK_TIMEOUT_SEC)
    if result.returncode:
        text = result.stderr.lower()
        if "would be overwritten" in text:
            raise LocalRepoError("Commit edilmemiş değişiklikler gelen dosyalarla çakışıyor. Önce onları commit et.")
        if "not possible to fast-forward" in text or "diverging" in text:
            raise LocalRepoError("Yerel dal ile GitHub ayrışmış. Elle birleştirmen gerekiyor.")
        raise LocalRepoError(_reason(result))
    return read_clone(folder)
