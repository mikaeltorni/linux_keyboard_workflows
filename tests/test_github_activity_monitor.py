"""Tests for the ACC-source GitHub activity subscriber."""

import json
import threading
from unittest.mock import MagicMock

from src.notes.github_activity_monitor import (
    GithubActivityMonitor,
    POLL_SECONDS,
    acc_github_activity_path,
    entry_key,
    github_activity_from_value,
    read_acc_github_activity,
)
from src.notes.notes_store import GithubActivityEntry


def _entry(kind: str, username: str, occurred: str = "2026-09-18T10:00:00Z") -> GithubActivityEntry:
    return GithubActivityEntry(
        kind=kind,
        repository="owner/repo",
        username=username,
        occurred_at=occurred,
        detected_at="2026-09-18T10:01:00Z",
    )


def _write(path, entries) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"updated_at": "2026-09-18T10:01:00Z", "entries": [e.__dict__ for e in entries]}))


def test_read_acc_github_activity_validates_entries(tmp_path) -> None:
    path = tmp_path / "github_activity.json"
    _write(path, [_entry("starred", "alice"), _entry("unstarred", "bob", "2026-09-18T11:00:00Z")])
    (path).write_text(json.dumps({"entries": [
        {"kind": "starred", "repository": "owner/repo", "username": "alice", "occurred_at": "2026-09-18T10:00:00Z", "detected_at": "2026-09-18T10:01:00Z"},
        {"kind": "starred", "repository": "owner/repo"},
        {"kind": "watched", "repository": "owner/repo", "username": "x", "occurred_at": "t", "detected_at": "t"},
    ]}))
    entries = read_acc_github_activity(path)
    assert [(e.kind, e.username) for e in entries] == [("starred", "alice")]
    assert read_acc_github_activity(tmp_path / "missing.json") == ()
    assert github_activity_from_value({"kind": "forked", "repository": "r", "username": "u", "occurred_at": "t", "detected_at": "t"}).kind == "forked"
    assert entry_key(_entry("starred", "Alice")) == ("starred", "owner/repo", "alice", "2026-09-18T10:00:00Z")


def test_acc_github_activity_path_honors_state_dir_env(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path))
    assert acc_github_activity_path() == tmp_path / "github_activity.json"
    monkeypatch.delenv("CODEX_AGENT_TRACKER_STATE_DIR")
    assert acc_github_activity_path(home=tmp_path) == tmp_path / ".local/state/codex-agent-tracker/github_activity.json"


def test_monitor_announces_new_gain_and_redstar_loss_from_acc(tmp_path) -> None:
    path = tmp_path / "state" / "github_activity.json"
    store = MagicMock()
    store.read_github_activity.return_value = []
    notifier = MagicMock()
    monitor = GithubActivityMonitor(store, notifier, activity_path=path)

    _write(path, [_entry("starred", "alice")])
    monitor.poll_once()
    notifier.show_gain.assert_not_called()
    notifier.show_loss.assert_not_called()

    _write(path, [
        _entry("starred", "alice"),
        _entry("starred", "carol", "2026-09-18T12:00:00Z"),
        _entry("unstarred", "alice", "2026-09-18T12:30:00Z"),
    ])
    monitor.poll_once()

    assert notifier.show_gain.call_args_list == [(("star", "owner/repo", "carol"),)]
    assert notifier.show_loss.call_args_list == [(("star", "owner/repo", "alice"),)]
    assert [e.username for e in monitor.latest_activity()] == ["alice", "carol", "alice"]

    monitor.poll_once()
    assert notifier.show_gain.call_count == 1
    assert notifier.show_loss.call_count == 1


def test_monitor_seeds_seen_from_legacy_store_entries(tmp_path) -> None:
    path = tmp_path / "github_activity.json"
    store = MagicMock()
    store.read_github_activity.return_value = [_entry("starred", "alice")]
    notifier = MagicMock()
    monitor = GithubActivityMonitor(store, notifier, activity_path=path)
    _write(path, [_entry("starred", "alice")])
    monitor.poll_once()
    monitor.poll_once()
    notifier.show_gain.assert_not_called()
    notifier.show_loss.assert_not_called()


def test_monitor_unions_legacy_removals_missing_from_acc_file(tmp_path) -> None:
    """Legacy-only unstars stay visible in the notes log via the union merge."""
    path = tmp_path / "github_activity.json"
    _write(path, [_entry("starred", "alice")])
    store = MagicMock()
    store.read_github_activity.return_value = [
        _entry("unstarred", "yumiaura", "2026-11-24T06:43:17Z"),
    ]
    notifier = MagicMock()
    monitor = GithubActivityMonitor(store, notifier, activity_path=path)
    monitor.poll_once()
    assert [(e.kind, e.username) for e in monitor.latest_activity()] == [
        ("starred", "alice"),
        ("unstarred", "yumiaura"),
    ]
    # The legacy entry was seeded as seen, so it never fires a stale toast.
    monitor.poll_once()
    notifier.show_loss.assert_not_called()


def test_manual_refresh_wakes_monitor_without_waiting_for_interval(tmp_path) -> None:
    path = tmp_path / "github_activity.json"
    _write(path, [])
    store = MagicMock()
    store.read_github_activity.return_value = []
    first_poll = threading.Event()
    second_poll = threading.Event()
    completed_twice = threading.Event()
    calls = 0
    completions = 0

    def reader(_path):
        nonlocal calls
        calls += 1
        (first_poll if calls == 1 else second_poll).set()
        return read_acc_github_activity(path)

    def on_complete():
        nonlocal completions
        completions += 1
        if completions >= 2:
            completed_twice.set()

    monitor = GithubActivityMonitor(
        store, MagicMock(), poll_seconds=600, activity_path=path, reader=reader
    )
    monitor.set_poll_complete(on_complete)
    monitor.start()
    try:
        assert first_poll.wait(2)
        monitor.request_refresh()
        assert second_poll.wait(2)
        assert completed_twice.wait(2)
    finally:
        monitor.stop()
    assert POLL_SECONDS <= 60
