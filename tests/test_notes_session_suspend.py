"""Tests for parking a § session with Ctrl+Esc and resuming it later.

The invariant: Ctrl+Esc closes the overlay *without* throwing the screen away,
and the next browse opener (§+↑/↓/Home or §+wheel) lands on exactly the screen
that was parked — from any menu, editor, or picker. A normal Esc close keeps
its old meaning and leaves nothing parked.
"""

from unittest.mock import patch

from evdev import ecodes

from src.hotkey.notes_mode import NOTES_OVERLAY_COLOR
from src.hotkey.notes_session_suspend import capture_session, restore_session
from tests.test_notes_mode import _controller, _event, _type


def _ctrl_esc(controller):
    """Send the Ctrl+Esc park chord to the controller."""
    return controller.handle(
        _event(ecodes.KEY_ESC), shift_down=set(), ctrl_down=True
    )


def test_ctrl_esc_parks_the_browse_screen_and_closes_the_overlay(tmp_path):
    """Ctrl+Esc in the list closes notes mode but remembers the screen."""
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta", "gamma"])
    controller.enter_view(from_top=True, paginated=False)
    controller.cursor = 2

    _ctrl_esc(controller)

    assert controller.active is False
    assert ("hide",) in overlay.calls
    assert controller._suspended_session is not None
    assert controller._suspended_session.mode == "view"


def test_parked_browse_screen_comes_back_on_the_next_open(tmp_path):
    """The next §+↓ restores the parked cursor instead of a fresh list."""
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta", "gamma"])
    controller.enter_view(from_top=True, paginated=False)
    controller.cursor = 2
    _ctrl_esc(controller)

    controller.enter_view(from_top=True, paginated=False)

    assert controller.active is True
    assert controller.mode == "view"
    assert controller.cursor == 2
    assert controller._suspended_session is None


def test_wheel_open_also_resumes_the_parked_session(tmp_path):
    """§+wheel is a documented browse opener, so it resumes too."""
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.enter_view(from_top=True, paginated=False)
    controller.cursor = 1
    _ctrl_esc(controller)

    controller.open_for_wheel("down")

    assert controller.mode == "view"
    assert controller.cursor == 1


