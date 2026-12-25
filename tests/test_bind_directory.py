"""Tests for ``kbw-shortcuts bind`` - config append and prefix validation."""

from __future__ import annotations

import json
import subprocess

import pytest

from src import shortcut_tool
from src.hotkey.config_loader import HotkeyConfigLoader



def bind_directory(sequence, path, config_path, *, no_restart, replace=False, auto_commit=False):
    """Run the native program; every test must leave the service alone.

    Parameters: sequence - keys; path - folder; config_path - file to change; no_restart - must be True;
        replace - overwrite an existing shortcut; auto_commit - commit the file.
    Returns: the exit status.
    """
    print(f"sequence={sequence} path={path} replace={replace} auto_commit={auto_commit}")
    assert no_restart
    options = ["--no-restart", *(["--replace"] if replace else []), *([] if auto_commit else ["--no-auto-commit"])]
    result = shortcut_tool.bind_directory(sequence, path, config_path, *options)
    print(result)
    return result


def _minimal_config(bindings: list[dict] | None = None) -> dict:
    return {
        "section_keycodes": ["KEY_GRAVE"],
        "section_chars": ["`", "§"],
        "bindings": bindings or [],
    }


def test_bind_directory_appends_binding(tmp_path):
    """A valid sequence appends a change_directory binding with empty description."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()

    assert (
        bind_directory("loqw", str(target), config_path, no_restart=True) == 0
    )

    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data["bindings"] == [
        {
            "sequence": "loqw",
            "description": "Open example directory",
            "action": "change_directory",
            "path": str(target),
        }
    ]


def test_bind_directory_rejects_empty_sequence(tmp_path):
    """Empty shorthand is rejected without mutating the config file."""
    config_path = tmp_path / "default.json"
    original = _minimal_config([{"sequence": "pa", "action": "change_directory", "path": "/tmp"}])
    config_path.write_text(json.dumps(original), encoding="utf-8")

    assert bind_directory("", str(tmp_path), config_path, no_restart=True) == 1
    assert json.loads(config_path.read_text(encoding="utf-8")) == original


def test_bind_directory_rejects_duplicate_sequence(tmp_path):
    """An exact duplicate sequence is rejected without mutating the file."""
    config_path = tmp_path / "default.json"
    original = _minimal_config(
        [{"sequence": "loqw", "description": "x", "action": "change_directory", "path": "/tmp"}]
    )
    config_path.write_text(json.dumps(original), encoding="utf-8")

    assert bind_directory("loqw", str(tmp_path), config_path, no_restart=True) == 1
    assert json.loads(config_path.read_text(encoding="utf-8")) == original


def test_bind_directory_rejects_duplicate_path(tmp_path):
    """Binding a path already bound to another sequence is rejected by default."""
    target = tmp_path / "shared"
    target.mkdir()
    config_path = tmp_path / "default.json"
    original = _minimal_config(
        [
            {
                "sequence": "abc",
                "description": "x",
                "action": "change_directory",
                "path": str(target),
            }
        ]
    )
    config_path.write_text(json.dumps(original), encoding="utf-8")

    assert bind_directory("xyz", str(target), config_path, no_restart=True) == 1
    assert json.loads(config_path.read_text(encoding="utf-8")) == original


def test_bind_directory_replace_overwrites_duplicate_path(tmp_path):
    """replace=True removes an existing binding for the same path before appending."""
    target = tmp_path / "shared"
    target.mkdir()
    config_path = tmp_path / "default.json"
    config_path.write_text(
        json.dumps(
            _minimal_config(
                [
                    {
                        "sequence": "abc",
                        "description": "old",
                        "action": "change_directory",
                        "path": str(target),
                    }
                ]
            )
        ),
        encoding="utf-8",
    )

    assert (
        bind_directory(
            "xyz",
            str(target),
            config_path,
            no_restart=True,
            replace=True,
        )
        == 0
    )

    bindings = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    assert len(bindings) == 1
    assert bindings[0]["sequence"] == "xyz"
    assert bindings[0]["path"] == str(target)


def test_bind_directory_replace_removes_old_entry_and_appends_new(tmp_path):
    """With replace=True, an exact duplicate is overwritten with the new path."""
    config_path = tmp_path / "default.json"
    config_path.write_text(
        json.dumps(
            _minimal_config(
                [
                    {
                        "sequence": "loqw",
                        "description": "old",
                        "action": "change_directory",
                        "path": "/tmp/old",
                    }
                ]
            )
        ),
        encoding="utf-8",
    )
    target = tmp_path / "new"
    target.mkdir()

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            replace=True,
        )
        == 0
    )

    bindings = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    assert len(bindings) == 1
    assert bindings[0]["sequence"] == "loqw"
    assert bindings[0]["path"] == str(target)
    assert bindings[0]["description"] == "Open new directory"


def test_bind_directory_replace_without_duplicate_appends_normally(tmp_path):
    """replace=True has no effect when the sequence is not already present."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            replace=True,
        )
        == 0
    )
    bindings = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    assert len(bindings) == 1
    assert bindings[0]["sequence"] == "loqw"


