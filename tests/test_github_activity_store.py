"""Tests for GitHub activity entries stored in the shared notes document."""

import json

from datetime import timezone

from src.notes.notes_store import (
    GithubActivityEntry,
    NotesStore,
    github_positive_star_days,
)


def test_activity_entries_preserve_existing_additive_data(tmp_path) -> None:
    """Check that activity writes retain unrelated fields.
    Parameters: tmp_path - isolated notes folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "notes.json"
    store = NotesStore(path=path)
    store.read_entries_sorted()
    document = json.loads(path.read_text()) if path.exists() else store._read_document()
    document["future_top_level"] = {"keep": True}
    document["github_activity"] = [
        {
            "kind": "starred",
            "repository": "owner/old",
            "username": "prior",
            "occurred_at": "2026-09-17T09:00:00Z",
            "detected_at": "2026-09-17T09:05:00Z",
            "future_field": "keep me",
        }
    ]
    store._write_document(document)

    store.append_github_activity(
        [
            GithubActivityEntry(
                kind="forked",
                repository="owner/repo",
                username="alice",
                occurred_at="2026-09-18T10:00:00Z",
                detected_at="2026-09-18T10:01:00Z",
            )
        ]
    )

    saved = json.loads(path.read_text())
    assert saved["future_top_level"] == {"keep": True}
    assert saved["github_activity"][0]["future_field"] == "keep me"
    assert [entry.kind for entry in store.read_github_activity()] == ["starred", "forked"]
    assert store.read_github_activity()[-1].username == "alice"
    print(None)


def test_activity_snapshot_is_persisted_without_dropping_unknown_fields(tmp_path) -> None:
    """Check that activity writes retain unrelated fields.
    Parameters: tmp_path - isolated notes folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    path = tmp_path / "notes.json"
    store = NotesStore(path=path)
    document = store._read_document()
    document["github_activity_snapshots"] = {
        "owner/repo": {
            "stars": {"alice": "t1"},
            "forks": {},
            "future_field": "keep me",
        },
        "other/repo": {"future_only": True},
    }
    store._write_document(document)

    changed = store.apply_github_activity_poll(
        "owner/repo",
        {"alice": "t1", "carol": "t2"},
        {"dave": "t3"},
        [],
    )

    assert changed is True
    saved = json.loads(path.read_text())
    assert saved["github_activity_snapshots"]["owner/repo"]["future_field"] == "keep me"
    assert saved["github_activity_snapshots"]["other/repo"] == {"future_only": True}
    assert store.read_github_activity_snapshots() == {
        "owner/repo": {
            "stars": {"alice": "t1", "carol": "t2"},
            "forks": {"dave": "t3"},
        }
    }
    print(None)


def test_activity_poll_uses_normal_notes_sync(tmp_path) -> None:
    from unittest.mock import MagicMock

    sync = MagicMock()
    store = NotesStore(path=tmp_path / "notes.json", sync=sync)

    store.apply_github_activity_poll("owner/repo", {"alice": "t1"}, {}, [])

    sync.record_change.assert_called_once_with("Sync GitHub activity")


def test_activity_poll_deduplicates_same_timed_event(tmp_path) -> None:
    """Startup backfills remain idempotent across monitor restarts."""
    from unittest.mock import MagicMock

    sync = MagicMock()
    store = NotesStore(path=tmp_path / "notes.json", sync=sync)
    entry = GithubActivityEntry(
        kind="starred",
        repository="owner/repo",
        username="Alice",
        occurred_at="2025-01-02T03:04:05Z",
        detected_at="2026-09-21T00:00:00Z",
    )

    assert store.apply_github_activity_poll("owner/repo", {"Alice": entry.occurred_at}, {}, [entry])
    assert not store.apply_github_activity_poll(
        "OWNER/REPO", {"Alice": entry.occurred_at}, {}, [entry]
    )

    assert len(store.read_github_activity()) == 1
    sync.record_change.assert_called_once_with("Sync GitHub activity")


def test_positive_star_days_uses_timestamped_net_gain() -> None:
    """Stars minus same-day unstars feed the graph, clamped at zero."""
    entries = [
        GithubActivityEntry("starred", "owner/repo", "a", "2026-09-18T10:00:00Z", "now"),
        GithubActivityEntry("starred", "owner/repo", "b", "2026-09-18T11:00:00Z", "now"),
        GithubActivityEntry("unstarred", "owner/repo", "a", "2026-09-18T12:00:00Z", "now"),
        GithubActivityEntry("unstarred", "owner/repo", "old", "2026-09-19T12:00:00Z", "now"),
        GithubActivityEntry("starred", "other/repo", "c", "2026-09-18T13:00:00Z", "now"),
    ]

    assert github_positive_star_days(
        entries, repositories={"OWNER/REPO"}, timezone_override=timezone.utc
    ) == {"2026-09-18": 1}
