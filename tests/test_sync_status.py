"""Tests for the notes sync-status badge computation and overlay decorator."""

from __future__ import annotations

import os

import pytest

from src.notes.git_sync import NotesGitConfig
from src.notes.sync_status import (
    NotesSyncBadgeOverlay,
    compute_sync_label,
    format_sync_badge,
)
from src.overlay.overlay_protocol import NullOverlayController
from src.overlay.sync_badge import SYNC_BADGE_MARKER, extract_sync_badge
from tests.notes_repository import NotesRepository


def _git_config(repo_dir):
    return NotesGitConfig(
        mode="git",
        repo_dir=repo_dir,
        repo_slug="owner/notes",
        auto_commit=True,
        auto_push=True,
    )


class _FakeTime:
    """Stand-in for the ``time`` module exposing only ``time()``."""

    def __init__(self, fixed):
        self._fixed = fixed

    def time(self):
        return self._fixed


# --- compute_sync_label ---


def test_sync_label_local_mode_returns_empty():
    assert compute_sync_label(NotesGitConfig(mode="local")) == ""


@pytest.mark.parametrize(("behind", "ahead", "label"), [
    (0, 0, "synced"), (0, 3, "↑3"), (2, 0, "↓2"), (2, 3, "↑3↓2"),
])
def test_label_counts_commits_on_each_side(tmp_path, monkeypatch, behind, ahead, label):
    """The label compares the branch with its last fetched remote copy.

    Parameters: tmp_path - empty folder; monkeypatch - environment override; behind - commits
        only on the remote; ahead - commits only here; label - expected text.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} behind={behind} ahead={ahead} label={label}")
    repository = NotesRepository(tmp_path, monkeypatch)
    base = repository.git("rev-parse", "HEAD")
    for number in range(behind):
        repository.git("commit", "-q", "--allow-empty", "-m", f"remote {number}")
    repository.git("push", "-q")
    repository.git("reset", "-q", "--hard", base)
    for number in range(ahead):
        repository.git("commit", "-q", "--allow-empty", "-m", f"local {number}")
    assert compute_sync_label(repository.config()) == label
    print(None)


@pytest.mark.parametrize("change", [
    ("checkout", "-q", "--detach"), ("switch", "-q", "-c", "unpublished"),
])
def test_label_is_local_without_a_remote_copy(tmp_path, monkeypatch, change):
    """A branch that was never published has nothing to compare.

    Parameters: tmp_path - empty folder; monkeypatch - environment override;
        change - Git operands that leave the published branch.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} change={change}")
    repository = NotesRepository(tmp_path, monkeypatch)
    repository.git(*change)
    assert compute_sync_label(repository.config()) == "local"
    print(None)


# --- format_sync_badge ---


def test_format_badge_combines_label_and_relative_age(tmp_path):
    notes = tmp_path / "notes.json"
    notes.write_text("{}")
    now = 1_000_000.0
    os.utime(notes, (now - 7200, now - 7200))  # 2h ago
    assert format_sync_badge(_git_config(tmp_path), now=now, label="synced") == "synced 2h"


def test_format_badge_degrades_to_age_when_label_blank(tmp_path):
    notes = tmp_path / "notes.json"
    notes.write_text("{}")
    now = 1_000_000.0
    os.utime(notes, (now - 30, now - 30))  # 30s ago
    assert format_sync_badge(_git_config(tmp_path), now=now, label="") == "30s"


def test_format_badge_local_mode_returns_empty(tmp_path):
    (tmp_path / "notes.json").write_text("{}")
    assert format_sync_badge(NotesGitConfig(mode="local"), now=1.0) == ""


def test_format_badge_missing_notes_file_returns_empty(tmp_path):
    assert format_sync_badge(_git_config(tmp_path), now=1.0, label="synced") == ""


# --- NotesSyncBadgeOverlay ---


class _RecordingOverlay:
    """Minimal overlay controller recording every delegated call."""

    def __init__(self):
        self.calls = []

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def set_color(self, color):
        self.calls.append(("color", color))

    def set_position(self, position):
        self.calls.append(("position", position))

    def shutdown(self):
        self.calls.append(("shutdown",))


def test_wrapper_inactive_with_null_inner_even_in_git_mode(tmp_path):
    # A NullOverlayController means no real display (headless/tests): the badge
    # must never be produced, so no git commands run and nothing is injected.
    wrapper = NotesSyncBadgeOverlay(NullOverlayController(), config=_git_config(tmp_path))
    assert wrapper._active() is False
    assert wrapper._badge() == ""


def test_wrapper_injects_badge_into_update(tmp_path, monkeypatch):
    repository = NotesRepository(tmp_path, monkeypatch)
    notes = repository.local / "notes.json"
    now = 1_000_000.0
    os.utime(notes, (now - 30, now - 30))  # 30s ago
    monkeypatch.setattr("src.notes.sync_status.time", _FakeTime(now))

    inner = _RecordingOverlay()
    wrapper = NotesSyncBadgeOverlay(
        inner, config=repository.config()
    )
    wrapper.show("", centered=True)
    wrapper.update("body")

    assert inner.calls[0][0] == "show"
    assert inner.calls[1][0] == "update"
    sent = inner.calls[1][1]
    badge, body = extract_sync_badge(sent)
    assert badge == "synced 30s"
    assert body == "body"
    assert sent.startswith(SYNC_BADGE_MARKER)


def test_wrapper_skips_injection_when_notes_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("src.notes.sync_status.time", _FakeTime(1_000_000.0))
    inner = _RecordingOverlay()
    wrapper = NotesSyncBadgeOverlay(
        inner, config=_git_config(tmp_path)
    )
    wrapper.update("body")
    # No notes.json -> empty badge -> text passes through unchanged.
    assert inner.calls == [("update", "body")]


def test_wrapper_delegates_lifecycle_calls(tmp_path):
    inner = _RecordingOverlay()
    wrapper = NotesSyncBadgeOverlay(inner, config=NotesGitConfig(mode="local"))
    wrapper.hide()
    wrapper.set_color("#abc")
    wrapper.set_position("top-right")
    wrapper.shutdown()
    assert inner.calls == [
        ("hide",),
        ("color", "#abc"),
        ("position", "top-right"),
        ("shutdown",),
    ]


def test_wrapper_local_mode_passes_text_through_unchanged(tmp_path):
    inner = _RecordingOverlay()
    wrapper = NotesSyncBadgeOverlay(inner, config=NotesGitConfig(mode="local"))
    wrapper.update("plain notes body")
    assert inner.calls == [("update", "plain notes body")]


def test_wrapper_suppresses_browse_updates_after_close(tmp_path):
    inner = _RecordingOverlay()
    wrapper = NotesSyncBadgeOverlay(inner, config=NotesGitConfig(mode="local"))
    wrapper.update("before close")
    wrapper.suppress_browse_updates()
    wrapper.update("stale after hide")
    wrapper.resume_browse_updates()
    wrapper.update("after reopen")
    assert inner.calls == [
        ("update", "before close"),
        ("update", "after reopen"),
    ]
