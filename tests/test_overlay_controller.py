"""Tests for the subprocess overlay controller and its headless fallback.

The controller is exercised against a fake process so the command protocol can
be asserted without spawning GTK. A guarded end-to-end test runs the real helper
when a display and PyGObject interpreter are available.
"""

import io
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.overlay import overlay_controller as oc  # noqa: E402
from src.overlay.overlay_controller import (  # noqa: E402
    SubprocessOverlayController,
    build_overlay_controller,
)
from src.overlay.overlay_protocol import NullOverlayController, OverlayController  # noqa: E402


class FakeStdin(io.BytesIO):
    """In-memory stdin that records everything written and flushed."""

    def __init__(self):
        super().__init__()
        self.flushed = False

    def flush(self):  # noqa: D401 - simple flag setter
        self.flushed = True


class FakeProcess:
    """Minimal stand-in for subprocess.Popen used to capture commands."""

    def __init__(self):
        self.stdin = FakeStdin()
        self.pid = 4321
        self._alive = True

    def poll(self):
        return None if self._alive else 0

    def wait(self, timeout=None):
        self._alive = False
        return 0

    def kill(self):
        self._alive = False

    def commands(self):
        """Return the decoded command lines written so far."""
        return self.stdin.getvalue().decode("utf-8").splitlines()


def _controller_with_fake():
    proc = FakeProcess()
    controller = SubprocessOverlayController(spawn=lambda: proc)
    return controller, proc


def test_controller_is_overlay_controller():
    """The subprocess controller must implement the overlay interface."""
    controller, _ = _controller_with_fake()
    assert isinstance(controller, OverlayController)


def test_show_writes_show_command():
    """show() must emit a SHOW line to the helper."""
    controller, proc = _controller_with_fake()
    controller.show()
    controller.flush()
    assert proc.commands() == ["SHOW"]


def test_show_with_initial_text_also_updates():
    """show(text) must emit SHOW followed by an UPDATE carrying the text."""
    controller, proc = _controller_with_fake()
    controller.show("ab")
    controller.flush()
    assert proc.commands() == ["SHOW", "UPDATE ab"]


def test_show_centered_writes_centered_show_command():
    """show(centered=True) must request overlay-monitor centring."""
    controller, proc = _controller_with_fake()
    controller.show(centered=True)
    controller.flush()
    assert proc.commands() == ["SHOW CENTER"]


def test_centered_show_does_not_enable_notification_hover_dimming():
    """Centered notes UI must not opt into the transient-toast hover effect."""
    controller, proc = _controller_with_fake()
    controller.show(centered=True)
    controller.flush()
    assert "HOVER ON" not in proc.commands()


def test_update_writes_update_command():
    """update() must emit an UPDATE line carrying the buffer."""
    controller, proc = _controller_with_fake()
    controller.update("cpa")
    controller.flush()
    assert proc.commands() == ["UPDATE cpa"]


def test_update_debug_io_runs_only_on_writer_thread(monkeypatch):
    """Large UPDATE diagnostics must stay off the evdev caller thread."""
    calls: list[tuple[int, str]] = []
    recorded = threading.Event()
    caller_thread = threading.get_ident()

    def record_debug(message: str) -> None:
        calls.append((threading.get_ident(), message))
        recorded.set()

    monkeypatch.setattr(oc, "_ctrl_debug", record_debug)
    controller, _ = _controller_with_fake()
    payload = "private note payload " * 500

    controller.update(payload)

    assert recorded.wait(timeout=1.0)
    assert all(thread_id != caller_thread for thread_id, _ in calls)
    assert all(payload not in message for _, message in calls)
    controller.shutdown()


def test_hide_writes_hide_command():
    """hide() must emit a HIDE line."""
    controller, proc = _controller_with_fake()
    controller.hide()
    controller.flush()
    assert proc.commands() == ["HIDE"]


def test_present_corner_toast_batches_commands_under_one_lock():
    """Corner toasts must emit COLOR, POSITION, SHOW, then UPDATE without deadlocking."""
    controller, proc = _controller_with_fake()
    controller.present_corner_toast(
        "start me",
        corner="top-right",
        color="rgba(234, 179, 8, 0.94)",
    )
    controller.flush()
    assert proc.commands() == [
        "HOVER ON",
        "COLOR rgba(234, 179, 8, 0.94)",
        "POSITION top-right",
        "SHOW",
        "UPDATE start me",
    ]
    assert proc.stdin.flushed is True


