"""Tests for scripts/bind_directory.py — config append and prefix validation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.bind_directory import bind_directory, main
from src.hotkey.config_loader import HotkeyConfigLoader

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable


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


def test_bind_directory_cli_entry_point(tmp_path):
    """The shipped CLI entry point drives the same bind_directory function."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()

    assert (
        main(
            [
                "--sequence",
                "loqw",
                "--path",
                str(target),
                "--config",
                str(config_path),
                "--no-restart",
                "--no-auto-commit",
            ]
        )
        == 0
    )
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert data["bindings"][0]["sequence"] == "loqw"


def test_bind_directory_launch_twice_with_distinct_sequences(tmp_path):
    """Two successive launches append distinct bindings with exit code 0."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    first = tmp_path / "one"
    second = tmp_path / "two"
    first.mkdir()
    second.mkdir()

    for sequence, path in (("aaa", first), ("bbb", second)):
        result = subprocess.run(
            [
                PYTHON,
                str(PROJECT_ROOT / "scripts" / "bind_directory.py"),
                "--sequence",
                sequence,
                "--path",
                str(path),
                "--config",
                str(config_path),
                "--no-restart",
                "--no-auto-commit",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    data = json.loads(config_path.read_text(encoding="utf-8"))
    sequences = {entry["sequence"] for entry in data["bindings"]}
    assert sequences == {"aaa", "bbb"}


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


def _git_runner(calls, *, staged=True):
    """Record git commands; simulate staged-or-not for diff --cached --quiet."""

    def run(command, **_kwargs):
        calls.append(command)
        returncode = 0
        if command[:4] == ["git", "diff", "--cached", "--quiet"]:
            returncode = 0 if not staged else 1
        return subprocess.CompletedProcess(command, returncode, stdout="", stderr="")

    return run


def test_bind_directory_auto_commits_config_change(tmp_path):
    """A successful bind stages only the config file and commits it (no push)."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()
    calls: list[list[str]] = []

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            auto_commit=True,
            runner=_git_runner(calls),
        )
        == 0
    )

    assert ["git", "add", "--", str(config_path)] in calls
    commit_calls = [cmd for cmd in calls if cmd[:3] == ["git", "commit", "-m"]]
    assert len(commit_calls) == 1
    message = commit_calls[0][3]
    assert "loqw" in message
    assert str(target) in message
    assert not any(cmd[:3] == ["git", "push"] for cmd in calls)


def test_bind_directory_auto_commit_disabled(tmp_path):
    """auto_commit=False skips all git interaction."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()
    calls: list[list[str]] = []

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            auto_commit=False,
            runner=_git_runner(calls),
        )
        == 0
    )
    assert calls == []


def test_bind_directory_auto_commit_skips_when_nothing_staged(tmp_path):
    """When the staged check reports no changes, no commit is created."""
    config_path = tmp_path / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    target = tmp_path / "example"
    target.mkdir()
    calls: list[list[str]] = []

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            auto_commit=True,
            runner=_git_runner(calls, staged=False),
        )
        == 0
    )
    assert ["git", "add", "--", str(config_path)] in calls
    assert not any(cmd[:3] == ["git", "commit", "-m"] for cmd in calls)


def test_bind_directory_auto_commit_message_marks_replace(tmp_path):
    """Replacing an existing binding is reflected in the commit message."""
    target = tmp_path / "shared"
    target.mkdir()
    config_path = tmp_path / "default.json"
    config_path.write_text(
        json.dumps(
            _minimal_config(
                [{"sequence": "abc", "description": "old", "action": "change_directory", "path": str(target)}]
            )
        ),
        encoding="utf-8",
    )
    calls: list[list[str]] = []

    assert (
        bind_directory(
            "xyz",
            str(target),
            config_path,
            no_restart=True,
            replace=True,
            auto_commit=True,
            runner=_git_runner(calls),
        )
        == 0
    )
    commit_calls = [cmd for cmd in calls if cmd[:3] == ["git", "commit", "-m"]]
    assert len(commit_calls) == 1
    assert "xyz" in commit_calls[0][3]


def test_bind_directory_auto_commit_creates_real_commit(tmp_path):
    """End-to-end: a real git repo receives a commit for the config change."""
    repo = tmp_path
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "test@example.com"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(command, cwd=repo, check=True, capture_output=True)
    config_path = repo / "default.json"
    config_path.write_text(json.dumps(_minimal_config()), encoding="utf-8")
    subprocess.run(["git", "add", "default.json"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True, capture_output=True)

    target = repo / "example"
    target.mkdir()

    assert (
        bind_directory(
            "loqw",
            str(target),
            config_path,
            no_restart=True,
            auto_commit=True,
        )
        == 0
    )

    log = subprocess.run(
        ["git", "log", "--oneline"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    lines = [line for line in log.splitlines() if line.strip()]
    assert len(lines) == 2
    assert "loqw" in lines[0]
    assert "bind" in lines[0]

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert status.strip() == ""