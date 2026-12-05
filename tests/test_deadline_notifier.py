"""Tests for due-note notification configuration and delivery."""

from datetime import datetime, timezone

from src.notes.deadline_notifier import (
    DeadlineNotificationConfig,
    DeadlineNotifier,
)
from src.notes.browse_filter import BrowseFilterState
from src.notes.notes_store import NotesStore


class RecordingOverlay:
    def __init__(self):
        self.calls = []

    def set_color(self, color):
        self.calls.append(("color", color))

    def set_position(self, position):
        self.calls.append(("position", position))

    def set_hover_dim_enabled(self, enabled):
        self.calls.append(("hover_dim", enabled))

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))


def test_config_loads_defaults_when_file_is_missing(tmp_path):
    config = DeadlineNotificationConfig.load(tmp_path / "missing.json")

    assert config.rgb == (220, 70, 50)
    assert config.corner == "top-center"


def test_config_clamps_legacy_top_right_corner_to_top_center(tmp_path):
    path = tmp_path / "deadline-notifications.json"
    path.write_text(
        '{"rgb": [220, 70, 50], "corner": "top-right", "poll_seconds": 15}',
        encoding="utf-8",
    )

    config = DeadlineNotificationConfig.load(path)

    assert config.corner == "top-center"


def test_notifier_delivers_due_notes_with_configured_color_and_corner(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.add("submit report")
    store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")
    overlay = RecordingOverlay()
    notifier = DeadlineNotifier(
        store,
        overlay,
        DeadlineNotificationConfig(rgb=(1, 2, 3), corner="bottom-left"),
    )

    count = notifier.check_once(datetime(2030, 1, 1, tzinfo=timezone.utc))

    assert count == 1
    assert ("color", "rgba(1, 2, 3, 0.94)") in overlay.calls
    assert ("position", "bottom-left") in overlay.calls
    assert ("hover_dim", True) in overlay.calls
    assert ("update", "⏰ submit report") in overlay.calls
    assert ("show", "", False) not in overlay.calls
    assert ("hide",) not in overlay.calls

    assert notifier.check_once(datetime(2030, 1, 1, tzinfo=timezone.utc)) == 0


def test_notifier_only_delivers_todo_and_blocked_notes(tmp_path):
    """Scheduled and in-progress notes must not reach the deadline overlay."""
    path = tmp_path / "notes.json"
    stores = {
        collection: NotesStore(path, collection=collection)
        for collection in (
            "current_notes",
            "in_progress_notes",
            "scheduled_notes",
            "blocked_notes",
        )
    }
    for collection, store in stores.items():
        store.add(f"{collection} task")
        store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")

    overlay = RecordingOverlay()
    notifier = DeadlineNotifier(
        store=stores["current_notes"],
        overlay=overlay,
        config=DeadlineNotificationConfig(),
    )

    assert notifier.check_once(datetime(2030, 1, 1, tzinfo=timezone.utc)) == 2
    update_text = next(call[1] for call in overlay.calls if call[0] == "update")

    assert "⏰ current_notes task" in update_text
    assert "⏰ blocked_notes task" in update_text
    assert "in_progress_notes task" not in update_text
    assert "scheduled_notes task" not in update_text


def test_notifier_shows_due_todo_hidden_by_browse_filter(tmp_path):
    """Due alerts ignore browse filters so hidden overdue tasks remain visible."""
    path = tmp_path / "notes.json"
    store = NotesStore(path)
    visible_project = store.add_project("visible", (1, 2, 3))
    hidden_project = store.add_project("hidden", (4, 5, 6))
    assert visible_project is not None
    assert hidden_project is not None
    store.add("overdue hidden", project=hidden_project.id)
    store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")
    store.add("filter match", project=visible_project.id)
    store.write_browse_filters(BrowseFilterState(projects=[visible_project.id]))

    overlay = RecordingOverlay()
    notifier = DeadlineNotifier(store, overlay, DeadlineNotificationConfig())

    assert notifier.check_once(datetime(2030, 1, 1, tzinfo=timezone.utc)) == 1
    update_text = next(call[1] for call in overlay.calls if call[0] == "update")

    assert "⏰ overdue hidden" in update_text


def test_notifier_stays_visible_until_store_acknowledges_note(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.add("persistent")
    store.update_deadline_at(0, "2029-01-01T12:00:00+00:00")
    overlay = RecordingOverlay()
    notifier = DeadlineNotifier(store, overlay, DeadlineNotificationConfig())
    notifier.check_once(datetime(2030, 1, 1, tzinfo=timezone.utc))

    assert ("hide",) not in overlay.calls
    store.acknowledge_notification_at(0, datetime(2030, 1, 1, tzinfo=timezone.utc))

    assert overlay.calls[-1] == ("hide",)