def test_present_corner_toast_shows_after_an_explicit_hide():
    """A toast presented right after hide() must remap the overlay.

    Regression: presenters hide the overlay before rendering, which latches the
    helper's ``_hidden_by_command`` guard. Without an explicit ``SHOW`` in the
    batch, the helper refuses to remap on ``UPDATE`` and the toast (e.g. the
    similar-notes list on write) is never drawn.
    """
    controller, proc = _controller_with_fake()
    controller.hide()
    controller.present_corner_toast("1.00  Add", corner="top-center")
    controller.flush()
    commands = proc.commands()
    assert commands == ["HIDE", "HOVER ON", "POSITION top-center", "SHOW", "UPDATE 1.00  Add"]
    # SHOW must precede UPDATE: SHOW clears the label text in the helper.
    assert commands.index("SHOW") < commands.index("UPDATE 1.00  Add")


def test_hover_dimming_can_be_disabled_explicitly():
    """The notification capability can be turned off without changing placement."""
    controller, proc = _controller_with_fake()
    controller.set_hover_dim_enabled(False)
    controller.flush()
    assert proc.commands() == ["HOVER OFF"]


def test_shutdown_quits_and_reaps_process():
    """shutdown() must emit QUIT and stop treating the process as alive."""
    controller, proc = _controller_with_fake()
    controller.shutdown()
    assert "QUIT" in proc.commands()
    assert proc.poll() == 0


def test_commands_dropped_after_process_dies():
    """Writes must be silently dropped once the helper has exited."""
    controller, proc = _controller_with_fake()
    proc._alive = False
    controller.show()  # should be a no-op, not raise
    assert proc.commands() == []


def test_factory_returns_overlay_controller_instance():
    """The factory must always return some OverlayController."""
    overlay = build_overlay_controller()
    assert isinstance(overlay, OverlayController)
    overlay.shutdown()


def test_overlay_helper_environment_forces_x11_when_display_is_available():
    """The helper must use XWayland so GTK absolute positioning is honoured."""
    parent_environment = {
        "DISPLAY": ":0",
        "WAYLAND_DISPLAY": "wayland-0",
        "GDK_BACKEND": "wayland",
        "UNCHANGED": "value",
    }

    helper_environment = oc._overlay_helper_environment(parent_environment)

    assert helper_environment == {
        "DISPLAY": ":0",
        "WAYLAND_DISPLAY": "wayland-0",
        "GDK_BACKEND": "x11",
        "UNCHANGED": "value",
    }
    assert parent_environment["GDK_BACKEND"] == "wayland"


def test_overlay_helper_environment_preserves_wayland_without_x_display():
    """Wayland-only sessions must retain their configured GTK backend."""
    parent_environment = {
        "WAYLAND_DISPLAY": "wayland-0",
        "GDK_BACKEND": "wayland",
    }

    helper_environment = oc._overlay_helper_environment(parent_environment)

    assert helper_environment == parent_environment
    assert helper_environment is not parent_environment


def test_overlay_helper_environment_recovers_newest_mutter_xauthority(tmp_path):
    """Reboot-started helpers must recover Mutter's current XWayland cookie."""
    stale_authority = tmp_path / ".mutter-Xwaylandauth.stale"
    current_authority = tmp_path / ".mutter-Xwaylandauth.current"
    stale_authority.write_text("stale", encoding="utf-8")
    current_authority.write_text("current", encoding="utf-8")
    os.utime(stale_authority, ns=(1_000_000_000, 1_000_000_000))
    os.utime(current_authority, ns=(2_000_000_000, 2_000_000_000))

    helper_environment = oc._overlay_helper_environment(
        {"DISPLAY": ":0", "XDG_RUNTIME_DIR": str(tmp_path)}
    )

    assert helper_environment["XAUTHORITY"] == str(current_authority)


def test_overlay_helper_environment_preserves_explicit_xauthority(tmp_path):
    """An explicitly supplied authority file must remain authoritative."""
    explicit_authority = tmp_path / "explicit-xauthority"
    mutter_authority = tmp_path / ".mutter-Xwaylandauth.current"
    mutter_authority.write_text("current", encoding="utf-8")

    helper_environment = oc._overlay_helper_environment(
        {
            "DISPLAY": ":0",
            "XDG_RUNTIME_DIR": str(tmp_path),
            "XAUTHORITY": str(explicit_authority),
        }
    )

    assert helper_environment["XAUTHORITY"] == str(explicit_authority)


