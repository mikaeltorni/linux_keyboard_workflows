"""Tests for workflow status notification payloads and delivery."""

import time
from unittest.mock import MagicMock

import pytest

from src.notes.notes_store import NoteEntry, NotesStore, ProjectCompletion
from src.notes.workflow_notifier import (
    CORNER,
    CORNER_NOTIFICATION_MAX_LINE_CHARS,
    DONE_HIDE_SECONDS,
    DONE_RGB,
    IN_PROGRESS_RGB,
    WorkflowNotifier,
    format_done_notification_body,
    format_in_progress_notification_body,
    wrap_corner_notification_text,
)
from src.overlay.notes_display import format_progress_bar


class RecordingOverlay:
    """Overlay double recording lifecycle and text calls in order."""

    def __init__(self):
        self.calls = []

    def set_color(self, color):
        self.calls.append(("set_color", color))

    def set_position(self, position):
        self.calls.append(("set_position", position))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def present_corner_toast(self, text, *, corner="top-right", color=None):
        if color:
            self.set_color(color)
        self.set_position(corner)
        self.update(text)

    def shutdown(self):
        self.calls.append(("shutdown",))


def _entry(**overrides) -> NoteEntry:
    """Build a NoteEntry with sane defaults for body-formatting tests."""
    fields = {
        "id": "n-1",
        "text": "a task",
        "created_at": "2026-07-29T12:00:00+03:00",
    }
    fields.update(overrides)
    return NoteEntry(**fields)


def test_format_in_progress_notification_body_trims_and_handles_blank():
    assert format_in_progress_notification_body("  ship it  ") == "ship it"
    assert format_in_progress_notification_body("   ") == "(empty)"


def test_wrap_corner_notification_text_breaks_long_single_line_todos():
    long_text = " ".join(["implement"] * 20)
    wrapped = wrap_corner_notification_text(long_text)
    lines = wrapped.splitlines()
    assert len(lines) > 1
    assert all(len(line) <= CORNER_NOTIFICATION_MAX_LINE_CHARS for line in lines)


def test_format_done_notification_body_includes_footer_gauge_when_tagged():
    completion = ProjectCompletion(
        project_id="p1",
        name="Alpha",
        color=(10, 20, 30),
        done=2,
        total=5,
    )
    body = format_done_notification_body(_entry(text="finish docs"), completion)
    gauge = format_progress_bar(completion.percent)
    assert "finish docs" in body
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in body
    assert "Alpha" in body


def test_format_done_notification_body_omits_bar_when_untagged():
    body = format_done_notification_body(_entry(text="solo task"), None)
    assert body.splitlines()[0] == "solo task"
    assert "█" not in body
    assert "░" not in body


def test_format_done_notification_body_headlines_the_ai_title():
    entry = _entry(
        text="a very long human written todo body that should not be the headline",
        agent_task="Fix overlay clipping - phrase_automation - no worktree",
    )

    body = format_done_notification_body(entry)
    lines = body.splitlines()

    assert lines[0] == "Fix overlay clipping"
    # The AI-compressed title is enough; do not repeat the distracting full
    # human-written task description in the done toast.
    assert "a very long human written todo body" not in body
    assert "todo:" not in body
    assert all(len(line) <= CORNER_NOTIFICATION_MAX_LINE_CHARS for line in lines)


