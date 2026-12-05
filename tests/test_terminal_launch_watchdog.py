"""Tests for the terminal-launch watchdog that keeps agent sends from vanishing.

Regression cover for the silent failure seen in the logs: kitty was spawned for
an Alt+Enter agent send, died immediately with an X ``BadAlloc`` (GLX) error,
and — because its output went to ``DEVNULL`` and only the launch was logged —
the note stayed In Progress with no agent and no user-visible error.
"""

from __future__ import annotations

import subprocess

import pytest

from src.notes import workspace_runtime


class _RecordingLogger:
    """Collect ``logger.info``/``logger.warn`` calls made by the module."""

    def __init__(self) -> None:
        self.records: list[tuple[str, str, dict]] = []

    def info(self, event: str, **fields) -> None:
        """Record an info-level structured log call."""
        self.records.append(("info", event, fields))

    def warn(self, event: str, **fields) -> None:
        """Record a warning-level structured log call."""
        self.records.append(("warn", event, fields))

    def error(self, event: str, **fields) -> None:
        """Record an error-level structured log call."""
        self.records.append(("error", event, fields))

    def events(self, level: str | None = None) -> list[str]:
        """Return the recorded event names, optionally filtered by level."""
        return [event for lvl, event, _ in self.records if level is None or lvl == level]

    def fields(self, event: str) -> dict:
        """Return the fields of the first record for ``event``."""
        for _lvl, name, fields in self.records:
            if name == event:
                return fields
        raise AssertionError(f"event {event!r} was never logged")


class _FakeProcess:
    """Minimal ``Popen`` stand-in with a scripted exit status."""

    def __init__(self, pid: int, returncode: int | None, stderr_text: str = "") -> None:
        self.pid = pid
        self._returncode = returncode
        self._stderr_text = stderr_text
        self.stderr = None

    def poll(self) -> int | None:
        """Return the scripted exit status (``None`` while still running)."""
        return self._returncode


def _which(name: str) -> str | None:
    """Pretend kitty and gnome-terminal are both installed."""
    return {"kitty": "/usr/bin/kitty", "gnome-terminal": "/usr/bin/gnome-terminal"}.get(name)


def _immediate_thread_runner(target):
    """Run the watchdog inline so tests stay deterministic and thread-free."""
    target()
    return None


@pytest.fixture(autouse=True)
def _stub_window_class(monkeypatch):
    """Keep the icon lookup out of the launch tests."""
    monkeypatch.setattr(workspace_runtime, "agent_key_for_argv", lambda argv: None)
    monkeypatch.setattr(workspace_runtime, "ensure_agent_window_icon", lambda key: None)


def test_crashed_emulator_falls_back_to_the_next_terminal():
    """A terminal that dies on startup is retried with the next emulator."""
    logger = _RecordingLogger()
    started: list[list[str]] = []

    def popen(command, **kwargs):
        started.append(list(command))
        if command[0] == "/usr/bin/kitty":
            _write_stderr(kwargs, "X Error of failed request:  BadAlloc\n")
            return _FakeProcess(111, returncode=1)
        return _FakeProcess(222, returncode=None)

    launched = workspace_runtime.launch_terminal_window(
        ["cca", "-m", "note"],
        "/tmp",
        logger=logger,
        which=_which,
        popen=popen,
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
    )

    assert launched is True
    assert [command[0] for command in started] == [
        "/usr/bin/kitty",
        "/usr/bin/gnome-terminal",
    ]
    assert "workspace_runtime.py:terminal_exited_early" in logger.events("warn")
    crash = logger.fields("workspace_runtime.py:terminal_exited_early")
    assert crash["status"] == 1
    assert "BadAlloc" in crash["stderr"]


def test_surviving_terminal_is_not_relaunched():
    """A healthy terminal is left alone — no duplicate agent window."""
    logger = _RecordingLogger()
    started: list[list[str]] = []

    def popen(command, **kwargs):
        started.append(list(command))
        return _FakeProcess(111, returncode=None)

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        logger=logger,
        which=_which,
        popen=popen,
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
    )

    assert [command[0] for command in started] == ["/usr/bin/kitty"]
    assert "workspace_runtime.py:terminal_exited_early" not in logger.events()


def test_clean_early_exit_is_not_a_crash():
    """``gnome-terminal`` forks and exits ``0``; that must not trigger a retry."""
    logger = _RecordingLogger()
    started: list[list[str]] = []

    def popen(command, **kwargs):
        started.append(list(command))
        return _FakeProcess(111, returncode=0)

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        logger=logger,
        which=lambda name: "/usr/bin/gnome-terminal" if name == "gnome-terminal" else None,
        popen=popen,
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
    )

    assert [command[0] for command in started] == ["/usr/bin/gnome-terminal"]
    assert "workspace_runtime.py:terminal_exited_early" not in logger.events()