def test_parked_list_keeps_its_rows_and_shift_selection(tmp_path):
    """Shown rows and the Shift anchor return with the list.

    Parameters: tmp_path - isolated notes store.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta", "gamma"])
    controller.enter_view(from_top=True, paginated=False)
    controller.paginated, controller.revealed = True, 2
    controller.cursor, controller._shift_select_anchor = 1, 0

    snapshot = capture_session(controller)
    controller.paginated, controller.revealed = False, 3
    controller.cursor, controller._shift_select_anchor = 2, None
    restore_session(controller, snapshot)

    assert (controller.paginated, controller.revealed) == (True, 2)
    assert (controller.cursor, controller._shift_select_anchor) == (1, 0)
    print(None)


def test_half_typed_note_survives_being_parked(tmp_path):
    """A compose draft is restored with its text and cursor intact."""
    controller, _, store = _controller(tmp_path)
    controller.enter_compose()
    _type(controller, "hello")
    _ctrl_esc(controller)

    assert controller.active is False
    # Parking must not save the draft as a note.
    assert store.read_entries_sorted() == []

    controller.enter_view(from_top=True, paginated=False)

    assert controller.mode == "compose"
    assert controller._editor.buffer == "hello"
    assert controller._editor.cursor == len("hello")


def test_parked_submenu_screen_is_restored(tmp_path):
    """Parking from a submenu returns to that submenu, not the browse list."""
    controller, _, _ = _controller(tmp_path, notes=["alpha"])
    controller.enter_view(from_top=True, paginated=False)
    controller.mode = "project"
    controller.cursor = 0
    _ctrl_esc(controller)

    controller.enter_view(from_top=True, paginated=False)

    assert controller.mode == "project"


def test_normal_esc_close_leaves_nothing_parked(tmp_path):
    """Quitting with plain Esc keeps the old behavior: a fresh list next time."""
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta", "gamma"])
    controller.enter_view(from_top=True, paginated=False)
    controller.cursor = 2

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller._suspended_session is None

    controller.enter_view(from_top=True, paginated=False)

    assert controller.mode == "view"
    assert controller.cursor == 0


def test_resumed_session_closes_normally_with_esc(tmp_path):
    """After a resume, Esc closes for real rather than re-parking."""
    controller, overlay, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.enter_view(from_top=True, paginated=False)
    controller.cursor = 1
    _ctrl_esc(controller)
    controller.enter_view(from_top=True, paginated=False)

    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())

    assert controller.active is False
    assert controller._suspended_session is None
    assert ("hide",) in overlay.calls


def test_ctrl_esc_is_inert_while_notes_mode_is_closed(tmp_path):
    """With no session on screen there is nothing to park."""
    controller, _, _ = _controller(tmp_path, notes=["alpha"])

    assert _ctrl_esc(controller) == (False, None, None)
    assert controller._suspended_session is None


def test_external_edit_handoff_is_never_parked(tmp_path):
    """A VS Code round-trip owns the session, so Ctrl+Esc leaves it alone."""
    controller, _, _ = _controller(tmp_path, notes=["alpha"])
    controller.enter_view(from_top=True, paginated=False)
    controller._external_edit_in_progress = True

    _ctrl_esc(controller)

    assert controller._suspended_session is None
    assert controller.active is True


def test_resume_restores_the_overlay_color_of_the_parked_mode(tmp_path):
    """The restored screen is redrawn in its own color, not a stale one."""
    controller, overlay, _ = _controller(tmp_path, notes=["alpha"])
    controller.enter_view(from_top=True, paginated=False)
    _ctrl_esc(controller)

    controller.enter_view(from_top=True, paginated=False)

    colors = [call[1] for call in overlay.calls if call[0] == "set_color"]
    assert colors[-1] == NOTES_OVERLAY_COLOR


def test_snapshot_copies_containers_so_teardown_cannot_empty_it(tmp_path):
    """Capture copies lists/dicts one level deep; clearing the live state is safe."""
    controller, _, _ = _controller(tmp_path, notes=["alpha", "beta"])
    controller.enter_view(from_top=True, paginated=False)
    entries = list(controller.entries)

    snapshot = capture_session(controller)
    controller.entries.clear()

    assert snapshot.attributes["entries"] == entries

    restore_session(controller, snapshot)

    assert controller.entries == entries


def test_restore_ignores_attributes_the_controller_no_longer_has(tmp_path):
    """A snapshot from an older build cannot inject unknown fields."""
    controller, _, _ = _controller(tmp_path, notes=["alpha"])
    controller.enter_view(from_top=True, paginated=False)
    snapshot = capture_session(controller)
    snapshot.attributes["_removed_in_a_later_build"] = 1

    restore_session(controller, snapshot)

    assert not hasattr(controller, "_removed_in_a_later_build")


def test_capture_skips_collaborators_and_transient_state(tmp_path):
    """Stores, overlays, threads, and popups are never part of a snapshot."""
    controller, _, _ = _controller(tmp_path, notes=["alpha"])
    controller.enter_view(from_top=True, paginated=False)

    snapshot = capture_session(controller)

    assert "store" not in snapshot.attributes
    assert "overlay" not in snapshot.attributes
    assert "translator" not in snapshot.attributes
    assert "logger" not in snapshot.attributes


def test_parking_keeps_compose_draft_images_on_disk(tmp_path):
    """The draft is coming back, so its pasted images must not be discarded."""
    controller, _, _ = _controller(tmp_path)
    controller.enter_compose()
    controller._compose_images = ["/tmp/pasted-1.png"]

    with patch.object(controller.image_manager, "discard_draft_images") as discard:
        _ctrl_esc(controller)

    assert discard.call_count == 0
    assert controller._suspended_session.attributes["_compose_images"] == [
        "/tmp/pasted-1.png"
    ]