def test_bind_directory_replace_rejects_prefix_conflict(tmp_path):
    """replace=True still rejects prefix conflicts that are not the replaced key."""
    config_path = tmp_path / "default.json"
    config_path.write_text(
        json.dumps(
            _minimal_config(
                [{"sequence": "lo", "description": "x", "action": "change_directory", "path": "/tmp"}]
            )
        ),
        encoding="utf-8",
    )
    original = json.loads(config_path.read_text(encoding="utf-8"))

    assert (
        bind_directory(
            "loqw",
            str(tmp_path),
            config_path,
            no_restart=True,
            replace=True,
        )
        == 1
    )
    assert json.loads(config_path.read_text(encoding="utf-8")) == original


def test_bind_directory_rejects_prefix_conflict(tmp_path):
    """Prefix conflicts against merged bindings reject the write."""
    config_path = tmp_path / "default.json"
    original = _minimal_config(
        [{"sequence": "lo", "description": "x", "action": "change_directory", "path": "/tmp"}]
    )
    config_path.write_text(json.dumps(original), encoding="utf-8")

    assert bind_directory("loqw", str(tmp_path), config_path, no_restart=True) == 1
    assert json.loads(config_path.read_text(encoding="utf-8")) == original


def test_reloaded_config_contains_new_binding(tmp_path):
    """HotkeyConfigLoader.load sees the new binding after a successful save."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()

    assert bind_directory("loqw", str(target), config_path, no_restart=True) == 0

    saved = json.loads(config_path.read_text(encoding="utf-8"))["bindings"][0]
    assert saved["description"] == "Open example directory"

    config = HotkeyConfigLoader(projects_root=tmp_path / "projects").load(str(config_path))
    match = next(binding for binding in config.bindings if binding.sequence == "loqw")
    assert match.action == "change_directory"
    assert match.path == str(target)


def test_two_new_shortcuts_are_both_kept(tmp_path):
    """Saving a second shortcut leaves the first in place.

    Parameters: tmp_path - isolated files. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    for sequence in ("aaa", "bbb"):
        (tmp_path / sequence).mkdir()
        assert bind_directory(sequence, str(tmp_path / sequence), config_path, no_restart=True) == 0
    saved = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    assert [entry["sequence"] for entry in saved] == ["aaa", "bbb"]
    print(None)


def test_missing_config_starts_from_the_defaults(tmp_path):
    """A first shortcut creates the file with the basic shortcuts and itself.

    Parameters: tmp_path - isolated files. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    config_path = tmp_path / "new.json"
    assert bind_directory("loqw", str(tmp_path), config_path, no_restart=True) == 0
    saved = json.loads(config_path.read_text(encoding="utf-8"))["bindings"]
    assert [entry["sequence"] for entry in saved] == ["w", "pa", "tn", "loqw"]
    print(None)


def test_damaged_config_is_never_overwritten(tmp_path):
    """A syntax error keeps the user's shortcuts instead of replacing them with defaults.

    Parameters: tmp_path - isolated files. Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    config_path = tmp_path / "default.json"
    config_path.write_text('{"bindings": [{"sequence": "mine"},]}', encoding="utf-8")
    assert bind_directory("loqw", str(tmp_path), config_path, no_restart=True) == 2
    assert config_path.read_text(encoding="utf-8") == '{"bindings": [{"sequence": "mine"},]}'
    print(None)


