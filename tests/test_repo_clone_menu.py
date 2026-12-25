"""Tests for the clone menu's list of GitHub repositories."""

import json
import os
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.notes import repo_clone_menu as menu
from src.overlay.notes_display import format_commit_age_suffix, format_progress_bar

GH = """#!/bin/sh
echo "$*" >> "$GH_TEST/calls"
case "$1 $2" in
    "api graphql")
        case "$*" in *after=next*) page=2 ;; *) page=1 ;; esac
        cat "$GH_TEST/page$page" ;;
    "repo list") cat "$GH_TEST/list" ;;
    "repo clone")
        [ -e "$GH_TEST/refuse" ] && echo "fatal: refused" >&2 && exit 1
        printf 'Receiving objects:  45%% (9/20), 1.20 MiB\\rResolving deltas: 100%% (4/4), done.\\n' >&2
        mkdir "$4" ;;
esac
"""


@pytest.fixture
def github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide a stand-in for gh and empty settings.

    Parameters: tmp_path - test folder; monkeypatch - sets the environment.
    Returns: the folder with the answers and the recorded calls.
    """
    print(f"tmp_path={tmp_path} monkeypatch=fixture")
    folder = tmp_path / "github"
    folder.mkdir()
    (folder / "gh").write_text(GH, encoding="utf-8")
    (folder / "gh").chmod(0o755)
    monkeypatch.setenv("GH_TEST", str(folder))
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("KBW_CONFIG_DIR", str(tmp_path / "settings"))
    print(folder)
    return folder


def _remote(name: str, **changes) -> menu.RemoteRepoInfo:
    """Create a repository.

    Parameters: name - its name; changes - fields that differ.
    Returns: the repository.
    """
    print(f"name={name} changes={changes}")
    result = replace(menu.RemoteRepoInfo(name, f"acme/{name}", "acme", False, "main", 100.0, 90.0), **changes)
    print(result)
    return result


def _row(**changes) -> menu.CloneMenuRow:
    """Create a menu row without a local folder.

    Parameters: changes - fields that differ.
    Returns: the row.
    """
    print(f"changes={changes}")
    result = replace(menu.CloneMenuRow(_remote("app"), None, None, (), (), 3600.0, 7200.0), **changes)
    print(result)
    return result


def _page(names: list[str], total: int, cursor: str | None) -> str:
    """Create one answer of GitHub.

    Parameters: names - repositories; total - size of the whole list; cursor - next page, if any.
    Returns: JSON text.
    """
    print(f"names={names} total={total} cursor={cursor}")
    nodes = [
        {"name": name, "nameWithOwner": f"acme/{name}", "isPrivate": True,
         "pushedAt": f"2026-01-0{index + 1}T00:00:00Z", "defaultBranchRef": {"name": "master"}}
        for index, name in enumerate(names)
    ]
    listing = {"totalCount": total, "nodes": nodes, "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}
    result = json.dumps({"data": {"repositoryOwner": {"repositories": listing}}})
    print(result)
    return result


def test_lists_pages_then_uses_the_stored_list(github: Path) -> None:
    """Read all pages once; ask again only when told to.

    Parameters: github - stand-in for gh.
    Returns: None.
    """
    print(f"github={github}")
    (github / "page1").write_text(_page(["one", "two"], 3, "next"))
    (github / "page2").write_text(_page(["three"], 3, None))
    seen: list[menu.CloneFetchProgress] = []
    repos = menu.list_owner_repos("@acme", on_progress=seen.append)
    assert [repo.name for repo in repos] == ["two", "one", "three"]
    assert repos[0].is_private and repos[0].default_branch == "master"
    assert [(item.phase, item.percent, item.found) for item in seen] == [
        ("connect", 5, 0), ("page", 63, 2), ("page", 90, 3), ("done", 100, 3)]
    calls = (github / "calls").read_text()
    assert calls.count("api graphql") == 2 and "login=acme" in calls

    seen.clear()
    assert menu.list_owner_repos("ACME", on_progress=seen.append) == repos
    assert [(item.phase, item.from_cache) for item in seen] == [("cache", True)]
    assert seen[0].cache_age_seconds < 60
    assert (github / "calls").read_text() == calls
    stored, fetched = menu.read_stored_repos(["acme", "nobody"])
    assert stored == repos and abs(time.time() - fetched) < 60
    assert menu.read_stored_repos(["nobody"]) is None

    menu.list_owner_repos("acme", force_refresh=True)
    assert (github / "calls").read_text() != calls
    print(None)


def test_an_incomplete_list_keeps_the_stored_one(github: Path) -> None:
    """Show what arrived, but never store half a list.

    Parameters: github - stand-in for gh.
    Returns: None.
    """
    print(f"github={github}")
    (github / "page1").write_text(_page(["one", "two"], 2, None))
    whole = menu.list_owner_repos("acme")
    (github / "page1").write_text(_page(["one"], 2, "next"))
    assert [repo.name for repo in menu.list_owner_repos("acme", force_refresh=True)] == ["one"]
    assert menu.read_stored_repos(["acme"])[0] == whole
    (github / "page1").unlink()
    assert menu.list_owner_repos("acme", force_refresh=True) == []
    assert menu.read_stored_repos(["acme"])[0] == whole
    print(None)


def test_falls_back_to_the_plain_command_and_merges_owners(github: Path) -> None:
    """Use `gh repo list` when the first page fails; list shared repositories once.

    Parameters: github - stand-in for gh.
    Returns: None.
    """
    print(f"github={github}")
    (github / "list").write_text('[{"name": "app", "nameWithOwner": "acme/app", "isPrivate": false}]')
    seen: list[menu.CloneFetchProgress] = []
    repos = menu.list_owners_repos(["acme", "@ACME", "other"], on_progress=seen.append)
    assert repos == [_remote("app", pushed_at=None, primary_committed_at=None)]
    phases = [item.phase for item in seen]
    assert phases == ["start", "connect", "cli", "done"] * 2
    assert seen[4].message == "owner 2/2: other" and seen[4].percent == 50
    print(None)


def test_plans_and_clones(github: Path, tmp_path: Path) -> None:
    """Clone what is missing, report progress and explain a failure.

    Parameters: github - stand-in for gh; tmp_path - test folder.
    Returns: None.
    """
    print(f"github={github} tmp_path={tmp_path}")
    root = tmp_path / "projects"
    (root / "present" / ".git").mkdir(parents=True)
    linked = SimpleNamespace(id="p", name="Linked", path=str(root / "present"))
    remotes = [_remote("present"), _remote("new", default_branch="master", pushed_at=50.0)]
    rows = menu.build_clone_menu_rows(remotes, projects_root=root, projects=[linked], now=200.0)
    assert [(row.is_local, row.linked_project_names, row.activity_age_seconds) for row in rows] == [
        (True, ("Linked",), 100.0), (False, (), 150.0)]
    plan = menu.plan_clones(rows, root)
    assert [item.action for item in plan] == ["skip", "clone"]
    assert menu.plan_clones([], root) == []
    assert menu.clone_repo_primary_branch(plan[0]) == (True, "already present")
    assert not (github / "calls").exists()

    (github / "refuse").touch()
    assert menu.clone_repo_primary_branch(plan[1]) == (False, "fatal: refused")
    (github / "refuse").unlink()
    seen: list[menu.GitCloneProgress] = []
    assert menu.clone_repo_primary_branch(plan[1], on_progress=seen.append) == (True, "cloned master")
    assert [(item.percent, item.stage, item.detail) for item in seen] == [
        (45, "Receiving objects", "9/20, 1.20 MiB"), (100, "Resolving deltas", "4/4"), (100, "Done", "master")]
    call = (github / "calls").read_text().splitlines()[-1]
    assert call == f"repo clone acme/new {root / 'new'} -- --progress --branch master --single-branch"
    print(None)


def test_remembers_owners(github: Path) -> None:
    """Save favourites and the last owner.

    Parameters: github - provides empty settings.
    Returns: None.
    """
    print(f"github={github}")
    assert menu.normalize_owner(None) == menu.read_last_owner() == menu.DEFAULT_OWNER
    assert menu.normalize_owner("https://github.com/acme/app") == "acme"
    assert menu.add_favourite_owner("@acme") == menu.add_favourite_owner("ACME") == ["acme"]
    assert menu.write_last_owner("other/app") == menu.read_last_owner() == "other"
    assert menu.read_favourite_owners() == ["acme"]
    assert menu.remove_favourite_owner("Acme") == []
    print(None)


def test_formats_rows() -> None:
    """Show the state and ages of a repository without repeating an equal age.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    hour = format_commit_age_suffix(3600.0)
    assert menu.format_clone_row_label(_row(), selected=True, marked=True) == (
        f"▶ ☑ acme/app [need clone]{hour} · main 2h")
    assert menu.format_row_age_suffixes(_row(primary_age_seconds=3700.0)) == f"{hour} · main"
    assert menu.format_row_age_suffixes(_row(primary_age_seconds=None)) == hour
    assert menu.format_row_age_suffixes(_row(activity_age_seconds=None, primary_age_seconds=3600.0)) == f"{hour} · main"
    assert menu.format_row_age_suffixes(_row(activity_age_seconds=None, primary_age_seconds=None)) == ""
    local = _row(local_path="/x/app", local_relative="app")
    assert menu.format_status_markers(local) == " [✓disk · not linked]"
    linked = replace(local, linked_project_ids=("1", "2", "3"), linked_project_names=("A", "B", "C"))
    assert menu.format_status_markers(linked) == " [✓disk · linked:A, B +1]"
    assert menu.format_clone_row_label(_row(repo=_remote("app", is_private=True))).startswith("    🔒 acme/app")
    print(None)


def test_formats_progress_and_names() -> None:
    """Show progress and suggest project names.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    progress = menu.CloneFetchProgress("page", "found 12", found=12, total=40, percent=34)
    assert menu.format_clone_fetch_progress_line(progress) == f"   {format_progress_bar(34, width=12)}  12/40  found 12"
    assert "  …  " in menu.format_clone_fetch_progress_line(menu.CloneFetchProgress("start", "wait"))
    assert menu.format_git_progress_bar(50, width=10) == format_progress_bar(50, width=10)
    percents = [menu.overall_clone_percent(repo_index=index, repo_count=2, stage_percent=50) for index in (0, 1, 9)]
    assert percents == [25, 75, 75]
    assert menu.suggest_project_name("phrase_automation") == "Phrase Automation"
    assert menu.suggest_project_label("phrase_automation") == "PA"
    print(None)
