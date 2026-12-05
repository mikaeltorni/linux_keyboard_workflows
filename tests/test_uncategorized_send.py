"""Tests for the remembered uncategorized-send folder and its folder picker."""

import json
import subprocess
from pathlib import Path

import pytest

from src.notes import uncategorized_send as us


def _settings(tmp_path: Path) -> Path:
    return tmp_path / "uncategorized_send.json"


def test_read_folder_missing_file_returns_none(tmp_path):
    """No settings file yet: nothing is remembered, and reading never raises."""
    assert us.read_uncategorized_folder(_settings(tmp_path)) is None


def test_read_folder_malformed_file_returns_none(tmp_path):
    """A corrupted settings file degrades to "not remembered", not a crash."""
    path = _settings(tmp_path)
    path.write_text("{not json", encoding="utf-8")
    assert us.read_uncategorized_folder(path) is None


def test_write_then_read_folder_roundtrip(tmp_path):
    """The chosen folder is stored absolute and read back verbatim."""
    target = tmp_path / "code"
    target.mkdir()
    path = _settings(tmp_path)
    stored = us.write_uncategorized_folder(str(target), path)
    assert stored == str(target)
    assert json.loads(path.read_text(encoding="utf-8")) == {"folder": str(target)}
    assert us.read_uncategorized_folder(path) == str(target)


def test_write_folder_expands_user_and_relative_paths(tmp_path, monkeypatch):
    """``~`` and relative input are normalized before being remembered."""
    monkeypatch.setenv("HOME", str(tmp_path))
    path = _settings(tmp_path)
    stored = us.write_uncategorized_folder("~/projects", path)
    assert stored == str(tmp_path / "projects")


def test_folder_contains_repo_detects_child_checkout(tmp_path):
    """A folder holding a git working copy counts as a projects root."""
    (tmp_path / "app" / ".git").mkdir(parents=True)
    assert us.folder_contains_repo(str(tmp_path)) is True


def test_folder_contains_repo_detects_repo_itself(tmp_path):
    """The folder itself being a checkout also counts."""
    (tmp_path / ".git").mkdir()
    assert us.folder_contains_repo(str(tmp_path)) is True


def test_folder_contains_repo_false_for_plain_or_missing_folder(tmp_path):
    """A repo-less folder, or a missing one, is not usable as a default."""
    (tmp_path / "docs").mkdir()
    assert us.folder_contains_repo(str(tmp_path)) is False
    assert us.folder_contains_repo(str(tmp_path / "nope")) is False


def test_default_uncategorized_folder_prefers_projects_root(tmp_path, monkeypatch):
    """``~/projects`` is the default target when it holds any repository."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "projects" / "app" / ".git").mkdir(parents=True)
    assert us.default_uncategorized_folder() == str(tmp_path / "projects")


def test_default_uncategorized_folder_none_without_repos(tmp_path, monkeypatch):
    """No repos under ``~/projects``: the caller must ask the user instead."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "projects").mkdir()
    assert us.default_uncategorized_folder() is None


def test_resolve_prefers_remembered_folder_over_default(tmp_path, monkeypatch):
    """A remembered folder wins over the ``~/projects`` fallback."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "projects" / "app" / ".git").mkdir(parents=True)
    picked = tmp_path / "elsewhere"
    picked.mkdir()
    path = _settings(tmp_path)
    us.write_uncategorized_folder(str(picked), path)
    assert us.resolve_uncategorized_folder(path) == str(picked)


def test_resolve_ignores_remembered_folder_that_disappeared(tmp_path, monkeypatch):
    """A deleted remembered folder falls back to the projects root."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "projects" / "app" / ".git").mkdir(parents=True)
    path = _settings(tmp_path)
    us.write_uncategorized_folder(str(tmp_path / "gone"), path)
    assert us.resolve_uncategorized_folder(path) == str(tmp_path / "projects")


def test_resolve_returns_none_when_nothing_is_known(tmp_path, monkeypatch):
    """Neither remembered nor default: the UI has to open the folder picker."""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert us.resolve_uncategorized_folder(_settings(tmp_path)) is None


def test_choose_folder_dialog_runs_zenity_and_returns_selection(tmp_path, monkeypatch):
    """The picker shells out to the first available dialog binary."""
    target = tmp_path / "picked"
    target.mkdir()
    calls: list[list[str]] = []

    def fake_which(name):
        return "/usr/bin/zenity" if name == "zenity" else None

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=f"{target}\n", stderr="")

    monkeypatch.setattr(us.shutil, "which", fake_which)
    monkeypatch.setattr(us.subprocess, "run", fake_run)
    assert us.choose_folder_dialog(start=str(tmp_path)) == str(target)
    assert calls and calls[0][0] == "/usr/bin/zenity"
    assert "--directory" in calls[0]


def test_choose_folder_dialog_cancelled_returns_none(tmp_path, monkeypatch):
    """Closing the window without a choice leaves the setting untouched."""
    monkeypatch.setattr(us.shutil, "which", lambda name: "/usr/bin/zenity")
    monkeypatch.setattr(
        us.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, stdout="", stderr=""),
    )
    assert us.choose_folder_dialog(start=str(tmp_path)) is None


def test_choose_folder_dialog_without_any_binary_returns_none(monkeypatch):
    """A desktop without zenity/yad/kdialog degrades to "no selection"."""
    monkeypatch.setattr(us.shutil, "which", lambda name: None)
    assert us.choose_folder_dialog() is None


def test_choose_folder_dialog_rejects_missing_directory(tmp_path, monkeypatch):
    """A path that is not an existing directory is not accepted."""
    monkeypatch.setattr(us.shutil, "which", lambda name: "/usr/bin/zenity")
    monkeypatch.setattr(
        us.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args, 0, stdout=f"{tmp_path / 'ghost'}\n", stderr=""
        ),
    )
    assert us.choose_folder_dialog() is None


def test_pick_and_remember_folder_persists_choice(tmp_path, monkeypatch):
    """Picking through the dialog writes the settings file for next time."""
    target = tmp_path / "chosen"
    target.mkdir()
    monkeypatch.setattr(us, "choose_folder_dialog", lambda **kwargs: str(target))
    path = _settings(tmp_path)
    assert us.pick_and_remember_folder(path) == str(target)
    assert us.read_uncategorized_folder(path) == str(target)


def test_pick_and_remember_folder_cancel_keeps_previous(tmp_path, monkeypatch):
    """Cancelling the dialog keeps whatever was remembered before."""
    previous = tmp_path / "old"
    previous.mkdir()
    path = _settings(tmp_path)
    us.write_uncategorized_folder(str(previous), path)
    monkeypatch.setattr(us, "choose_folder_dialog", lambda **kwargs: None)
    assert us.pick_and_remember_folder(path) is None
    assert us.read_uncategorized_folder(path) == str(previous)