def test_every_emulator_failing_reports_the_lost_send():
    """When no emulator survives the caller is told, instead of failing silently."""
    logger = _RecordingLogger()
    failures: list[str] = []

    def popen(command, **kwargs):
        _write_stderr(kwargs, "boom\n")
        return _FakeProcess(111, returncode=1)

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        logger=logger,
        which=_which,
        popen=popen,
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
        on_launch_failed=failures.append,
    )

    assert "workspace_runtime.py:terminal_launch_abandoned" in logger.events("warn")
    assert failures and "boom" in failures[0]


def test_no_terminal_installed_reports_the_lost_send():
    """A machine with no emulator at all also notifies the caller."""
    logger = _RecordingLogger()
    failures: list[str] = []

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        logger=logger,
        which=lambda _name: None,
        popen=lambda *args, **kwargs: pytest.fail("nothing should be spawned"),
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
        on_launch_failed=failures.append,
    )

    assert "workspace_runtime.py:no_terminal_available" in logger.events("warn")
    assert failures


def test_placement_still_runs_for_a_healthy_terminal(monkeypatch):
    """Workspace placement keeps working once the watchdog cleared the launch."""
    placed: list[int] = []
    monkeypatch.setattr(
        workspace_runtime,
        "run_terminal_placement",
        lambda pid, **kwargs: placed.append(pid),
    )

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        workspace=5,
        logger=_RecordingLogger(),
        which=_which,
        popen=lambda command, **kwargs: _FakeProcess(4242, returncode=None),
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
    )

    assert placed == [4242]


def test_unassigned_terminal_still_grids_on_its_current_workspace(monkeypatch):
    """A new Notes terminal without a project workspace still gets Super+T."""
    placed: list[tuple[int, object]] = []
    monkeypatch.setattr(
        workspace_runtime,
        "run_terminal_placement",
        lambda pid, **kwargs: placed.append((pid, kwargs["workspace"])),
    )
    workspace_runtime.launch_terminal_window(
        ["cca"], "/tmp", logger=_RecordingLogger(), which=_which,
        popen=lambda command, **kwargs: _FakeProcess(5151, returncode=None),
        thread_runner=_immediate_thread_runner, sleep=lambda _seconds: None,
    )
    assert placed == [(5151, None)]


def test_stderr_is_captured_not_discarded():
    """The child's stderr must be readable, or a crash reason is unrecoverable."""
    seen: list[object] = []

    def popen(command, **kwargs):
        seen.append(kwargs.get("stderr"))
        return _FakeProcess(111, returncode=None)

    workspace_runtime.launch_terminal_window(
        ["cca"],
        "/tmp",
        logger=_RecordingLogger(),
        which=_which,
        popen=popen,
        thread_runner=_immediate_thread_runner,
        sleep=lambda _seconds: None,
    )

    assert seen and seen[0] is not subprocess.DEVNULL


def _write_stderr(kwargs: dict, text: str) -> None:
    """Write ``text`` into the stderr sink the launcher handed to ``Popen``."""
    sink = kwargs.get("stderr")
    if hasattr(sink, "write"):
        sink.write(text.encode("utf-8") if "b" in getattr(sink, "mode", "") else text)
        sink.flush()


def test_default_agent_launcher_forwards_the_failure_reporter(tmp_path, monkeypatch):
    """The notes launcher hands its failure reporter to the watchdog."""
    from src.hotkey import notes_agent_launch

    captured: list[dict] = []
    monkeypatch.setattr(
        notes_agent_launch,
        "launch_terminal_window",
        lambda *_args, **kwargs: captured.append(kwargs) or True,
    )
    reporter = lambda message: None

    notes_agent_launch._default_agent_launcher(
        ["cca", "-m", "note"], str(tmp_path), on_launch_failed=reporter
    )

    assert captured and captured[0]["on_launch_failed"] is reporter


def test_launch_failure_toast_tells_the_user_the_note_survived():
    """The reporter shows a corner toast naming the still-parked task."""
    from src.hotkey.notes_mode_agent_launch import NotesAgentLaunchMixin

    class _Notifier:
        def __init__(self) -> None:
            self.toasts: list[str] = []

        def present_corner_toast(self, text, *, corner=None, color=None):
            """Record a presented corner toast."""
            self.toasts.append(text)

    class _Controller(NotesAgentLaunchMixin):
        def __init__(self) -> None:
            self.workflow_notifier = _Notifier()
            self.entries: list[tuple] = []

        def log_entry(self, event, **fields):
            """Record a controller log entry."""
            self.entries.append((event, fields))

    controller = _Controller()
    controller._notify_agent_launch_failed("Agent terminal failed to open (kitty): BadAlloc")

    assert controller.workflow_notifier.toasts
    toast = controller.workflow_notifier.toasts[0]
    assert "BadAlloc" in toast
    assert "In Progress" in toast
    assert ("notes_mode.py:agent_launch_failed", {"error": "Agent terminal failed to open (kitty): BadAlloc"}) in controller.entries