def test_format_done_notification_body_includes_all_metadata():
    entry = _entry(
        text="ship the exporter",
        agent_task="Ship exporter",
        priority="high",
        deadline="2026-07-30T14:00:00+03:00",
        event_date="2026-07-31T09:00:00+03:00",
        event_end="2026-07-31T10:30:00+03:00",
        notify_before="00:15:00",
        notify=False,
        tags=["t1", "t2"],
        daily=True,
        pinned=True,
        agent_harness="cca",
        agent_model="opus",
        agent_effort="high",
        night_mode=True,
        agent_worktree="/home/mk/projects/.worktrees/phrase_automation-wt-feat-x",
        blocked_on="n-parent",
        schedule_duration="01:30:00",
        images=["a.png", "b.png"],
        original_text="ship exporter",
    )

    body = format_done_notification_body(
        entry, None, tag_names={"t1": "infra", "t2": "ui"}
    )

    assert "high" in body
    assert "2026-07-30 14:00" in body
    assert "2026-07-31 09:00" in body
    assert "10:30" in body
    assert "00:15:00" in body
    assert "infra" in body and "ui" in body
    assert "daily" in body
    assert "pinned" in body
    assert "cca" in body and "opus" in body
    assert "night" in body
    assert "phrase_automation-wt-feat-x" in body
    assert "n-parent" in body
    assert "01:30:00" in body
    assert "2" in body  # image count
    assert "rewritten" in body
    assert entry.id in body
    assert "notify" in body


def test_notifier_presents_yellow_in_progress_toast(tmp_path):
    store = NotesStore(tmp_path / "notes.json", collection="in_progress_notes")
    store.add("start me")
    entry = store.read_entries_sorted()[0]
    overlay = RecordingOverlay()
    notifier = WorkflowNotifier(overlay, hide_seconds=0.2)

    notifier.show_in_progress(entry)

    assert ("hide",) in overlay.calls
    assert ("set_color", f"rgba({IN_PROGRESS_RGB[0]}, {IN_PROGRESS_RGB[1]}, {IN_PROGRESS_RGB[2]}, 0.94)") in overlay.calls
    assert ("set_position", CORNER) in overlay.calls
    assert ("update", "start me") in overlay.calls


def test_notifier_presents_green_done_with_project_progress(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("Ship", color=(40, 80, 120))
    assert project is not None
    store.add("todo one", project=project.id)
    store.add("todo two", project=project.id)
    done_store = NotesStore(path=path, collection="done_notes")
    entry = store.read_entries_sorted()[0]
    store.move_at_to(0, "done_notes")
    moved = done_store.read_entries_sorted()[0]
    overlay = RecordingOverlay()
    notifier = WorkflowNotifier(overlay, hide_seconds=0.2)

    notifier.show_done(moved, store)

    completion = store.project_completion()[project.id]
    gauge = format_progress_bar(completion.percent)
    expected_line = f"{gauge} {completion.percent}% {completion.done}/{completion.total}"
    assert ("set_color", f"rgba({DONE_RGB[0]}, {DONE_RGB[1]}, {DONE_RGB[2]}, 0.94)") in overlay.calls
    assert ("set_position", CORNER) in overlay.calls
    update_text = next(call[1] for call in overlay.calls if call[0] == "update")
    assert moved.text in update_text
    assert expected_line in update_text


def test_done_toast_uses_a_five_second_read_window(tmp_path):
    """Green done toasts use the requested five-second auto-hide window."""
    store = NotesStore(tmp_path / "notes.json", collection="current_notes")
    store.add("read me slowly")
    entry = store.read_entries_sorted()[0]
    overlay = RecordingOverlay()
    notifier = WorkflowNotifier(overlay, hide_seconds=0.6)

    assert DONE_HIDE_SECONDS == pytest.approx(5.0)

    notifier.show_done(entry, store)
    pending = notifier._hide_timer
    assert pending is not None
    assert pending.interval == pytest.approx(5.0)

    notifier.show_in_progress(entry)
    assert notifier._hide_timer.interval == pytest.approx(0.6)
    notifier.wait_for_dismiss()


def test_notifier_auto_hides_after_duration():
    overlay = RecordingOverlay()
    notifier = WorkflowNotifier(overlay, hide_seconds=0.15)
    entry = MagicMock()
    entry.id = "id-1"
    entry.text = "toast"

    notifier.show_in_progress(entry)
    notifier.wait_for_dismiss()

    assert ("hide",) in overlay.calls
