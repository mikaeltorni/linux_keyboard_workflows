"""Gating tests for a fast notes browse open.

The main list opener (``open_for_trigger`` / ``enter_view``) must paint notes,
section headers, the next-24h timeline, and the daily box without blocking on
per-project Git or re-parsing the notes document once per catalog query.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from evdev import InputEvent, ecodes

from src.hotkey.notes_mode import NotesModeController
from src.notes.browse_filter import BrowseFilterState
from src.notes.notes_store import NotesStore
from src.notes.project_commits import (
    ProjectCommitAgeCache,
    ProjectCommitDaysCache,
)
from src.notes.project_diffstat import ProjectDiffStatCache
from src.notes.project_unpushed import ProjectUnpushedCache
from src.notes.worktree_behind import WorktreeBehindCache
from src.overlay.notes_display import TIMELINE_PAYLOAD_MARKER
from tests.test_notes_mode import RecordingOverlay, _controller


class _DailyOverlay(RecordingOverlay):
    """Recording overlay that accepts the daily box ``set_position`` call."""

    def set_position(self, position):
        self.calls.append(("set_position", position))


def _repo_dir(root: Path, name: str) -> Path:
    """Create a directory that looks like a tagged project checkout."""
    path = root / name
    path.mkdir()
    (path / ".git").mkdir()
    return path


def _failing_git_runner(calls: list):
    """Return a subprocess runner that records and refuses Git work."""

    def runner(*args, **kwargs):
        calls.append(("git", args, kwargs))
        raise AssertionError("Git must not run during browse open")

    return runner


def _install_silent_git_caches(controller: NotesModeController, calls: list) -> None:
    """Replace footer Git caches so a cold open cannot run Git on this thread.

    ``prime`` is allowed to *schedule* work via ``thread_factory``, but the
    factory records the callable without running it, so the opener cannot
    invoke the failing runner before it returns.
    """
    runner = _failing_git_runner(calls)
    hold = lambda target: calls.append(("scheduled", target))
    on_update = controller._on_browse_git_cache_update
    controller._project_unpushed_cache = ProjectUnpushedCache(
        runner=runner,
        thread_factory=hold,
        on_update=on_update,
    )
    controller._project_commit_age_cache = ProjectCommitAgeCache(
        runner=runner,
        thread_factory=hold,
        on_update=on_update,
    )
    controller._project_commit_days_cache = ProjectCommitDaysCache(
        runner=runner,
        thread_factory=hold,
        on_update=on_update,
    )
    controller._project_diff_stat_cache = ProjectDiffStatCache(
        runner=runner,
        thread_factory=hold,
        on_update=on_update,
    )
    controller._worktree_behind_cache = WorktreeBehindCache(
        runner=runner,
        thread_factory=hold,
        on_update=on_update,
    )


def _first_content_update(overlay: RecordingOverlay) -> str:
    """Return the first non-empty overlay update, skipping the empty ``show``."""
    for call in overlay.calls:
        if call[0] == "update":
            return call[1]
    raise AssertionError("browse opener never painted overlay content")


def _populate_representative_store(tmp_path: Path, store: NotesStore) -> dict[str, object]:
    """Fill a tmp store with notes, catalogs, timeline, and daily work.

    Returns:
        Ids and paths used by assertions (filter project, repo paths).
    """
    now = datetime.now().astimezone()
    repo_a = _repo_dir(tmp_path, "repo-alpha")
    repo_b = _repo_dir(tmp_path, "repo-beta")
    alpha = store.add_project("alpha", (10, 20, 30))
    beta = store.add_project("beta", (40, 50, 60))
    assert alpha is not None and beta is not None
    store.set_project_path(alpha.id, str(repo_a))
    store.set_project_path(beta.id, str(repo_b))
    store.add_tag("urgent", (200, 20, 20))
    store.add_group("core")
    store.add(
        "meet dentist",
        event_date=now + timedelta(hours=2),
        project=alpha.id,
    )
    store.add("daily stretch", daily=True)
    store.add("todo kept", project=alpha.id)
    store.add("todo filtered out", project=beta.id)
    store.write_browse_filters(BrowseFilterState(projects=[alpha.id]))
    return {"alpha_id": alpha.id, "repo_a": repo_a, "repo_b": repo_b}


def _representative_controller(tmp_path: Path):
    """Build a controller with several notes, projects, and a daily overlay."""
    controller, overlay, store = _controller(
        tmp_path,
        notes=[],
        in_progress=["ship the feature"],
        blocked=["waiting on legal"],
        scheduled=["timer task"],
    )
    daily = _DailyOverlay()
    controller.daily_overlay = daily
    meta = _populate_representative_store(tmp_path, store)
    alpha_id = meta["alpha_id"]
    for extra_store in (
        controller.in_progress_store,
        controller.blocked_store,
        controller.scheduled_store,
    ):
        if extra_store is None:
            continue
        for entry in extra_store.read_entries_sorted():
            extra_store.set_project_by_id(entry.id, alpha_id)
    return controller, overlay, daily, store, meta


def _assert_browse_first_frame(overlay: RecordingOverlay, daily: _DailyOverlay) -> None:
    """Assert the first paint is the browse list, not an empty show."""
    show_calls = [call for call in overlay.calls if call[0] == "show"]
    assert show_calls, "opener must show the overlay"
    assert show_calls[0][1] == ""
    text = _first_content_update(overlay)
    assert "⚡ In Progress" in text
    assert "📋 Todo" in text
    assert "ship the feature" in text
    assert "todo kept" in text
    assert "todo filtered out" not in text
    assert "waiting on legal" in text
    assert "timer task" in text
    assert text.startswith(TIMELINE_PAYLOAD_MARKER)
    assert "meet dentist" in text
    assert daily.calls, "daily box must appear when undone daily tasks exist"
    assert "daily stretch" in daily.last_update()


def test_retired_um_footer_caches_are_not_created(tmp_path):
    """The notes controller no longer owns the retired footer trackers."""
    controller, _overlay, _store = _controller(tmp_path, notes=[])
    assert not hasattr(controller, "_project_worktree_cache")
    assert not hasattr(controller, "_project_merged_cache")


def test_browse_open_does_not_run_git_before_first_frame(tmp_path):
    """Git cache runners must stay idle until the opener returns.

    Run twice in one process so a warm cache still cannot sneak a cold fill
    onto the first paint of a later open.
    """
    controller, overlay, daily, _store, _meta = _representative_controller(tmp_path)
    for round_index in range(2):
        calls: list = []
        overlay.calls.clear()
        daily.calls.clear()
        _install_silent_git_caches(controller, calls)
        if round_index:
            controller.reset()
        decision = controller.open_for_trigger(ecodes.KEY_DOWN)
        git_calls = [item for item in calls if item[0] == "git"]
        assert decision == (False, None, None)
        assert controller.active is True
        assert git_calls == [], f"round {round_index}: Git ran before opener returned"
        _assert_browse_first_frame(overlay, daily)
        controller.reset()


def test_browse_open_prefetches_unpushed_overview_for_later_recap(
    tmp_path, monkeypatch
):
    """The read-only recap scan starts in a worker and remains available."""
    from src.notes.project_unpushed import UnpushedRepoSummary

    controller, overlay, _daily, _store, _meta = _representative_controller(tmp_path)
    _install_silent_git_caches(controller, [])
    workers = []
    controller._unpushed_push_thread_runner = workers.append
    row = UnpushedRepoSummary(
        "Example", "/repo", "owner/repo", "private", "main", "origin/main",
        2, 1, "abc123 2026-01-01 12:00:00 +0000 latest", False,
    )
    scanned = []

    def scan(projects, **_kwargs):
        scanned.append(tuple(projects))
        return (row,)

    monkeypatch.setattr("src.hotkey.notes_mode_push.scan_unpushed_repos", scan)

    assert controller.open_for_trigger(ecodes.KEY_DOWN) == (False, None, None)
    assert controller.active is True
    assert scanned == [], "browse open must only schedule the Git work"
    assert len(workers) == 1
    assert controller._unpushed_overview_loading is True

    workers.pop()()

    assert len(scanned) == 1
    assert controller._unpushed_overview_rows == (row,)
    assert controller._unpushed_overview_loading is False
    assert controller._unpushed_overview_ready is True
    controller._open_unpushed_overview()
    assert controller.mode == "unpushed_overview"
    assert workers == []
    assert len(scanned) == 1
    assert "owner/repo" in overlay.updates[-1]


def test_recap_open_reuses_the_notes_open_scan(tmp_path, monkeypatch):
    """Opening the recap while prefetch runs does not queue duplicate Git work."""
    from src.notes.project_unpushed import UnpushedRepoSummary

    controller, overlay, _daily, _store, _meta = _representative_controller(tmp_path)
    _install_silent_git_caches(controller, [])
    workers = []
    controller._unpushed_push_thread_runner = workers.append
    row = UnpushedRepoSummary(
        "Example", "/repo", "owner/repo", "private", "main", "origin/main",
        2, 1, "abc123 2026-01-01 12:00:00 +0000 latest", False,
    )
    scanned = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_push.scan_unpushed_repos",
        lambda projects, **_kwargs: scanned.append(tuple(projects)) or (row,),
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert len(workers) == 1
    controller._open_unpushed_overview()
    assert len(workers) == 1
    assert controller._unpushed_overview_loading is True
    assert "scanning" in overlay.updates[-1]

    workers.pop()()

    assert len(scanned) == 1
    assert controller._unpushed_overview_ready is True
    assert "owner/repo" in overlay.updates[-1]


def test_git_cache_update_burst_does_not_render_on_worker_threads(
    tmp_path, monkeypatch
):
    """Cache completions must coalesce instead of blocking their Git workers."""
    controller, overlay, _daily, _store, _meta = _representative_controller(tmp_path)
    _install_silent_git_caches(controller, [])
    scheduled: list[_FakeTimer] = []

    class _FakeTimer:
        """Record a deferred repaint without starting another test thread."""

        def __init__(self, interval, target):
            self.interval = interval
            self.target = target
            self.daemon = False

        def start(self):
            scheduled.append(self)

        def cancel(self):
            pass

    monkeypatch.setattr(threading, "Timer", _FakeTimer)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    overlay.calls.clear()
    controller._cancel_browse_git_repaint()
    scheduled.clear()

    render_entered = threading.Event()
    release_render = threading.Event()
    worker_returned = threading.Event()
    original_render = controller._render_view

    def blocking_render():
        render_entered.set()
        release_render.wait(timeout=1.0)
        return original_render()

    controller._render_view = blocking_render

    def notify_from_cache_worker():
        controller._on_browse_git_cache_update()
        worker_returned.set()

    worker = threading.Thread(target=notify_from_cache_worker)
    worker.start()
    try:
        assert worker_returned.wait(timeout=0.2), (
            "cache callback rendered synchronously and blocked its worker"
        )
        assert not render_entered.is_set()
        controller._render_view = original_render
        release_render.set()
        for _ in range(24):
            controller._on_browse_git_cache_update()
        assert len(scheduled) == 1

        for expected_cursor in (1, 2, 3, 4, 0):
            controller.handle(
                InputEvent(0, 0, ecodes.EV_KEY, ecodes.KEY_DOWN, 2),
                shift_down=set(),
            )
            assert controller.cursor == expected_cursor

        updates_before_flush = len(
            [call for call in overlay.calls if call[0] == "update"]
        )
        scheduled[0].target()
        assert len(scheduled) == 2, "a still-active burst must extend the debounce"
        assert (
            len([call for call in overlay.calls if call[0] == "update"])
            == updates_before_flush
        )
        controller._browse_git_repaint_last_update_at = 0.0
        scheduled[1].target()
        updates_after_flush = len(
            [call for call in overlay.calls if call[0] == "update"]
        )
        assert updates_after_flush == updates_before_flush + 1
    finally:
        release_render.set()
        worker.join(timeout=1.0)


def test_browse_open_reads_notes_document_a_small_constant_number_of_times(
    tmp_path, monkeypatch
):
    """One Down-trigger open must not re-parse notes.json per catalog query."""
    controller, overlay, daily, store, _meta = _representative_controller(tmp_path)
    notes_path = store.path.resolve()
    real_read_text = Path.read_text

    def counting_read_text(self, *args, **kwargs):
        if Path(self).resolve() == notes_path:
            counting_read_text.calls.append(1)
        return real_read_text(self, *args, **kwargs)

    counting_read_text.calls = []
    monkeypatch.setattr(Path, "read_text", counting_read_text)

    for round_index in range(2):
        overlay.calls.clear()
        daily.calls.clear()
        if round_index:
            controller.reset()
        before = notes_path.read_bytes()
        counting_read_text.calls.clear()
        decision = controller.open_for_trigger(ecodes.KEY_DOWN)
        read_count = len(counting_read_text.calls)
        assert decision == (False, None, None)
        assert read_count <= 2, (
            f"round {round_index}: expected a small constant of notes.json "
            f"reads, got {read_count}"
        )
        assert notes_path.read_bytes() == before
        _assert_browse_first_frame(overlay, daily)
        controller.reset()

    # An on-disk edit from another checkout must still be visible next open.
    document = json.loads(notes_path.read_text(encoding="utf-8"))
    for note in document["current_notes"]:
        if note.get("text") == "todo kept":
            note["text"] = "todo kept by other checkout"
            break
    notes_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    overlay.calls.clear()
    daily.calls.clear()
    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = _first_content_update(overlay)
    assert "todo kept by other checkout" in text
    assert "todo kept" not in text.replace("todo kept by other checkout", "")