def test_factory_falls_back_to_null_without_display(monkeypatch):
    """With no display environment the factory returns a NullOverlayController."""
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("KBW_DISABLE_OVERLAY", raising=False)
    overlay = oc.build_overlay_controller()
    assert isinstance(overlay, NullOverlayController)


def test_factory_falls_back_to_null_when_overlay_disabled(monkeypatch):
    """The overlay can be disabled without disabling the hotkey interceptor."""
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("KBW_DISABLE_OVERLAY", "1")
    overlay = oc.build_overlay_controller()
    assert isinstance(overlay, NullOverlayController)


def test_factory_falls_back_to_null_without_gi(monkeypatch):
    """With no PyGObject interpreter the factory returns a NullOverlayController."""
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("KBW_DISABLE_OVERLAY", raising=False)
    monkeypatch.setattr(oc, "_find_gi_interpreter", lambda: None)
    overlay = oc.build_overlay_controller()
    assert isinstance(overlay, NullOverlayController)


@pytest.mark.skipif(
    not os.environ.get("DISPLAY") or oc._find_gi_interpreter() is None,
    reason="No display or PyGObject interpreter available",
)
def test_real_helper_lifecycle_does_not_raise(monkeypatch):
    """Spawning the real helper and driving it must not raise or hang.

    Parameters: monkeypatch - opts this test into a real overlay process.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    monkeypatch.delenv("KBW_DISABLE_OVERLAY", raising=False)
    controller = build_overlay_controller()
    try:
        assert isinstance(controller, SubprocessOverlayController)
        controller.show("")
        controller.update("c")
        controller.update("cp")
        time.sleep(0.3)
        controller.hide()
        time.sleep(0.1)
    finally:
        controller.shutdown()
    print(None)


class _BoundedStdin(io.BytesIO):
    """Fake stdin with a fixed OS-pipe-like buffer that blocks when full.

    Mirrors the real ``subprocess.PIPE``: ``write`` raises ``BlockIOError`` once
    the in-flight byte budget is exhausted, exactly like a real pipe whose
    reader (the GTK helper) has not drained it yet. This lets the tests replay
    the autorepeat flood that used to freeze the evdev thread.
    """

    def __init__(self, budget: int = 1024):
        super().__init__()
        self._budget = budget
        self._pending = 0
        self.flushed = False

    def write(self, data):  # noqa: D401 - simulate a blocking kernel pipe
        encoded = data if isinstance(data, (bytes, bytearray)) else str(data).encode()
        if self._pending + len(encoded) > self._budget:
            raise BlockIOError("pipe would block")
        self._pending += len(encoded)
        return super().write(encoded)

    def flush(self):  # noqa: D401 - release the OS pipe budget like a draining reader
        self.flushed = True
        self._pending = 0


class _BoundedProcess:
    """Minimal Popen stand-in backed by a :class:`_BoundedStdin`."""

    def __init__(self, budget: int = 1024):
        self.stdin = _BoundedStdin(budget=budget)
        self.pid = 5555
        self._alive = True

    def poll(self):
        return None if self._alive else 0

    def wait(self, timeout=None):
        self._alive = False
        return 0

    def kill(self):
        self._alive = False

    def commands(self):
        """Decode the lines the controller has flushed so far."""
        return self.stdin.getvalue().decode("utf-8").splitlines()


def _controller_with_bounded_process(budget: int = 1024):
    proc = _BoundedProcess(budget=budget)
    controller = SubprocessOverlayController(spawn=lambda: proc)
    return controller, proc


def test_update_returns_without_blocking_when_pipe_fills():
    """A flood of updates (autorepeat) must not block the calling thread.

    Reproduces the notes-menu lag: holding Up/Down autorepeats the key, the
    helper cannot drain the pipe fast enough, and a synchronous ``write().flush()``
    would stall the evdev loop — freezing keyboard and pointer input. The
    controller must hand writes to a background thread and return immediately.
    """
    controller, proc = _controller_with_bounded_process(budget=512)
    controller.show()
    # Drain the small SHOW frame so the budget is free again.
    controller.flush()
    start = time.perf_counter()
    for _ in range(500):
        controller.update("a" * 40)
    elapsed = time.perf_counter() - start
    # The enqueue must be negligible even though the writer is busy flushing a
    # full pipe behind it. Blocking here is exactly the notes-menu freeze.
    assert elapsed < 0.2, f"update() blocked the caller for {elapsed*1000:.0f}ms"
    # The latest frame must eventually reach the helper.
    controller.flush()
    assert "UPDATE " + "a" * 40 in proc.commands()


def test_update_coalesces_to_latest_frame_under_flood():
    """Only the most recent UPDATE must be rendered, not every stale frame.

    Coalescing bounds the GTK rebuilds to one per frame regardless of how many
    autorepeat events arrived while the helper was still drawing.
    """
    controller, proc = _controller_with_bounded_process(budget=256)
    controller.show()
    controller.flush()
    for i in range(100):
        controller.update(f"frame {i}")
    controller.flush()
    updates = [c for c in proc.commands() if c.startswith("UPDATE ")]
    assert updates  # at least one frame rendered
    # The final visible frame is the most recent requested one.
    assert updates[-1] == "UPDATE frame 99"
    # Consecutive UPDATEs coalesce: the many autorepeat frames collapse so the
    # helper is asked to redraw far fewer times than events arrived.
    assert len(updates) < 50


def test_update_redraws_are_paced_when_helper_pipe_stays_fast(monkeypatch):
    """Fast pipes must not make GTK redraw faster than the display can present."""
    monkeypatch.setattr(
        oc,
        "_OVERLAY_FRAME_INTERVAL_SECONDS",
        0.01,
        raising=False,
    )
    controller, proc = _controller_with_fake()
    controller.update("seed")
    controller.flush()

    for index in range(40):
        controller.update(f"frame {index}")
        # Yield to the writer so queue coalescing alone cannot collapse the
        # flood; frame pacing must bound writes even when stdin accepts them.
        time.sleep(0.001)
    controller.flush(timeout=1.0)

    updates = [line for line in proc.commands() if line.startswith("UPDATE ")]
    assert updates[-1] == "UPDATE frame 39"
    assert len(updates) <= 8


def test_ordered_commands_still_preserve_show_before_updates():
    """SHOW/HIDE/COLOR/POSITION ordering is preserved under async writes."""
    controller, proc = _controller_with_bounded_process(budget=4096)
    controller.show("seed")
    controller.set_color("rgba(1,2,3,0.9)")
    controller.update("body")
    controller.hide()
    controller.flush()
    commands = proc.commands()
    # show("seed") emits SHOW + UPDATE seed; the explicit COLOR and UPDATE follow,
    # and HIDE is last. Non-UPDATE commands are never coalesced, so order holds.
    assert commands[:4] == ["SHOW", "UPDATE seed", "COLOR rgba(1,2,3,0.9)", "UPDATE body"]
    assert commands[-1] == "HIDE"


def test_present_corner_toast_does_not_deadlock_from_hotkey_thread():
    """Batched corner-toast writes must not re-enter the writer lock."""
    controller, proc = _controller_with_bounded_process(budget=4096)
    error: list[BaseException] = []

    def _present():
        try:
            controller.present_corner_toast(
                "start me", corner="top-center", color="rgba(1, 2, 3, 0.94)"
            )
        except BaseException as exc:  # pragma: no cover - failure path
            error.append(exc)

    import threading

    worker = threading.Thread(target=_present, name="hotkey-thread-sim")
    worker.start()
    worker.join(timeout=1.0)
    assert not worker.is_alive(), "present_corner_toast deadlocked the hotkey thread"
    assert not error
    controller.flush()
    written = proc.commands()
    assert "COLOR rgba(1, 2, 3, 0.94)" in written
    assert "POSITION top-center" in written
    assert "UPDATE start me" in written


def test_shutdown_joins_writer_thread():
    """shutdown() must stop the background writer and reap the helper."""
    controller, proc = _controller_with_bounded_process(budget=4096)
    controller.show()
    controller.update("x")
    controller.shutdown()
    # shutdown must not hang and must send QUIT.
    controller.flush()
    assert "QUIT" in proc.commands()


def test_history_center_command_includes_scoped_viewport_dimensions():
    """Queue fixed viewport operands without blocking the hotkey thread.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from unittest.mock import Mock
    controller = SubprocessOverlayController.__new__(SubprocessOverlayController)
    controller._enqueue = Mock()
    controller.set_center_at(700, 400, 900, 540)
    controller._enqueue.assert_called_once_with("CENTER_AT 700 400 900 540")
    controller._enqueue.reset_mock()
    controller.set_center_at(700, 400)
    controller._enqueue.assert_called_once_with("CENTER_AT 700 400")
    print(None)
