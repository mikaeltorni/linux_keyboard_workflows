"""Regression tests for todo promote (Right arrow) input-safety invariants.

Reproduces the desktop-wide keyboard/mouse freeze caused by
``SubprocessOverlayController.present_corner_toast`` re-entering a
non-reentrant stdin lock while the evdev hotkey thread was already inside that
lock during workflow toast presentation.
"""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

from evdev import ecodes

from src.notes.workflow_notifier import WorkflowNotifier
from src.overlay.overlay_controller import SubprocessOverlayController

from tests.test_notes_mode import _controller, _event


def _mock_subprocess_overlay() -> tuple[SubprocessOverlayController, MagicMock]:
    proc = MagicMock()
    proc.stdin = MagicMock()
    proc.poll.return_value = None
    proc.pid = 99
    return SubprocessOverlayController(spawn=lambda: proc), proc


def test_present_corner_toast_does_not_deadlock_on_hotkey_thread():
    """Batching stdin writes must not re-enter the controller lock (regression)."""
    controller, proc = _mock_subprocess_overlay()
    hotkey_id = threading.get_ident()
    error: list[BaseException] = []

    def _present():
        try:
            controller.present_corner_toast(
                "start me",
                corner="top-center",
                color="rgba(1, 2, 3, 0.94)",
            )
        except BaseException as exc:  # pragma: no cover - failure path
            error.append(exc)

    worker = threading.Thread(target=_present, name="hotkey-thread-sim")
    worker.start()
    worker.join(timeout=1.0)
    assert not worker.is_alive(), "present_corner_toast deadlocked the hotkey thread"
    assert not error
    assert threading.get_ident() == hotkey_id
    # Writes now happen on the controller's background writer thread: wait for
    # the batch to land before asserting. The toast must not deadlock either the
    # presenting thread or the hotkey thread it runs on.
    controller.flush()
    written = b"".join(
        call.args[0] for call in proc.stdin.write.call_args_list
    ).decode("utf-8")
    assert "COLOR rgba(1, 2, 3, 0.94)\n" in written
    assert "POSITION top-center\n" in written
    assert "UPDATE start me\n" in written
    # COLOR/POSITION/UPDATE are each written and flushed in the batched frame.
    assert proc.stdin.flush.call_count == 1


def test_right_on_todo_promote_returns_promptly_with_workflow_toast(tmp_path):
    """Promote moves the note, shows the toast, and keeps routing responsive."""
    toast_overlay, toast_proc = _mock_subprocess_overlay()
    notifier = WorkflowNotifier(toast_overlay, hide_seconds=0.2)
    controller, browse_overlay, store = _controller(
        tmp_path, notes=["start me"], workflow_notifier=notifier
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())
    assert decision == (False, None, None)
    assert store.read_newest_first() == []
    assert controller.in_progress_store.read_newest_first() == ["start me"]
    assert "▶ start me" in browse_overlay.last_update()
    # The toast is written on the controller's background thread; flush so the
    # mock process records the writes before we assert on them.
    toast_overlay.flush()
    written = b"".join(
        call.args[0] for call in toast_proc.stdin.write.call_args_list
    ).decode("utf-8")
    assert "UPDATE start me\n" in written

    forwarded: list[MagicMock] = []

    def _forward(event):
        forwarded.append(event)
        return True, None, None

    alt_release, _, _ = controller.handle(
        _event(ecodes.KEY_RIGHTALT, value=0),
        shift_down=set(),
        forwarded_down={ecodes.KEY_RIGHTALT},
        forward=_forward,
    )
    assert alt_release is True
    assert forwarded and forwarded[0].code == ecodes.KEY_RIGHTALT

    assert controller.handle(
        _event(ecodes.KEY_RIGHT, value=0), shift_down=set()
    ) == (False, None, None)


def test_workflow_notifier_show_in_progress_uses_corner_toast_batch(tmp_path):
    """The shipped workflow path must drive the real corner-toast batching API."""
    overlay, proc = _mock_subprocess_overlay()
    notifier = WorkflowNotifier(overlay, hide_seconds=0.2)
    entry = MagicMock()
    entry.id = "note-1"
    entry.text = "ship it"

    worker = threading.Thread(target=notifier.show_in_progress, args=(entry,))
    worker.start()
    worker.join(timeout=1.0)
    assert not worker.is_alive()
    # The toast is written on the overlay controller's background thread; flush
    # before asserting the mock recorded the writes.
    overlay.flush()
    written = b"".join(
        call.args[0] for call in proc.stdin.write.call_args_list
    ).decode("utf-8")
    assert "POSITION top-center\n" in written
    assert "UPDATE ship it\n" in written