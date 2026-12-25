"""Controller that drives the overlay helper subprocess.

The interceptor runs inside an isolated ``uv`` environment without PyGObject, so
the GTK overlay lives in a separate process started with the *system* Python
interpreter (see :mod:`overlay_helper`). This controller launches that helper
and feeds it newline-delimited commands, implementing the OverlayController
interface used by the interceptor pipeline.

Components:
    - SubprocessOverlayController: Spawns and drives the overlay helper process
      from a background writer thread so the hotkey (evdev) thread never blocks on
      pipe I/O.
    - build_overlay_controller: Factory returning a working controller for the
      current environment, or a NullOverlayController when no GUI is possible.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Mapping, Optional

from .debug_log import append_debug_line
from .overlay_protocol import NullOverlayController, OverlayController
from .text_protocol import escape_overlay_text

# Interpreter candidates probed (in order) for a PyGObject-capable Python. The
# system interpreter is preferred because the app's own venv lacks ``gi``.
_PYTHON_CANDIDATES = (
    os.environ.get("KBW_OVERLAY_PYTHON"),
    "/usr/bin/python3",
    "python3",
)

# GTK cannot present more than one useful state per display frame. Pacing large
# notes redraws at 60 Hz lets repeated navigation events collapse to the newest
# frame instead of spending a core laying out invisible intermediate states.
_OVERLAY_FRAME_INTERVAL_SECONDS = 1.0 / 60.0


def _current_mutter_xauthority(runtime_directory: str | None) -> str | None:
    """Return the newest safe Mutter XWayland authority file, when present.

    GNOME creates the display cookie inside ``XDG_RUNTIME_DIR`` but user
    services started at login do not consistently inherit its generated path.
    Only regular files owned by the current user are eligible, preventing a
    symlink or cross-user file from being injected into the helper environment.

    Args:
        runtime_directory: Per-user runtime directory advertised by the session.

    Returns:
        The newest eligible authority path, or ``None`` when none is available.
    """
    if not runtime_directory:
        return None
    candidates: list[tuple[int, Path]] = []
    try:
        paths = Path(runtime_directory).glob(".mutter-Xwaylandauth.*")
        for path in paths:
            file_stat = path.lstat()
            if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_uid != os.getuid():
                continue
            candidates.append((file_stat.st_mtime_ns, path))
    except OSError:
        return None
    if not candidates:
        return None
    return str(max(candidates, key=lambda candidate: candidate[0])[1])


def _overlay_helper_environment(
    environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build an isolated environment that permits deterministic GTK placement.

    GTK3 top-level windows cannot request absolute coordinates from a Wayland
    compositor. When XWayland is available through ``DISPLAY``, selecting the
    X11 backend for the helper makes its existing ``move()`` calls authoritative
    without changing the backend used by the interceptor or any other process.
    Wayland-only sessions retain their inherited backend as a safe fallback.

    Args:
        environment: Parent environment to copy, or the current process
            environment when omitted.

    Returns:
        A new subprocess environment mapping.
    """
    helper_environment = dict(os.environ if environment is None else environment)
    if helper_environment.get("DISPLAY"):
        helper_environment["GDK_BACKEND"] = "x11"
        if not helper_environment.get("XAUTHORITY"):
            xauthority = _current_mutter_xauthority(
                helper_environment.get("XDG_RUNTIME_DIR")
            )
            if xauthority:
                helper_environment["XAUTHORITY"] = xauthority
    return helper_environment


def _ctrl_debug(message: str) -> None:
    """Append a line to the overlay debug log when the env var is set (no-op otherwise)."""
    path = os.environ.get("KBW_OVERLAY_DEBUG")
    if not path:
        return
    try:
        append_debug_line(path, f"{time.time():.3f} CTRL {message}\n")
    except Exception:
        pass


def _command_debug_summary(command: str) -> str:
    """Return a bounded diagnostic label for one overlay protocol command.

    UPDATE frames can contain the entire notes viewport. Diagnostics report
    their encoded size instead of copying private note text into the log; other
    short control commands remain visible verbatim.

    Args:
        command: Protocol command without its trailing newline.

    Returns:
        A compact command label suitable for ``overlay_debug.log``.
    """
    if command.startswith("UPDATE "):
        return f"_write UPDATE chars={len(command) - len('UPDATE ')}"
    return f"_write {command!r}"