@pytest.fixture
def repo(tmp_path):
    """Create a repository with a committed configuration and another staged file.

    Parameters: tmp_path - isolated files. Returns: the repository folder.
    """
    print(f"tmp_path={tmp_path}")
    result = tmp_path / "repo"
    (result / "example").mkdir(parents=True)
    config = _minimal_config([{"sequence": "abc", "action": "change_directory", "path": "/tmp"}])
    (result / "default.json").write_text(json.dumps(config), encoding="utf-8")
    _git(result, "init", "-q")
    _git(result, "config", "user.email", "test@example.com")
    _git(result, "config", "user.name", "Test")
    _git(result, "add", "default.json")
    _git(result, "commit", "-qm", "initial")
    (result / "other.txt").write_text("unfinished", encoding="utf-8")
    _git(result, "add", "other.txt")
    print(result)
    return result


def _git(folder, *arguments):
    """Run Git in a test repository.

    Parameters: folder - repository; arguments - command. Returns: its output.
    """
    print(f"folder={folder} arguments={arguments}")
    result = subprocess.run(["git", *arguments], cwd=folder, text=True, capture_output=True, check=True).stdout
    print(result)
    return result


@pytest.mark.parametrize("sequence, message", [
    ("loqw", "chore(bind-directory): bind loqw -> {path}"),
    ("abc", "chore(bind-directory): rebind abc -> {path} (replaced 1)"),
])
def test_commit_holds_only_the_configuration(repo, sequence, message):
    """The change is committed; files staged by the user stay staged.

    Parameters: repo - test repository; sequence - new or existing keys; message - expected subject.
    Returns: None.
    """
    print(f"repo={repo} sequence={sequence} message={message}")
    target = str(repo / "example")
    assert bind_directory(sequence, target, repo / "default.json", no_restart=True, replace=True, auto_commit=True) == 0
    assert _git(repo, "show", "--format=%s", "--name-only").split("\n\n") == [message.format(path=target), "default.json\n"]
    assert _git(repo, "status", "--porcelain") == "A  other.txt\n"
    print(None)


def test_commit_can_be_turned_off(repo):
    """The file changes without a commit.

    Parameters: repo - test repository. Returns: None.
    """
    print(f"repo={repo}")
    assert bind_directory("loqw", str(repo / "example"), repo / "default.json", no_restart=True) == 0
    assert _git(repo, "log", "--format=%s") == "initial\n"
    assert " M default.json" in _git(repo, "status", "--porcelain")
    print(None)


@pytest.mark.parametrize("sequence, restarted", [("loqw", True), ("", False)])
def test_service_restarts_only_after_a_saved_shortcut(tmp_path, monkeypatch, sequence, restarted):
    """A stand-in systemctl receives the restart, and only when something changed.

    Parameters: tmp_path - isolated files; monkeypatch - isolated PATH; sequence - keys; restarted - expectation.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} sequence={sequence} restarted={restarted}")
    systemctl = tmp_path / "systemctl"
    systemctl.write_text('#!/bin/sh\necho "$@" > "$0.log"\n', encoding="utf-8")
    systemctl.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert (shortcut_tool.bind_directory(sequence, str(tmp_path), tmp_path / "c.json", "--no-auto-commit") == 0) is restarted
    log = tmp_path / "systemctl.log"
    assert log.exists() is restarted
    if restarted:
        assert log.read_text(encoding="utf-8") == "--user --no-block restart phrase-automation-tmux.service\n"
    print(None)
