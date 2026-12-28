import subprocess

import pytest

pytest.importorskip("fastapi")

from gitshield.web import local_repos
from gitshield.web.local_repos import (
    LocalRepoError,
    find_clone,
    github_name,
    parse_status,
    pull,
    scan,
)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                   cwd=cwd, check=True, capture_output=True)


def commit(cwd, name, text):
    (cwd / name).write_text(text, encoding="utf-8")
    git(cwd, "add", ".")
    git(cwd, "commit", "-m", name)


@pytest.fixture
def pair(tmp_path):
    """A source repository and a clone of it inside the projects folder."""
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-b", "main")
    commit(source, "a.txt", "1")
    root = tmp_path / "projects"
    root.mkdir()
    git(root, "clone", str(source), "App (Mobile)")
    (root / "not-a-repo").mkdir()
    return source, root


@pytest.mark.parametrize("url, name", [
    ("https://github.com/acme/app.git\n", "acme/app"),
    ("https://github.com/acme/app", "acme/app"),
    ("https://user@github.com/acme/site.net.git", "acme/site.net"),
    ("git@github.com:acme/app-.git", "acme/app-"),
    ("https://gitlab.com/acme/app.git", None),
    ("", None),
])
def test_github_name(url, name):
    assert github_name(url) == name


def test_parse_status():
    text = ("# branch.oid abc\n# branch.head feat/x\n# branch.upstream origin/feat/x\n# branch.ab +2 -39\n"
            "1 .M N... 100644 100644 100644 a a f.py\n? new.txt\n")
    assert parse_status(text) == {"branch": "feat/x", "upstream": "origin/feat/x", "ahead": 2, "behind": 39,
                                  "changes": 2}
    assert parse_status("# branch.head (detached)\n")["branch"] is None


def test_scan_lists_only_clones_and_counts_changes(pair):
    _, root = pair
    (root / "App (Mobile)" / "new.txt").write_text("x", encoding="utf-8")
    [clone] = scan(root)
    assert (clone["folder"], clone["branch"], clone["changes"], clone["error"]) == ("App (Mobile)", "main", 1, None)


def test_pull_fast_forwards_and_keeps_uncommitted_work(pair):
    source, root = pair
    clone = root / "App (Mobile)"
    (clone / "mine.txt").write_text("uncommitted", encoding="utf-8")
    commit(source, "b.txt", "2")
    after = pull(clone)
    assert (after["behind"], after["changes"]) == (0, 1)
    assert (clone / "b.txt").exists() and (clone / "mine.txt").read_text(encoding="utf-8") == "uncommitted"


def test_pull_refuses_to_overwrite_uncommitted_work(pair):
    source, root = pair
    clone = root / "App (Mobile)"
    (clone / "a.txt").write_text("my edit", encoding="utf-8")
    commit(source, "a.txt", "theirs")
    with pytest.raises(LocalRepoError, match="çakışıyor"):
        pull(clone)
    assert (clone / "a.txt").read_text(encoding="utf-8") == "my edit"


def test_pull_refuses_diverged_history(pair):
    source, root = pair
    clone = root / "App (Mobile)"
    commit(source, "b.txt", "2")
    commit(clone, "c.txt", "3")
    with pytest.raises(LocalRepoError, match="ayrışmış"):
        pull(clone)


def test_fetch_all_only_contacts_listed_repositories(pair, monkeypatch):
    source, root = pair
    commit(source, "b.txt", "2")
    assert local_repos.fetch_all(root, set())[0]["behind"] == 0
    monkeypatch.setattr(local_repos, "github_name", lambda url: "Acme/App")
    assert local_repos.fetch_all(root, {"acme/app"})[0]["behind"] == 1


@pytest.mark.parametrize("name", ["..", "../source", "not-a-repo", ""])
def test_folder_must_be_a_listed_clone(pair, name):
    with pytest.raises(LocalRepoError):
        find_clone(pair[1], name)