class SubprocessOverlayController(OverlayController):
    """Drive the overlay helper process over its stdin command protocol.

    Commands are newline-delimited UTF-8 (see :mod:`overlay_helper`). All writes
    are handed to a dedicated background writer thread, so the caller (the evdev
    hotkey thread) returns immediately and never blocks on a full pipe. This is
    what prevents the notes-menu lag: holding Up/Down autorepeats the key, and a
    synchronous ``write().flush()`` would stall the evdev loop behind the GTK
    helper while it rebuilt the widget tree for every stale frame, freezing
    keyboard and pointer input. The writer coalesces repeated ``UPDATE`` commands
    (latest-wins) and paces them to the display frame rate, so only useful states
    are rendered while non-UPDATE commands (SHOW/HIDE/COLOR/POSITION/QUIT) always
    queue in order and are never dropped. Writes fail closed: if the helper has
    died, pending commands are silently dropped so a missing overlay never
    crashes the interceptor.
    """

    def __init__(
        self,
        spawn: Optional[Callable[[], subprocess.Popen]] = None,
        logger=None,
        *,
        helper_module: str = "src.overlay.overlay_helper",
        helper_program: Path | None = None,
    ):
        """Start the helper process.

        Parameters: self - controller; spawn - optional process factory;
        logger - shared logger; helper_module - stdin protocol renderer to start;
        helper_program - native renderer to start instead.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} spawn={spawn} logger={logger} helper_module={helper_module} helper_program={helper_program}")
        super().__init__(logger)
        self._helper_module = helper_module
        self._helper_program = helper_program
        self._lock = threading.Lock()
        self._spawn = spawn or self._default_spawn
        self._process: Optional[subprocess.Popen] = self._spawn()
        # Background writer state. ``_queue`` batches protocol command lines; the
        # writer thread drains it and flushes to the helper's stdin. Consecutive
        # UPDATE frames coalesce in-place (see :meth:`_enqueue`), bounding GTK
        # rebuilds to one-per-frame under autorepeat.
        self._queue: list[str] = []
        self._cv = threading.Condition(self._lock)
        self._stop = False
        self._writer_busy = False
        self._last_update_write_at = 0.0
        self._writer = threading.Thread(
            target=self._writer_loop, name="overlay-writer", daemon=True
        )
        self._writer.start()
        self.log_entry(
            "overlay_controller.py_SubprocessOverlayController.__init__",
            pid=getattr(self._process, "pid", None),
        )
        print(None)

    def _default_spawn(self) -> subprocess.Popen:
        """Launch the native helper, or the GTK one with a PyGObject-capable interpreter.

        Parameters: self - controller owning the selected renderer.
        Returns: started helper subprocess.
        """
        print(f"self={object.__repr__(self)}")
        if self._helper_program is not None:
            command = [str(self._helper_program)]
        else:
            interpreter = _find_gi_interpreter()
            if interpreter is None:
                raise RuntimeError("No PyGObject-capable Python interpreter found.")
            command = [interpreter, "-m", self._helper_module]
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        helper_environment = _overlay_helper_environment()
        self.log_entry(
            "overlay_controller.py__default_spawn",
            backend=helper_environment.get("GDK_BACKEND", "default"),
            display_available=bool(helper_environment.get("DISPLAY")),
            xauthority_available=bool(helper_environment.get("XAUTHORITY")),
        )
        process = subprocess.Popen(
            command,
            cwd=project_root,
            env=helper_environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(process)
        return process

    def show(self, initial_text: str = "", centered: bool = False) -> None:
        """Show the overlay, optionally seeding it with ``initial_text``.

        Args:
            initial_text: Text to seed the overlay with; empty by default.
            centered: Retained for API compatibility. Placement is always centred
                on the configured primary monitor; this flag only selects the
                protocol verb.
        """
        self._send("SHOW CENTER" if centered else "SHOW")
        if initial_text:
            self._send(f"UPDATE {escape_overlay_text(initial_text)}")

    def update(self, text: str) -> None:
        """Replace the overlay text without blocking the caller.

        The escaped payload is handed to the background writer thread, which
        flushes it to the helper's stdin. Repeated ``update`` calls coalesce to
        a single latest frame, so a burst of autorepeat navigation events only
        ever triggers as many GTK redraws as the helper can service.

        Args:
            text: The full captured buffer to display.
        """
        self._enqueue(f"UPDATE {escape_overlay_text(text)}")

    def hide(self) -> None:
        """Hide the overlay."""
        self._enqueue("HIDE")

    def set_color(self, color: str | None) -> None:
        """Override the overlay background color, or reset it with None.

        Args:
            color: A CSS color string to apply, or ``None`` to restore default styling.
        """
        self._enqueue(f"COLOR {color}" if color else "COLOR default")

    def set_position(self, position: str | None) -> None:
        """Place subsequent updates at center or an overlay-monitor corner."""
        self._enqueue(f"POSITION {position or 'center'}")

    def set_center_at(self, x: int, y: int, width: int | None = None, height: int | None = None) -> None:
        """Arm absolute center for the next centered SHOW presentation.

        Used by the § + 0 vibe confirm so the green popup is centred on the
        focused kitty console rather than the primary monitor alone. The helper
        keeps the absolute point for UPDATEs of that presentation only; HIDE or
        a later plain SHOW CENTER without a fresh CENTER_AT returns to primary.

        Parameters: self - instance receiving the operation;
        x - Absolute screen X of the desired overlay centre.;
        y - Absolute screen Y of the desired overlay centre.;
        width - optional viewport width in pixels;
        height - optional viewport height in pixels
        Returns: None.

        """
        print(f"self={object.__repr__(self)} x={x} y={y} width={width} height={height}")
        suffix = f" {int(width)} {int(height)}" if width is not None and height is not None else ""
        self._enqueue(f"CENTER_AT {int(x)} {int(y)}{suffix}")
        print(None)

    def set_above_taskbar_at(self, x: int, y: int) -> None:
        """Arm placement just above the taskbar for the next centered SHOW.

        Parameters: self - instance receiving the operation; x - screen X to centre on;
            y - screen Y selecting the monitor.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y}")
        self._enqueue(f"ABOVE_TASKBAR_AT {int(x)} {int(y)}")
        print(None)

    def set_hover_dim_enabled(self, enabled: bool) -> None:
        """Opt this overlay into or out of notification hover dimming.

        Hover dimming is disabled by default so centered notes and other
        persistent UI remain fully opaque. Notification presenters explicitly
        enable it before rendering a corner toast.

        Args:
            enabled: ``True`` to dim while hovered, ``False`` to stay opaque.
        """
        self._enqueue("HOVER ON" if enabled else "HOVER OFF")

    def present_corner_toast(
        self,
        text: str,
        *,
        corner: str = "top-center",
        color: str | None = None,
    ) -> None:
        """Show one corner notification with placement applied before layout.

        HOVER/COLOR/POSITION/SHOW/UPDATE are queued together (in order) and
        applied under a single lock in the writer thread so corner width caps
        are in effect before GTK measures the text. The batch is never coalesced
        with other frames, so the toast is always drawn in full.

        The explicit ``SHOW`` is required: presenters hide the overlay before
        rendering a toast, and the helper deliberately refuses to remap a
        window that was hidden by command when a bare ``UPDATE`` arrives (so a
        late frame cannot resurrect a dismissed popup). ``SHOW`` clears the
        helper's label, so it must be queued *before* the ``UPDATE`` that
        carries the toast body. Plain ``SHOW`` (never ``SHOW CENTER``) keeps the
        corner ``POSITION`` selected just above.

        Args:
            text: Toast body (may contain newlines).
            corner: Primary-monitor corner placement.
            color: Optional CSS background color for the toast.
        """
        commands: list[str] = ["HOVER ON"]
        if color:
            commands.append(f"COLOR {color}")
        commands.append(f"POSITION {corner}")
        commands.append("SHOW")
        commands.append(f"UPDATE {escape_overlay_text(text)}")
        with self._lock:
            self._queue.extend(commands)
            self._cv.notify_all()

    def flush(self, timeout: float = 2.0) -> None:
        """Block until the background writer has drained all queued commands.

        Used by tests and by callers that need an externally observed side
        effect (e.g. a ``HIDE`` that must complete before the next keypress) to
        synchronise with the writer. Never deadlocks: it waits on the writer
        under the same condition variable the writer signals after each drain.

        Args:
            timeout: Maximum seconds to wait for the queue to empty.
        """
        deadline = time.monotonic() + timeout
        with self._cv:
            while (self._queue or self._writer_busy) and not self._stop:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cv.wait(timeout=remaining)

    def shutdown(self) -> None:
        """Stop the writer thread, ask the helper to quit, and reap it."""
        self._send("QUIT")
        with self._lock:
            self._stop = True
            self._cv.notify_all()
        writer = getattr(self, "_writer", None)
        if writer is not None and writer is not threading.current_thread():
            writer.join(timeout=2.0)
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            process.wait(timeout=2.0)
        except Exception:  # pragma: no cover - defensive reap
            process.kill()

    def _send(self, command: str) -> None:
        """Queue a single command line for the writer thread.

        Args:
            command: The protocol command (without trailing newline).
        """
        self._enqueue(command)

    def _enqueue(self, command: str) -> None:
        """Hand ``command`` to the background writer without blocking.

        Consecutive ``UPDATE`` frames coalesce: when the most recent queued
        command is also an ``UPDATE``, the new one replaces it instead of being
        appended, so a burst of autorepeat navigation events only ever leaves a
        single (latest) redraw in the queue. Any other command (SHOW, HIDE,
        COLOR, POSITION, QUIT) always appends in order and is never dropped, so
        ordering guarantees hold (e.g. ``SHOW``, ``UPDATE seed``, ``COLOR``,
        ``UPDATE body`` stay in that order).

        Args:
            command: Protocol command line (without trailing newline).
        """
        with self._lock:
            if command.startswith("UPDATE ") and self._queue and self._queue[-1].startswith("UPDATE "):
                self._queue[-1] = command
            else:
                self._queue.append(command)
            self._cv.notify_all()

    def _writer_loop(self) -> None:
        """Drain queued commands to the helper's stdin on a background thread.

        Runs until :meth:`shutdown` sets ``_stop``. Each wake-up writes the
        ordered queue to the helper's pipe (consecutive UPDATEs already
        collapsed by :meth:`_enqueue`), then signals any caller waiting in
        :meth:`flush`. All pipe I/O happens here, off the evdev hotkey thread,
        so a full pipe can only stall this worker — never the input loop that
        would otherwise freeze the desktop.

        A real ``subprocess.PIPE`` is blocking, so ``write`` waits for the GTK
        helper to drain it; that wait is confined to this thread. If the helper
        has already exited (``BrokenPipeError``) the pending batch is dropped and
        the loop exits, failing closed.
        """
        while True:
            with self._lock:
                if self._stop and not self._queue:
                    self._cv.notify_all()
                    return
            batch = self._drain_batch()
            if batch is None:
                with self._lock:
                    self._cv.notify_all()
                return
            process, lines = batch
            unsent: list[str] = []
            try:
                for index, line in enumerate(lines):
                    try:
                        if line.startswith("UPDATE "):
                            remaining = (
                                self._last_update_write_at
                                + _OVERLAY_FRAME_INTERVAL_SECONDS
                                - time.monotonic()
                            )
                            if remaining > 0:
                                time.sleep(remaining)
                            if index == len(lines) - 1:
                                line = self._replace_with_latest_queued_update(line)
                        # Diagnostics run on this writer thread too. The evdev
                        # caller only mutates the in-memory queue in _enqueue.
                        _ctrl_debug(_command_debug_summary(line))
                        process.stdin.write((line + "\n").encode("utf-8"))
                        if line.startswith("UPDATE "):
                            self._last_update_write_at = time.monotonic()
                    except BlockingIOError:
                        # Pipe is momentarily full: keep the rest queued and let
                        # the next wake-up flush them once the helper drains.
                        unsent.append(line)
                        continue
                process.stdin.flush()
            except (BrokenPipeError, ValueError, OSError) as error:  # pragma: no cover - pipe race
                self.log_entry("overlay_controller.py__writer", error=str(error))
                with self._lock:
                    self._queue.clear()
                    self._writer_busy = False
                    if self._stop:
                        self._cv.notify_all()
                        return
                continue
            if unsent:
                with self._lock:
                    # Re-queue the lines that could not be written yet.
                    self._queue[:0] = unsent
                    self._writer_busy = False
                    self._cv.notify_all()
                continue
            # Wake callers waiting in flush() now that the batch is on the wire.
            with self._lock:
                self._writer_busy = False
                if not self._queue:
                    self._cv.notify_all()

    def _replace_with_latest_queued_update(self, current: str) -> str:
        """Replace a pending final UPDATE with the newest safely queued frame.

        Only leading UPDATEs are consumed; the first non-UPDATE command remains
        an ordering barrier. Callers use this solely for the final command in a
        drained batch, so a later SHOW/HIDE/COLOR/POSITION can never be crossed.

        Args:
            current: UPDATE frame already selected by the writer.

        Returns:
            The newest consecutive UPDATE now available, or ``current`` when
            no newer frame is queued.
        """
        with self._lock:
            while self._queue and self._queue[0].startswith("UPDATE "):
                current = self._queue.pop(0)
            return current

    def _drain_batch(self) -> "tuple[subprocess.Popen, list[str]] | None":
        """Snapshot the next batch of commands to write, or None if helper is dead.

        Returns:
            A ``(process, lines)`` pair with the ordered queue, or ``None`` when
            the helper has exited (caller drops the batch) or there is nothing to
            write yet (the writer waits on the condition variable).
        """
        with self._lock:
            process = self._process
            if process is None or process.stdin is None or process.poll() is not None:
                return None
            if not self._queue:
                self._cv.wait()
                if self._stop and not self._queue:
                    return None
                process = self._process
                if process is None or process.stdin is None or process.poll() is not None:
                    return None
            if not self._queue:
                return None
            lines = list(self._queue)
            self._queue.clear()
            self._writer_busy = True
            return process, lines

def _find_gi_interpreter() -> Optional[str]:
    """Return the first interpreter that can import ``gi``, or None.

    Probes the configured/system interpreters in order, plus the current
    interpreter as a last resort, returning the first whose ``import gi``
    succeeds.

    Returns:
        Path/name of a PyGObject-capable interpreter, or None if none qualify.
    """
    for candidate in (*_PYTHON_CANDIDATES, sys.executable):
        if not candidate:
            continue
        try:
            result = subprocess.run(
                [candidate, "-c", "import gi"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except Exception:
            continue
        if result.returncode == 0:
            return candidate
    return None


def build_overlay_controller(
    logger=None, *, helper_module: str = "src.overlay.overlay_helper",
    helper_program: Path | None = None,
) -> OverlayController:
    """Return a usable overlay controller for the current environment.

    Attempts to start a :class:`SubprocessOverlayController`. When no display or
    PyGObject-capable interpreter is available, or when
    ``KBW_DISABLE_OVERLAY`` is truthy, a
    :class:`NullOverlayController` is returned so the interceptor keeps working
    without an overlay.

    Parameters: logger - shared logger; helper_module - stdin protocol renderer to start;
    helper_program - native renderer to start instead.
    Returns: subprocess controller on a graphical session, otherwise a null controller.
    """
    print(f"logger={logger} helper_module={helper_module} helper_program={helper_program}")
    disabled = os.environ.get("KBW_DISABLE_OVERLAY", "").lower() in {
        "1", "true", "yes", "on",
    }
    has_display = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    controller: OverlayController
    if disabled or not has_display or (helper_program is None and _find_gi_interpreter() is None):
        controller = NullOverlayController(logger=logger)
    else:
        try:
            controller = SubprocessOverlayController(
                logger=logger, helper_module=helper_module, helper_program=helper_program,
            )
        except Exception as error:
            print(f"Overlay helper did not start: {error}", file=sys.stderr)
            controller = NullOverlayController(logger=logger)
    print(controller)
    return controller
